#!/usr/bin/env python3
"""patch_camera67.py STOCK_APK OUT_APK: adapt HyperOS Camera 6.7.000480.0 (stock CN OS4.0.6.0.XPKCNXM) to this tree.

Ports the 6.3 adaptations of patch_camera.py (same directory) to 6.7 and admits the vendor metadata keys listed in
camera-keys.txt. Called by extract-files.py as the MiuiCamera.apk blob fixup; output is byte-reproducible.

Mapping 6.3 -> 6.7 (found by string constants / API calls):
  Df/b.a()            -> ei/c.a()        non-MIUI consent flow (return enum constant c)
  G1/a$a.k()          -> I1/a$a.c()      AI/OZO audio version -> 0 (no OZO)
  C6/a.e()            -> m7/a.f()        wind-noise suppression support -> false
  s8/e (key set f)    -> n9/f (HashMap f: name -> CaptureRequest.Key). On HyperOS the app takes every vendor key;
                         elsewhere only advertised ones. We add the vendor keys named in camera-keys.txt (562; all keys
                         both the app and the HAL know, except com.xiaomi.camera.supportedfeatures.satPip, which crashes
                         the camera provider) from getAllVendorKeys().
  Camera.Vd(Z)        -> jn/a$c.invokeSuspend + Camera method with the media-viewer intents (gallery handoff)
  manifest            -> uses-library annibale-miui-camera-framework; resources.arsc launcher-icon overlayable.
6.7 needs no new framework stubs: its only new HyperOS-framework calls (ActivityOptions.makeMiui*/makeHyperView*)
are guarded by miuix ActivityOptionsHelper support checks.
"""
import hashlib, importlib.util, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ANDROID_BUILD_TOP") or HERE.parents[3])
STOCK_SHA1 = "72351b8183649e8f4e23125118aac8d3e33a2b44"    # product/priv-app/MiuiCamera/MiuiCamera.apk, CN OS4.0.6.0
PATCHED_SHA1 = "4379c47ffc30a1e68644710f26ed8e0552f86c5e"  # output of this script
spec = importlib.util.spec_from_file_location("soy", HERE / "patch_camera.py")
soy = importlib.util.module_from_spec(spec); spec.loader.exec_module(soy)
KEYS = [k for k in (HERE / "camera-keys.txt").read_text().split() if k]
APKTOOL = ROOT / "prebuilts/extract-tools/common/apktool/apktool.jar"

def find(work, cls):
    hits = list(work.glob(f"smali*/{cls}.smali"))
    assert len(hits) == 1, (cls, hits)
    return hits[0]


def method(work, cls, signature, body):
    p = find(work, cls); text = p.read_text()
    pattern = r'(?ms)^\.method ' + re.escape(signature) + r'\n.*?^\.end method'
    text, n = re.subn(pattern, '.method ' + signature + '\n' + body + '\n.end method', text)
    assert n == 1, (cls, signature, n)
    p.write_text(text)


def patch_keys(work):
    p = find(work, "n9/f"); t = p.read_text()
    ctx = "    :cond_2\n    sget-object p2, Ldq/a;->n:Landroid/hardware/camera2/CameraCharacteristics$Key;"
    ctx_blank = ctx.replace("\n    sget", "\n\n    sget")
    c = ctx if ctx in t else ctx_blank
    assert t.count(c) == 1 and "allowlist_keys" not in t, "n9/f context changed"
    # constructor locals: bump by 2 so v3/v4 are free (p-registers are symbolic in smali)
    m = re.search(r"(?ms)^\.method public constructor <init>\(Landroid/hardware/camera2/CameraCharacteristics;[^\n]*\n(.*?)^\.end method", t)
    assert m and c in m.group(0)
    lm = re.search(r"\.locals (\d+)", m.group(0)); n = int(lm.group(1))
    v3, v4 = f"v{n}", f"v{n+1}"
    add = ["    :cond_2", "    # allowlist_keys: admit the vendor keys from camera-keys.txt (all defined by this HAL)",
           f"    new-instance {v3}, Ljava/util/HashSet;", f"    invoke-direct {{{v3}}}, Ljava/util/HashSet;-><init>()V"]
    for k in KEYS:
        add += [f'    const-string v0, "{k}"', f"    invoke-virtual {{{v3}, v0}}, Ljava/util/HashSet;->add(Ljava/lang/Object;)Z"]
    add += ["    invoke-virtual {p1}, Landroid/hardware/camera2/CameraCharacteristics;->getNativeCopy()Landroid/hardware/camera2/impl/CameraMetadataNative;",
            "    move-result-object v0",
            "    const-class v1, Landroid/hardware/camera2/CaptureRequest$Key;",
            "    invoke-virtual {v0, v1}, Landroid/hardware/camera2/impl/CameraMetadataNative;->getAllVendorKeys(Ljava/lang/Class;)Ljava/util/ArrayList;",
            "    move-result-object v0",
            "    if-eqz v0, :allowlist_keys_done",
            "    invoke-interface {v0}, Ljava/util/List;->iterator()Ljava/util/Iterator;",
            f"    move-result-object {v4}",
            "    :allowlist_keys_next",
            f"    invoke-interface {{{v4}}}, Ljava/util/Iterator;->hasNext()Z",
            "    move-result v0",
            "    if-eqz v0, :allowlist_keys_done",
            f"    invoke-interface {{{v4}}}, Ljava/util/Iterator;->next()Ljava/lang/Object;",
            "    move-result-object v0",
            "    check-cast v0, Landroid/hardware/camera2/CaptureRequest$Key;",
            "    invoke-virtual {v0}, Landroid/hardware/camera2/CaptureRequest$Key;->getName()Ljava/lang/String;",
            "    move-result-object v1",
            f"    invoke-virtual {{{v3}, v1}}, Ljava/util/HashSet;->contains(Ljava/lang/Object;)Z",
            "    move-result v2",
            "    if-eqz v2, :allowlist_keys_next",
            "    iget-object v2, p0, Ln9/f;->f:Ljava/util/HashMap;",
            "    invoke-virtual {v2, v1, v0}, Ljava/util/HashMap;->put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            "    goto :allowlist_keys_next",
            "    :allowlist_keys_done",
            "    iget-object v0, p0, Ln9/f;->f:Ljava/util/HashMap;",
            "    invoke-virtual {v0}, Ljava/util/HashMap;->size()I",
            "    move-result v0",
            "    invoke-static {v0}, Ljava/lang/String;->valueOf(I)Ljava/lang/String;",
            "    move-result-object v0",
            '    const-string v1, "ANBKEYS"',
            "    invoke-static {v1, v0}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I",
            "    sget-object p2, Ldq/a;->n:Landroid/hardware/camera2/CameraCharacteristics$Key;"]
    body = m.group(0).replace(lm.group(0), f".locals {n+2}", 1).replace(c, "\n".join(add), 1)
    p.write_text(t.replace(m.group(0), body, 1))
    return len(KEYS)


def patch_gallery(work):
    total = 0
    # Kotlin coroutine that opens the gallery / media viewer
    p = find(work, "jn/a$c"); t = p.read_text()
    t, n = re.subn(r"invoke-virtual \{([^}]+)\}, Landroid/app/Activity;->startActivity\(Landroid/content/Intent;\)V",
                   r"invoke-static {\1}, Lorg/lineageos/annibale/camera/GalleryCompat;->startActivity(Landroid/content/Context;Landroid/content/Intent;)V", t)
    p.write_text(t); total += n
    # Camera activity method(s) that build the media-viewer intents
    p = find(work, "com/android/camera/Camera"); t = p.read_text()
    out, pos = [], 0
    for m in re.finditer(r"(?ms)^\.method [^\n]*\n.*?^\.end method", t):
        blk = m.group(0)
        if "com.miui.mediaviewer" in blk or "GalleryHelper" in blk:
            blk, k = re.subn(r"invoke-virtual \{([^}]+)\}, L(?:android/content/Context|android/app/Activity|com/android/camera/Camera);->startActivity\(Landroid/content/Intent;\)V",
                             r"invoke-static {\1}, Lorg/lineageos/annibale/camera/GalleryCompat;->startActivity(Landroid/content/Context;Landroid/content/Intent;)V", blk)
            total += k
        out.append(t[pos:m.start()]); out.append(blk); pos = m.end()
    out.append(t[pos:]); p.write_text("".join(out))
    assert total >= 1, "gallery handoff context changed"
    return total


def patch(source, output):
    with tempfile.TemporaryDirectory(prefix="annibale-cam67-") as temp:
        work = Path(temp) / "d"
        subprocess.run(["java", "-Xmx8g", "-jar", str(APKTOOL), "d", "-r", "-j", "8", "-o", str(work), str(source)],
                       check=True, stdout=subprocess.DEVNULL)
        mf = work / "AndroidManifest.xml"; mf.write_bytes(soy.add_library(mf.read_bytes()))
        method(work, "ei/c", "public static a()Lei/c$c;", "    .locals 1\n    sget-object v0, Lei/c$c;->c:Lei/c$c;\n    return-object v0")
        method(work, "I1/a$a", "public final c()Ljava/lang/Object;",
               "    .locals 1\n    const/4 v0, 0x0\n    invoke-static {v0}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;\n    move-result-object v0\n    return-object v0")
        method(work, "m7/a", "public static f()Z", "    .locals 1\n    const/4 v0, 0x0\n    return v0")
        nk = patch_keys(work)
        ng = patch_gallery(work)
        print(f"patched: consent, OZO, WNS, keys +{nk}, gallery call sites {ng}", flush=True)
        built = Path(temp) / "patched.apk"
        subprocess.run(["java", "-Xmx8g", "-jar", str(APKTOOL), "b", "-j", "8", str(work), "-o", str(built)],
                       check=True, stdout=subprocess.DEVNULL)
        with zipfile.ZipFile(source) as before, zipfile.ZipFile(built) as after:
            for name in before.namelist():
                if name == "resources.arsc" or name.startswith(("assets/", "lib/", "res/")):
                    assert before.read(name) == after.read(name), name
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(built) as src, zipfile.ZipFile(output, "w") as dst:
            for entry in sorted(src.infolist(), key=lambda x: x.filename):
                item = zipfile.ZipInfo(entry.filename, (2009, 1, 1, 0, 0, 0))
                item.compress_type = entry.compress_type; item.external_attr = (0o100644 << 16)
                payload = src.read(entry)
                if entry.filename == "resources.arsc":
                    payload = soy.add_icon_overlay(payload)
                dst.writestr(item, payload, compresslevel=9)
    print(output, hashlib.sha256(output.read_bytes()).hexdigest()[:16])


def sha1(p):
    return hashlib.sha1(p.read_bytes()).hexdigest()


if __name__ == "__main__":
    source, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    digest = sha1(source)
    if digest == PATCHED_SHA1:          # already processed: keep
        if source != output:
            shutil.copyfile(source, output)
        sys.exit(0)
    if digest != STOCK_SHA1:
        sys.exit(f"Unknown MiuiCamera.apk (sha1 {digest}): review the patches before accepting another version")
    patch(source, output)
    if sha1(output) != PATCHED_SHA1:
        sys.exit(f"patched MiuiCamera.apk is not reproducible: sha1 {sha1(output)}")
