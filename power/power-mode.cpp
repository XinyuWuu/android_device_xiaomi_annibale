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

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <ctime>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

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
// stock MiuiBatteryIntelligence game slow charge: smart_chg = (on ? 1 : 0) | 0x400 (= our "Cool charging")
#define SMART_CHG "/sys/class/xm_power/charger/smart_charge/smart_chg"
#define SMART_CHG_NORMAL "1024"
// battery status: fallback for the charger check only
#define BATTERY_STATUS "/sys/class/power_supply/battery/status"
#define USB_ONLINE "/sys/class/power_supply/usb/online"
#define WIRELESS_ONLINE "/sys/class/power_supply/wireless/online"

// ---- Charging features. This HAL is the only ROM writer of the "devctl" charge_enable vote and of smart_chg.
// Bypass  = vote "devctl all 0" on charge_enable (driver ANDs all client votes; Lineage charging control votes "lineage").
//           Requested by bypass-now (sys.parts.chg_pause) or game bypass (persist.sys.parts.game_bypass) during
//           Mode::GAME. Released below 20 % or when the battery discharges > 200 mA for 60 s (weak charger); the
//           release latches until the request is turned off or the charger is unplugged.
// Cool    = smart_chg 1025 (Xiaomi game slow charge: lower charge current, less heat), else 1024. Requested by
//           cool-now (sys.parts.cool_now), cool in games (persist.sys.parts.cool_game) during Mode::GAME, or the cool
//           schedule (persist.sys.parts.cool_en + cool_cfg mode 1 automatic / 2 custom / 3 above a percentage).
//           Automatic: gentle charging while plugged until the battery would no longer reach 100 % by the target
//           time (cool_cfg target, epoch s, written by DeviceControl from the next alarm; repeats daily) at the
//           measured gentle rate; then normal charging.
// Status  = sys.parts.bypass_state / sys.parts.cool_state (read by DeviceControl; init sends it a broadcast).
#define CHARGE_ENABLE "/sys/class/xm_power/charger/charge_interface/charge_enable"
#define VOTE_OFF "devctl all 0"
#define VOTE_ON "devctl all 1"
#define SMART_CHG_COOL "1025"
#define BAT_CAPACITY "/sys/class/power_supply/battery/capacity"
#define BAT_CURRENT "/sys/class/power_supply/battery/current_now"  // uA, negative = charging
#define BAT_FULL "/sys/class/power_supply/battery/charge_full"     // uAh
#define COOL_NOW_PROP "sys.parts.cool_now"
#define COOL_GAME_PROP "persist.sys.parts.cool_game"
#define COOL_EN_PROP "persist.sys.parts.cool_en"
// "mode;start_min;end_min;above_pct;target_epoch_s;utc_offset_s" (one store, written by DeviceControl)
#define COOL_CFG_PROP "persist.sys.parts.cool_cfg"
#define BYPASS_STATE_PROP "sys.parts.bypass_state"
#define COOL_STATE_PROP "sys.parts.cool_state"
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

// This HAL is the only ROM writer of the "devctl" charge_enable vote, of smart_chg and of the mi_thermald profile
// (sconfig = 19 while a game runs, else 50 (performance mode) or 0 (stock Balanced); applied after boot).
// Inputs: Mode::GAME edges, the properties above (watched from HAL start), power_supply uevents (plug/unplug), and a
// 10 s tick only while a charger is plugged in and a charging feature is requested or scheduled.
static std::atomic<bool> gInGame{false};
static std::mutex gApplyLock;
static std::condition_variable gTickCv;
// state below: guarded by gApplyLock
enum class Latch { NONE, WEAK, LOW };
static Latch gLatch = Latch::NONE;
static int gDischargeSecs = 0;
static long gGentleUa = 1000000;  // measured gentle (cool) charge current, uA; starts at 1 A
static bool gTickNeeded = false;
static std::string gVote, gSmart, gBypassState, gCoolState;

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

static bool inWindow(int start, int end, int nowMin) {
    if (start == end) return false;
    if (start < end) return nowMin >= start && nowMin < end;
    return nowMin >= start || nowMin < end;  // across midnight
}

// Cool charging schedule (persist.sys.parts.cool_en + cool_cfg).
static bool coolScheduled(bool online, int cap) {
    if (!GetBoolProperty(COOL_EN_PROP, false)) return false;
    std::vector<std::string> f = ::android::base::Split(::android::base::GetProperty(COOL_CFG_PROP, ""), ";");
    long v[6] = {1, 23 * 60, 7 * 60, 80, 0, 0};  // defaults: automatic, 23:00-07:00, 80 %, no target, UTC
    for (size_t i = 0; i < f.size() && i < 6; i++) ::android::base::ParseInt(f[i], &v[i]);
    long now = static_cast<long>(time(nullptr));
    switch (v[0]) {
        case 2: {  // custom schedule, local time
            long local = now + v[5];
            return inWindow(v[1], v[2], static_cast<int>(((local % 86400) + 86400) % 86400 / 60));
        }
        case 3:  // above a percentage
            return cap >= v[3];
        default: {  // automatic: gentle while the target is still reachable at the gentle rate
            if (!online || cap >= 100 || v[4] <= 0) return false;
            long target = v[4];
            while (target <= now) target += 86400;  // the target repeats daily
            double fullUah = static_cast<double>(readLong(BAT_FULL, 6500000));
            double hours = (100 - cap) / 100.0 * fullUah / std::max(gGentleUa, 300000L);
            long needS = static_cast<long>(hours * 3600 * 1.15) + 600;  // +15 % and 10 min for the CV phase
            return now + needS < target;
        }
    }
}

// Evaluates all charging features and the thermal profile; elapsed = seconds since the last tick (0 = event).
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

    // cool charging: smart_chg
    bool coolNow = GetBoolProperty(COOL_NOW_PROP, false);
    bool coolGame = GetBoolProperty(COOL_GAME_PROP, false);
    bool coolEn = GetBoolProperty(COOL_EN_PROP, false);
    bool creq = coolNow || (coolGame && gInGame) || coolScheduled(online, cap);
    bool cool = online && creq;
    std::string cstate = !coolNow && !coolGame && !coolEn ? "off"
                         : !online                        ? "wait_charger"
                         : creq                           ? "active"
                                                          : "wait";
    if (cool && !pause && elapsed > 0 && cur < -100000) gGentleUa = (gGentleUa * 3 + (-cur)) / 4;
    writeIfChanged(cool ? SMART_CHG_COOL : SMART_CHG_NORMAL, gSmart, SMART_CHG);

    setState(BYPASS_STATE_PROP, bstate, gBypassState);
    setState(COOL_STATE_PROP, cstate, gCoolState);

    bool tick = online && (now || gameBp || coolNow || coolGame || coolEn);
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

// 10 s tick while plugged in with a charging feature requested (weak-charger check, schedules, gentle rate);
// sleeps on the condition variable otherwise.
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
            // first apply once the node is writable: clears a "devctl" vote / cool bit left from before a HAL restart
            for (int i = 0; i < 60 && access(SMART_CHG, W_OK) != 0; i++) {
                std::this_thread::sleep_for(std::chrono::seconds(1));
            }
            apply();
        }).detach();
        std::thread(watchProp, CHG_PAUSE_PROP).detach();
        std::thread(watchProp, GAME_BYPASS_PROP).detach();
        std::thread(watchProp, PERF_MODE_PROP).detach();
        std::thread(watchProp, BOOT_COMPLETED_PROP).detach();
        std::thread(watchProp, COOL_NOW_PROP).detach();
        std::thread(watchProp, COOL_GAME_PROP).detach();
        std::thread(watchProp, COOL_EN_PROP).detach();
        std::thread(watchProp, COOL_CFG_PROP).detach();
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
