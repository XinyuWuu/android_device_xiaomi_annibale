/*
 * SPDX-License-Identifier: Apache-2.0
 *
 * HyperOS 4 MIUI Camera JNI (libcamera_algoup_jni.xiaomi.so) calls a Xiaomi variant of
 * android::lockImageFromBuffer with a trailing bool. Provide it here and forward to the AOSP function
 * exported by libmedia_jni_utils, so frameworks/base needs no patch. The flag is ignored (as before in
 * the frameworks/base patch 49d63e9).
 */
#include <gui/CpuConsumer.h>
#include <ui/GraphicBuffer.h>
#include <ui/Rect.h>
#include <utils/StrongPointer.h>

namespace android {

status_t lockImageFromBuffer(sp<GraphicBuffer> buffer, uint32_t inUsage, const Rect& rect, int fenceFd,
                             CpuConsumer::LockedBuffer* outputImage);

status_t lockImageFromBuffer(sp<GraphicBuffer> buffer, uint32_t inUsage, const Rect& rect, int fenceFd,
                             CpuConsumer::LockedBuffer* outputImage, bool /* xiaomiFlag */) {
    return lockImageFromBuffer(buffer, inUsage, rect, fenceFd, outputImage);
}

}  // namespace android
