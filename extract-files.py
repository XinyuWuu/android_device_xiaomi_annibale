#!/usr/bin/env -S PYTHONPATH=../../../tools/extract-utils python3
#
# SPDX-FileCopyrightText: 2024 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

from extract_utils.fixups_blob import (
    blob_fixup,
    blob_fixups_user_type,
)
from extract_utils.fixups_lib import (
    lib_fixups,
    lib_fixups_user_type,
)
from extract_utils.main import (
    ExtractUtils,
    ExtractUtilsModule,
)

from pathlib import Path
import subprocess
import sys


def patch_miui_camera(ctx, file, file_path, *args, **kwargs):
    # HyperOS Camera 6.7 (CN OS4.0.6.0): camera/patch_camera67.py checks the stock hash and reproduces the pinned output
    subprocess.run([sys.executable,
        str(Path(ctx.module_dir) / 'camera/patch_camera67.py'), file_path, file_path], check=True)


namespace_imports = [
    'device/xiaomi/annibale',
    'hardware/qcom-caf/sm8750',
    'hardware/qcom-caf/wlan',
    'hardware/xiaomi',
    'vendor/qcom/opensource/commonsys/display',
    'vendor/qcom/opensource/commonsys-intf/display',
    'vendor/qcom/opensource/dataservices',
]

def lib_fixup_vendor_suffix(lib: str, partition: str, *args, **kwargs):
    return f'{lib}_{partition}' if partition == 'vendor' else None

def lib_fixup_system_suffix(lib: str, partition: str, *args, **kwargs):
    return f'{lib}_system' if partition in ['system', 'system_ext', 'product'] else None

lib_fixups: lib_fixups_user_type = {
    **lib_fixups,
    (
        'vendor.qti.diaghal-V1-ndk',
        'vendor.qti.diaghal@1.0',
        'vendor.qti.hardware.wifidisplaysession_aidl-V1-ndk',
        'vendor.qti.ims.uceaidlservice-V1-ndk',
        'vendor.qti.ImsRtpService-V1-ndk',
        'vendor.qti.qccsyshal_aidl-V1-ndk',
        'vendor.qti.qccvndhal_aidl-V1-ndk',
    ): lib_fixup_vendor_suffix,
    'libaudiofoundation': lib_fixup_system_suffix,
}

blob_fixups: blob_fixups_user_type = {
    'odm/lib64/libdynamicelvss.so': blob_fixup()
        .replace_needed(
            'android.hardware.sensors-V2-ndk.so',
            'android.hardware.sensors-V3-ndk.so'
        ),
    'product/priv-app/MiuiCamera/MiuiCamera.apk': blob_fixup().call(patch_miui_camera),
    'system_ext/lib64/libcamera_algoup_jni.xiaomi.so': blob_fixup()
        .patchelf_version('0_17_2')
        .add_needed('libcamera_algoup_shim.so'),
    'odm/bin/hw/vendor.xiaomi.sensor.citsensorservice.aidl': blob_fixup()
        .replace_needed(
            'android.hardware.graphics.common-V5-ndk.so',
            'android.hardware.graphics.common-V7-ndk.so'
        )
        .replace_needed(
            'android.hardware.sensors-V2-ndk.so',
            'android.hardware.sensors-V3-ndk.so'
        )
        .replace_needed(
            'libtinyxml2.so',
            'libtinyxml2-v36.so'
        ),

    (
        'odm/bin/hw/vendor.qti.camera.provider-service_64',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinetintless.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.anchor.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineyuveis.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineyuvreprocess.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinei2y.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.mialgoallinone.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinehdrraw2y.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinetintlesshdr.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineb2y.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinemlawb.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineheic.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineawbideal.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinemfnr.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineformatconvertor.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlinejpeg.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.offlineyuvsplit.so',
        'odm/lib64/com.xiaomi.plugin.ecdengine.so',
        'odm/lib64/hw/displayfeature.default.so',
        'odm/lib64/libcamxods.so',
        'odm/lib64/libcamxcoreutils.so',
        'odm/lib64/libmiXmlParser.so',
        'odm/lib64/libmicamera_hal_core.so',
        'odm/lib64/libsimulation.so',
        'vendor/bin/hw/vendor.qti.hardware.display.composer-service',
        'vendor/bin/poweropt-service',
        'vendor/lib64/libaodoptfeature.so',
        'vendor/lib64/libapengine.so',
        'vendor/lib64/libaudiocloudctrl.so',
        'vendor/lib64/liblearningmodule.so',
        'vendor/lib64/libpsmoptfeature.so',
        'vendor/lib64/libsdmclient.so',
        'vendor/lib64/libpowercore.so',
        'vendor/lib64/libstandbyfeature.so',
        'vendor/lib64/soundfx/libquasar.so',
    ): blob_fixup()
        .replace_needed(
            'libtinyxml2.so',
            'libtinyxml2-v36.so'
        ),

    (
        'odm/bin/hw/vendor.xiaomi.hw.touchfeature-service',
        'odm/lib64/hw/displayfeature.default.so',
        'odm/lib64/libadaptivehdr.so',
        'odm/lib64/libcolortempmode.so',
        'odm/lib64/libdither.so',
        'odm/lib64/libflatmode.so',
        'odm/lib64/libhistprocess.so',
        'odm/lib64/libmiBrightness.so',
        'odm/lib64/libmiSensorCtrl.so',
        'odm/lib64/libpaperMode.so',
        'odm/lib64/librhytheyecare.so',
        'odm/lib64/libsdr2hdr.so',
        'odm/lib64/libsre.so',
        'odm/lib64/libtruetone.so',
        'odm/lib64/libvideomode.so',
        'vendor/lib64/libgnss.so'
    ): blob_fixup()
        .replace_needed(
            'android.hardware.sensors-V2-ndk.so',
            'android.hardware.sensors-V3-ndk.so',
        ),

    (
        'odm/etc/camera/enhance_motiontuning.xml',
        'odm/etc/camera/motiontuning.xml',
        'odm/etc/camera/snsc_bokeh_motiontuning.xml',
        'odm/etc/camera/snsc_enhance_motiontuning.xml',
        'odm/etc/camera/snsc_motiontuning.xml',
        'odm/etc/camera/snsc_noface_motiontuning.xml'
    ): blob_fixup()
        .regex_replace(
            'xml=version',
            'xml version'
        ),

    'vendor/etc/libnfc-nxp.conf': blob_fixup()
        .regex_replace(r'(?m)^DEFAULT_AID_ROUTE=0x01$', 'DEFAULT_ROUTE=0xC0')
        .regex_replace(r'(?m)^DEFAULT_FELICA_CLT_ROUTE=0x01$', 'DEFAULT_NFCF_ROUTE=0xC0')
        .regex_replace(r'(?m)^DEFAULT_ISODEP_ROUTE=0x01$', 'DEFAULT_ISODEP_ROUTE=0xC0')
        .regex_replace(r'(?m)^DEFAULT_SYS_CODE_ROUTE=0x01$', 'DEFAULT_SYS_CODE_ROUTE=0xC0')
        .regex_replace(r'(?m)^DEFAULT_OFFHOST_ROUTE=0x02$', 'DEFAULT_OFFHOST_ROUTE=0xC0')
        .regex_replace(r'(?m)^OFFHOST_ROUTE_ESE=\{01\}$', 'OFFHOST_ROUTE_ESE={C0}')
        .regex_replace(r'(?m)^OFFHOST_ROUTE_UICC=\{02:03\}$', 'OFFHOST_ROUTE_UICC={80:81}'),

    'vendor/etc/init/libxiaomi_qcril.rc': blob_fixup()
        .regex_replace(r'service xiaomi_modem(_cust)?_sh\b[\s\S]*?\n(?=\S|$)', ''),
    'odm/etc/init/vendor.xiaomi.hw.touchfeature-service.rc': blob_fixup()
        .regex_replace(r'service touch-kmsg-init-sh\b[\s\S]*?\n(?=\S|$)', ''),

    (
        'odm/lib64/camera/components/com.qti.node.dewarp.so',
        'odm/lib64/hw/com.qti.chi.override.so',
        'odm/lib64/libcamximageformatutils.so',
        'odm/lib64/libchifeature2.so',
        'odm/lib64/vendor.qti.hardware.camera.offlinecamera-service-impl.so',
        'vendor/lib64/libqvrservice.so'
    ): blob_fixup()
        .replace_needed(
            'android.hardware.graphics.allocator-V1-ndk.so',
            'android.hardware.graphics.allocator-V2-ndk.so'
        ),

    (
        'odm/lib64/camera/plugins/com.xiaomi.plugin.gainmap.so',
        'odm/lib64/camera/plugins/com.xiaomi.plugin.jpegrAggr.so'
    ): blob_fixup()
        .replace_needed(
            'libultrahdr.so',
            'libultrahdr_annibale.so'
        ),

    'odm/lib64/hw/camera.qcom.so': blob_fixup()
        .replace_needed(
            'android.hardware.sensors-V2-ndk.so',
            'android.hardware.sensors-V3-ndk.so'
        ),

    (
        'odm/lib64/hw/fingerprint.qcom_us.default.so',
        'odm/lib64/libqc_hal.so'
    ): blob_fixup()
        .replace_needed(
            'android.hardware.biometrics.fingerprint-V5-ndk.so',
            'android.hardware.biometrics.fingerprint-V4-ndk.so'
        ),

    (
        'odm/lib64/libAncHumanPreviewBokeh.so',
        'odm/lib64/libMiEmojiEffect.so',
        'odm/lib64/libMiPhotoFilter.so',
        'odm/lib64/libMiVideoFilter.so',
        'odm/lib64/libarcsoft_beautyshot.so',
        'odm/lib64/libwa_widelens_undistort.so'
    ): blob_fixup()
        .clear_symbol_version('AHardwareBuffer_allocate')
        .clear_symbol_version('AHardwareBuffer_describe')
        .clear_symbol_version('AHardwareBuffer_lockPlanes')
        .clear_symbol_version('AHardwareBuffer_release')
        .clear_symbol_version('AHardwareBuffer_unlock')
        .clear_symbol_version('AHardwareBuffer_lock')
        .clear_symbol_version('AHardwareBuffer_isSupported'),

    (
        'odm/lib64/libaudioroute_ext.so',
        'vendor/lib64/libagm.so',
        'vendor/lib64/libar-pal.so',
        'vendor/lib64/libmcs.so',
        'vendor/lib64/libmikaraoke.so',
        'vendor/lib64/libtiantongpal.so',
    ): blob_fixup()
        .replace_needed(
            'libaudioroute.so',
            'libaudioroute_annibale.so'
        ),

    (
        'odm/lib64/libcom.xiaomi.grallocutils.so',
        'odm/lib64/libmicamera_hal_core.so',
    ): blob_fixup()
        .replace_needed(
            'libui.so',
            'libui-xiaomi.so'
        ),

    'system_ext/lib64/libwfdcommonutils.so': blob_fixup()
        .remove_needed('libheif.so'),

    'system_ext/lib64/libwfdmmsrc_system.so': blob_fixup()
        .add_needed('libgui_shim.so'),

    'system_ext/lib64/libwfdnative.so': blob_fixup()
        .add_needed('libbinder_shim.so')
        .add_needed('libinput_shim.so'),

    'system_ext/lib64/libwfdservice.so': blob_fixup()
        .replace_needed(
            'android.media.audio.common.types-V4-cpp.so',
            'android.media.audio.common.types-V6-cpp.so'
        ),

    (
        'vendor/bin/wfdhdcphalservice',
        'vendor/bin/wfdvndservice'
    ): blob_fixup()
        .replace_needed(
            'libwfdhdcpservice_proprietary.so',
            'libwfdhdcpservice_annibale.so'
        ),

    (
        'vendor/etc/seccomp_policy/qesdksec.policy',
        'vendor/etc/seccomp_policy/qsap_qapeservice.policy',
        'vendor/etc/seccomp_policy/syshealthmon.policy'
    ): blob_fixup()
        .add_line_if_missing('lseek: 1'),

    'vendor/etc/seccomp_policy/gnss@2.0-qsap-location.policy': blob_fixup()
        .add_line_if_missing('sched_get_priority_min: 1')
        .add_line_if_missing('sched_get_priority_max: 1'),

    'vendor/lib64/android.hardware.bluetooth.audio-impl_prebuilt.so': blob_fixup()
        .replace_needed(
            'libbluetooth_audio_session_aidl.so',
            'libbluetooth_audio_session_aidl_prebuilt.so'
        ),

    (
        'vendor/lib64/hw/android.hardware.bluetooth.audio_sw.so',
        'vendor/lib64/libaudio_aidl_conversion_common_ndk_prebuilt.so',
    ): blob_fixup ()
        .replace_needed(
            'android.media.audio.common.types-V6-ndk.so',
            'android.media.audio.common.types-V3-ndk.so'
        ),

    'vendor/lib64/hw/libaudiocorehal.qti.so': blob_fixup()
        .replace_needed(
            'android.hardware.audio.core.sounddose-V1-ndk.so',
            'android.hardware.audio.core.sounddose-V2-ndk.so'
        )
        .replace_needed(
            'libaudio_aidl_conversion_common_ndk.so',
            'libaudio_aidl_conversion_common_ndk_prebuilt.so'
        ),

    'vendor/lib64/hw/libaudioeffecthal.qti.so': blob_fixup()
        .replace_needed(
            'android.media.audio.common.types-V6-ndk.so',
            'android.media.audio.common.types-V3-ndk.so'
        )
        .replace_needed(
            'libtinyxml2.so',
            'libtinyxml2-v36.so'
        ),

    'vendor/lib64/libaudioserviceexampleimpl.so': blob_fixup()
        .add_needed('libaudioutils_shim.so')
        .replace_needed(
            'android.hardware.bluetooth.audio-impl.so',
            'android.hardware.bluetooth.audio-impl_prebuilt.so'
        )
        .replace_needed(
            'android.media.audio.common.types-V6-ndk.so',
            'android.media.audio.common.types-V3-ndk.so'
        )
        .replace_needed(
            'libbluetooth_audio_session_aidl.so',
            'libbluetooth_audio_session_aidl_prebuilt.so'
        )
        .replace_needed(
            'libaudio_aidl_conversion_common_ndk.so',
            'libaudio_aidl_conversion_common_ndk_prebuilt.so'
        ),

    'vendor/lib64/libcameraopt.so': blob_fixup()
        .add_needed('libprocessgroup_shim.so'),

    (
        'vendor/lib64/libcapiv2uvvendor.so',
        'vendor/lib64/liblistensoundmodel2vendor.so',
        'vendor/lib64/libVoiceSdk.so',
    ): blob_fixup()
        .replace_needed(
            'libtensorflowlite_c.so',
            'libtensorflowlite_c_vendor.so',
        ),

    (
        'odm/lib64/libbarrage.so',
        'vendor/bin/displayfeature',
    ): blob_fixup()
        .replace_needed(
            'libtflite.so',
            'libtflite_vendor.so',
        ),

    'vendor/lib64/libtflite_vendor.so': blob_fixup()
        .replace_needed(
            'libruy.so',
            'libruy_vendor.so',
        ),

    (
        'vendor/lib64/libqcodec2_core.so',
        'vendor/lib64/libui-xiaomi.so',
    ): blob_fixup()
        .replace_needed(
            'android.hardware.graphics.common-V5-ndk.so',
            'android.hardware.graphics.common-V7-ndk.so'
        ),

    (
        'vendor/lib64/soundfx/libdlbvolaidl.so',
        'vendor/lib64/soundfx/libhwdapaidl.so',
        'vendor/lib64/soundfx/liblvacfsprocessingaidl.so',
        'vendor/lib64/soundfx/libmiwndnsprocessingaidl.so',
        'vendor/lib64/soundfx/libspatializeraidl.so',
        'vendor/lib64/soundfx/libswgamedapaidl.so',
        'vendor/lib64/soundfx/libswspatializeraidl.so',
        'vendor/lib64/libmisoundfx_aidl_ext.so',
        'vendor/lib64/libswspatializeraidl_ext.so',
    ): blob_fixup()
        .replace_needed(
            'android.media.audio.common.types-V6-ndk.so',
            'android.media.audio.common.types-V3-ndk.so'
        ),

    'vendor/lib64/libqcrilNrVoiceModule.so': blob_fixup()
        .sig_replace('a1 00 80 52 22', 'a1 00 80 52 02'),

    'vendor/lib64/libultrahdr_annibale.so': blob_fixup()
        .replace_needed(
            'libjpegdecoder.so',
            'libjpegdecoder_annibale.so'
        )
        .replace_needed(
            'libjpegencoder.so',
            'libjpegencoder_annibale.so'
        ),

    'vendor/lib64/libwfdmmsrc_proprietary.so': blob_fixup()
        .replace_needed(
            'android.media.audio.common.types-V2-ndk.so',
            'android.media.audio.common.types-V3-ndk.so'
        ),
}  # fmt: skip

# Keep the stock V1 Codec2 dependency closure separate from platform V2.
blob_fixups[(
    'vendor/bin/hw/vendor.qti.media.c2@1.0-service',
    'vendor/bin/hw/vendor.qti.media.c2audio@1.0-service',
    'vendor/lib64/libcodec2_aidl_annibale.so',
    'vendor/lib64/libcodec2_hal_common_annibale.so',
    'vendor/lib64/libcodec2_hidl_plugin_annibale.so',
    'vendor/lib64/libcodec2_vndk_annibale.so',
    'vendor/lib64/libqc2audio_base.so',
    'vendor/lib64/libqc2audio_basecodec.so',
    'vendor/lib64/libqc2audio_core.so',
    'vendor/lib64/libqc2audio_hooks.so',
    'vendor/lib64/libqc2audio_hwaudiocodec.so',
    'vendor/lib64/libqc2audio_platform.so',
    'vendor/lib64/libqc2audio_swaudiocodec.so',
    'vendor/lib64/libqc2audio_utils.so',
    'vendor/lib64/libqcodec2_base.so',
    'vendor/lib64/libqcodec2_basecodec.so',
    'vendor/lib64/libqcodec2_core.so',
    'vendor/lib64/libqcodec2_cvpfilter.so',
    'vendor/lib64/libqcodec2_filterbase.so',
    'vendor/lib64/libqcodec2_hooks.so',
    'vendor/lib64/libqcodec2_imgtxrfilter.so',
    'vendor/lib64/libqcodec2_mockfilter.so',
    'vendor/lib64/libqcodec2_platform.so',
    'vendor/lib64/libqcodec2_streaminteg_filter.so',
    'vendor/lib64/libqcodec2_utils.so',
    'vendor/lib64/libqcodec2_v4l2codec.so',
    'vendor/lib64/libsamplefilterplugin.so',
    'vendor/lib64/libstreamprocessor.so',
    'vendor/lib64/libvideotxr.so',
    # Qualcomm filter plugins dlopen()ed by the same service (TargetSpec codec plugins): keep them on the
    # isolated copy too, otherwise one process loads two libcodec2_vndk copies.
    'vendor/lib64/libdolbydecoderprocessor.so',
    'vendor/lib64/libqc2vppfilter.so',
    'vendor/lib64/libqcodec2_dolbydecoderfilter.so',
    'vendor/lib64/libqcodec2_psfilter.so',
    'vendor/lib64/libqcodec2_rffilter.so',
    'vendor/lib64/libqcodec2_srfilter.so',
    'vendor/lib64/libqcodec2_videofrcfilter.so',
)] = blob_fixup() \
    .replace_needed('libcodec2_aidl.so', 'libcodec2_aidl_annibale.so') \
    .replace_needed('libcodec2_hidl_plugin.so', 'libcodec2_hidl_plugin_annibale.so') \
    .replace_needed('libcodec2_vndk.so', 'libcodec2_vndk_annibale.so') \
    .replace_needed('libcodec2_hal_common.so', 'libcodec2_hal_common_annibale.so')

module = ExtractUtilsModule(
    'annibale',
    'xiaomi',
    blob_fixups=blob_fixups,
    lib_fixups=lib_fixups,
    namespace_imports=namespace_imports,
    add_firmware_proprietary_file=True,
)

if __name__ == '__main__':
    utils = ExtractUtils.device(module)
    utils.run()
