#!/bin/bash
#
# SPDX-FileCopyrightText: 2026 Xinyu Wu
# SPDX-License-Identifier: Apache-2.0
#
# extract-os4.sh CN_OTA
#
# Regenerates device/xiaomi/annibale-kernel and vendor/xiaomi/annibale for this tree from the stock Xiaomi full OTA
#   annibale-ota_full-OS4.0.6.0.XPKCNXM-user-17.0-0207c91df5.zip   (public on bigota.d.miui.com)
# Start from the repos in the local manifest (community kernel and vendor trees); the result is the exact tree
# this ROM is built from. Needs ~25 GB free in TMPDIR for the unpacked OTA.
#
set -euo pipefail

[ $# -eq 1 ] || { sed -n '6,11p' "$0"; exit 1; }
CN=$(readlink -f "$1")
HERE=$(dirname "$(readlink -f "$0")")
for t in unlz4 fsck.erofs unzip cpio java; do command -v $t >/dev/null || { echo "missing host tool: $t"; exit 1; }; done
KERNEL=$HERE/../annibale-kernel

check() {  # file sha256
    echo "checking $(basename "$1")"
    echo "$2  $1" | sha256sum -c --quiet - || { echo "unexpected $1"; exit 1; }
}
check "$CN" 98a1fcb4f09c8c520e666c72ab48773f1eb574f822850c74698de1628b1fc355

echo "== kernel and modules (CN OS4.0.6.0)"
(cd "$KERNEL" && ./extract-files.py "$CN")
# matt, mibbr, miicmpfilter: HyperOS-only network modules driven by framework services this ROM does not ship.
# No module depends on them and they depend on nothing (modules.dep).
M=$KERNEL/modules/vendor_dlkm
sed -i -E '/^(matt|mibbr|miicmpfilter)\.ko$/d' "$M/modules.load"
for m in matt mibbr miicmpfilter; do grep -qx "blocklist $m" "$M/modules.blocklist" || echo "blocklist $m" >> "$M/modules.blocklist"; done

echo "== vendor (CN OS4.0.6.0)"
(cd "$HERE" && ./extract-files.py "$CN")
echo "done"
