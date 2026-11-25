# Annibale HyperOS Camera

The ROM ships the stock HyperOS Camera (MiuiCamera 6.7.000480.0 from CN OS4.0.6.0.XPKCNXM) with a small,
source-built `annibale-miui-camera-framework` shared library. No bootclasspath changes. The APK and its permission
files install in system_ext because it uses private platform JNI dependencies.

`patch_camera67.py` runs as the MiuiCamera.apk fixup of extract-files.py. It checks the stock APK hash, applies the
adaptations below and checks the hash of its byte-reproducible output; the ROM build signs it with the platform key.
It reuses the helpers of `patch_camera.py`, the original HyperOS Camera 6.3 adaptation.

- shared-library linkage for `annibale-miui-camera-framework`;
- the non-MIUI consent flow;
- AI/OZO audio and wind-noise recording extensions report unsupported (recording stays on the normal audio stack);
- gallery handoff of the captured media;
- the vendor metadata keys of `camera-keys.txt` (all keys known to both the app and the HAL, except
  `com.xiaomi.camera.supportedfeatures.satPip`, which crashes the camera provider);
- a same-signature overlayable launcher icon; `icon-overlay/` provides adaptive and monochrome layers.

The stock MiSys common/core services supply the camera storage handoff for watermark/LUT files. Device policy grants
the app background-capture Binder access and MiSys discovery; SELinux stays enforcing.

Set TARGET_INCLUDE_ANNIBALE_MIUI_CAMERA := false before inheriting device.mk to omit the camera app.

Limits: MIUI cloud configuration returns defaults; proprietary display tuning and MiMotion are not implemented;
Motion Photo needs `ro.product.camera.livephoto.support=3` and a gallery that plays it; generic gallery review is
blocked while the keyguard is locked; Xiaomi-signed APK updates cannot update the patched camera.
