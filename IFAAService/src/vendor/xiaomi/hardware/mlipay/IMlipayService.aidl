/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

package vendor.xiaomi.hardware.mlipay;

/**
 * Client-side copy of the AIDL vendor.xiaomi.hardware.mlipay.IMlipayService (V1) served by
 * /odm/bin/mlipayd on newer devices (e.g. annibale). Method order matters: transaction codes
 * were taken from vendor.xiaomi.hardware.mlipay-V1-ndk.so (alphabetical, 1..6).
 */
interface IMlipayService {
    int[] ifaa_get_idlist(int bioType);
    String ifaa_key_dump();
    int ifaa_key_get_version();
    int ifaa_key_load(String dataText, String signText);
    String ifaa_key_prepare();
    byte[] invoke_command(in byte[] param, int paramLength);
}
