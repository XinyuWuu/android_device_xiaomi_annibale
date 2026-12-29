/*
 * Copyright (C) 2021 The LineageOS Project
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <aidl/android/hardware/power/BnPower.h>
#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/properties.h>
#include <android-base/strings.h>
#include <linux/netlink.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/system_properties.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <string>
#include <thread>

#define CMD_DATA_BUF_SIZE 256
#define COMMON_DATA_CMD 0
#define SELECT_TOUCH_ID 3
#define SET_CUR_VALUE 0
#define TOUCH_DOUBLETAP_MODE 14
#define TOUCH_MAGIC 0x54
#define TOUCH_DEV_PATH "/dev/xiaomi-touch"
#define TOUCH_ID 0
#define THERMAL_SCONFIG "/sys/class/thermal/thermal_message/sconfig"
#define THERMAL_MODE_NORMAL "0"
#define THERMAL_MODE_GAME "19"
#define THERMAL_MODE_PERFORMANCE "50"
#define PERF_MODE_PROP "persist.sys.parts.perf_mode"
#define GAME_BYPASS_PROP "persist.sys.parts.game_bypass"
// bypass charging right now (DeviceControl), not persistent
#define CHG_PAUSE_PROP "sys.parts.chg_pause"
#define BOOT_COMPLETED_PROP "sys.boot_completed"
// battery status: fallback for the charger check only
#define BATTERY_STATUS "/sys/class/power_supply/battery/status"
#define USB_ONLINE "/sys/class/power_supply/usb/online"
#define WIRELESS_ONLINE "/sys/class/power_supply/wireless/online"

// ---- Bypass charging: vote "devctl all 0" on charge_enable. This HAL is the only ROM writer of the "devctl" vote; the
// driver ANDs all client votes (Lineage charging control votes "lineage"). Requested by bypass-now
// (sys.parts.chg_pause) or game bypass (persist.sys.parts.game_bypass) during Mode::GAME. Released below 20 % or when
// the battery discharges > 200 mA for 60 s (weak charger); the release latches until the request is turned off or the
// charger is unplugged. Status: sys.parts.bypass_state (read by DeviceControl; init sends it a broadcast).
#define CHARGE_ENABLE "/sys/class/xm_power/charger/charge_interface/charge_enable"
#define VOTE_OFF "devctl all 0"
#define VOTE_ON "devctl all 1"
#define BAT_CAPACITY "/sys/class/power_supply/battery/capacity"
#define BAT_CURRENT "/sys/class/power_supply/battery/current_now"  // uA, negative = charging
#define BYPASS_STATE_PROP "sys.parts.bypass_state"
#define BYPASS_LOW_PCT 20
#define WEAK_DISCHARGE_UA 200000
#define WEAK_SECONDS 60
#define TICK_SECONDS 10

typedef struct {
    int8_t   touch_id;
    uint8_t  cmd;
    uint16_t mode;
    uint16_t data_len;
    int32_t  data_buf[CMD_DATA_BUF_SIZE];
} touch_data;

#define TOUCH_IOC_COMMON_DATA _IOW(TOUCH_MAGIC, COMMON_DATA_CMD, touch_data)
#define TOUCH_IOC_SELECT_TOUCH_ID _IOW(TOUCH_MAGIC, SELECT_TOUCH_ID, int)

namespace aidl {
namespace google {
namespace hardware {
namespace power {
namespace impl {
namespace pixel {

using ::aidl::android::hardware::power::Mode;
using ::android::base::GetBoolProperty;

// This HAL is the only ROM writer of the "devctl" charge_enable vote and of the mi_thermald profile
// (sconfig = 19 while a game runs, else 50 (performance mode) or 0 (stock Balanced); applied after boot).
// Inputs: Mode::GAME edges, the properties above (watched from HAL start), power_supply uevents (plug/unplug), and a
// 10 s tick only while a charger is plugged in and bypass charging is requested.
static std::atomic<bool> gInGame{false};
static std::mutex gApplyLock;
static std::condition_variable gTickCv;
// state below: guarded by gApplyLock
enum class Latch { NONE, WEAK, LOW };
static Latch gLatch = Latch::NONE;
static int gDischargeSecs = 0;
static bool gTickNeeded = false;
static std::string gVote, gBypassState;

static long readLong(const char* path, long def);

// A charger is present (usb or wireless online). Not the battery status: during bypass on a weak charger the battery
// discharges with the charger still attached. Fallback when neither node is readable: battery status, and if that is
// unreadable too assume plugged (a request is then not silently dropped; the charger ignores it without input power).
static bool chargerOnline() {
    long usb = readLong(USB_ONLINE, -1), wls = readLong(WIRELESS_ONLINE, -1);
    if (usb >= 0 || wls >= 0) return usb == 1 || wls == 1;
    std::string s;
    if (!::android::base::ReadFileToString(BATTERY_STATUS, &s)) return true;
    return ::android::base::Trim(s) != "Discharging";
}

static long readLong(const char* path, long def) {
    std::string s;
    long v;
    if (!::android::base::ReadFileToString(path, &s) ||
        !::android::base::ParseInt(::android::base::Trim(s), &v)) {
        return def;
    }
    return v;
}

static bool writeIfChanged(const std::string& v, std::string& last, const char* path) {
    if (v == last) return true;
    if (!::android::base::WriteStringToFile(v, path)) {
        PLOG(ERROR) << "Failed to write " << v << " to " << path;
        last.clear();  // retry next time
        return false;
    }
    last = v;
    return true;
}

static void setState(const char* prop, const std::string& v, std::string& last) {
    if (v == last) return;
    if (::android::base::SetProperty(prop, v)) {
        LOG(INFO) << prop << "=" << v;
        last = v;
    }
}

// Evaluates bypass charging and the thermal profile; elapsed = seconds since the last tick (0 = event).
static void evaluateLocked(int elapsed) {
    bool online = chargerOnline();
    int cap = static_cast<int>(readLong(BAT_CAPACITY, 50));
    long cur = readLong(BAT_CURRENT, 0);

    // bypass: vote "devctl" on charge_enable
    bool now = GetBoolProperty(CHG_PAUSE_PROP, false);
    bool gameBp = GetBoolProperty(GAME_BYPASS_PROP, false);
    bool req = now || (gameBp && gInGame);
    if (!req || !online) {
        gLatch = Latch::NONE;
        gDischargeSecs = 0;
    }
    std::string bstate = "active";
    bool pause = false;
    if (!now && !gameBp) {
        bstate = "off";
    } else if (!online) {
        bstate = "wait_charger";
    } else if (!req) {
        bstate = "wait_game";
    } else {
        if (gLatch == Latch::NONE && cap < BYPASS_LOW_PCT) gLatch = Latch::LOW;
        if (gLatch == Latch::NONE && elapsed > 0) {
            gDischargeSecs = cur > WEAK_DISCHARGE_UA ? gDischargeSecs + elapsed : 0;
            if (gDischargeSecs >= WEAK_SECONDS) gLatch = Latch::WEAK;
        }
        if (gLatch == Latch::LOW) bstate = "low";
        else if (gLatch == Latch::WEAK) bstate = "weak";
        pause = gLatch == Latch::NONE;
    }
    writeIfChanged(pause ? VOTE_OFF : VOTE_ON, gVote, CHARGE_ENABLE);

    setState(BYPASS_STATE_PROP, bstate, gBypassState);

    bool tick = online && (now || gameBp);
    if (tick && !gTickNeeded) gTickCv.notify_all();
    gTickNeeded = tick;

    if (GetBoolProperty(BOOT_COMPLETED_PROP, false)) {
        const char* mode = gInGame ? THERMAL_MODE_GAME
                                   : (GetBoolProperty(PERF_MODE_PROP, false) ? THERMAL_MODE_PERFORMANCE
                                                                              : THERMAL_MODE_NORMAL);
        if (!::android::base::WriteStringToFile(mode, THERMAL_SCONFIG)) {
            PLOG(ERROR) << "Failed to write " << THERMAL_SCONFIG;
        }
    }
}

static void apply() {
    std::lock_guard<std::mutex> lock(gApplyLock);
    evaluateLocked(0);
}

// 10 s tick while plugged in with bypass charging requested (weak-charger check); sleeps on the condition variable
// otherwise.
static void tickLoop() {
    std::unique_lock<std::mutex> lock(gApplyLock);
    auto last = std::chrono::steady_clock::now();
    for (;;) {
        if (!gTickNeeded) {
            gTickCv.wait(lock);
            last = std::chrono::steady_clock::now();
            continue;
        }
        gTickCv.wait_for(lock, std::chrono::seconds(TICK_SECONDS));
        auto t = std::chrono::steady_clock::now();
        int elapsed = static_cast<int>(std::chrono::duration_cast<std::chrono::seconds>(t - last).count());
        if (elapsed >= TICK_SECONDS && gTickNeeded) {
            last = t;
            evaluateLocked(elapsed);
        }
    }
}

// Blocks on property changes (no polling); waits for the property to be created first.
static void watchProp(const char* name) {
    const prop_info* pi;
    while ((pi = __system_property_find(name)) == nullptr) {
        uint32_t area = __system_property_area_serial();
        __system_property_wait(nullptr, area, &area, nullptr);
    }
    uint32_t serial = __system_property_serial(pi);
    apply();
    for (;;) {
        uint32_t next;
        if (__system_property_wait(pi, serial, &next, nullptr)) {
            serial = next;
            apply();
        }
    }
}

// Re-evaluates on every power_supply uevent (plug/unplug, charge state changes).
static void watchPowerSupply() {
    int fd = socket(AF_NETLINK, SOCK_DGRAM | SOCK_CLOEXEC, NETLINK_KOBJECT_UEVENT);
    if (fd < 0) {
        PLOG(ERROR) << "uevent socket";
        return;
    }
    sockaddr_nl addr = {};
    addr.nl_family = AF_NETLINK;
    addr.nl_groups = 1;
    if (bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) < 0) {
        PLOG(ERROR) << "uevent bind";
        close(fd);
        return;
    }
    int rcvbuf = 256 * 1024;  // boot is noisy; SO_RCVBUFFORCE would need net_admin (neverallowed for HALs)
    setsockopt(fd, SOL_SOCKET, SO_RCVBUF, &rcvbuf, sizeof(rcvbuf));
    bool last = chargerOnline();  // sampled after bind: no plug change is missed in between
    apply();
    char buf[4096];
    for (;;) {
        ssize_t n = recv(fd, buf, sizeof(buf) - 1, 0);
        if (n < 0) {
            // ENOBUFS: the kernel dropped events (maybe the unplug); re-read the state instead of trusting `last`
            last = chargerOnline();
            apply();
            continue;
        }
        if (n == 0) continue;
        buf[n] = '\0';
        // first string is "action@devpath"; only power_supply devices matter
        if (strstr(buf, "/power_supply/") == nullptr) continue;
        bool now = chargerOnline();
        if (now != last) {
            last = now;
            apply();
        }
    }
}

static void startWatchers() {
    static std::once_flag once;
    std::call_once(once, [] {
        std::thread([] {
            // first apply once the node is writable: clears a "devctl" vote left from before a HAL restart
            for (int i = 0; i < 60 && access(CHARGE_ENABLE, W_OK) != 0; i++) {
                std::this_thread::sleep_for(std::chrono::seconds(1));
            }
            apply();
        }).detach();
        std::thread(watchProp, CHG_PAUSE_PROP).detach();
        std::thread(watchProp, GAME_BYPASS_PROP).detach();
        std::thread(watchProp, PERF_MODE_PROP).detach();
        std::thread(watchProp, BOOT_COMPLETED_PROP).detach();
        std::thread(watchPowerSupply).detach();
        std::thread(tickLoop).detach();
    });
}

// Start at HAL process start, not at the first mode query.
static struct WatcherInit {
    WatcherInit() { startWatchers(); }
} gWatcherInit;

bool isDeviceSpecificModeSupported(Mode type, bool* _aidl_return) {
    switch (type) {
        case Mode::DOUBLE_TAP_TO_WAKE:
        case Mode::GAME:
            *_aidl_return = true;
            return true;
        default:
            return false;
    }
}

bool setDeviceSpecificMode(Mode type, bool enabled) {
    switch (type) {
        case Mode::DOUBLE_TAP_TO_WAKE: {
            int fd = open(TOUCH_DEV_PATH, O_RDWR);
            ioctl(fd, TOUCH_IOC_SELECT_TOUCH_ID, TOUCH_ID);
            touch_data data = {};
            data.touch_id = TOUCH_ID;
            data.cmd = SET_CUR_VALUE;
            data.mode = TOUCH_DOUBLETAP_MODE;
            data.data_len = 1;
            data.data_buf[0] = enabled ? 1 : 0;
            ioctl(fd, TOUCH_IOC_COMMON_DATA, &data);
            close(fd);
            return true;
        }
        case Mode::GAME:
            gInGame = enabled;
            apply();
            return true;
        default:
            return false;
    }
}

}  // namespace pixel
}  // namespace impl
}  // namespace power
}  // namespace hardware
}  // namespace google
}  // namespace aidl
