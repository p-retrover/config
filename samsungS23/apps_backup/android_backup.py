#!/usr/bin/env python3
"""Lean Android user-app backup with best-effort icon extraction."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

PLAY_INSTALLERS = {"com.android.vending"}
SAMSUNG_STORE_INSTALLERS = {
    "com.sec.android.app.samsungapps",
    "com.samsung.android.app.updatecenter",
    "com.samsung.android.goodlock",
}
ICON_EXTS = (".png", ".webp", ".jpg", ".jpeg")


def adb(serial: str | None, *args: str, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    cmd = ["adb"]
    if serial:
        cmd += ["-s", serial]
    cmd += list(args)
    res = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"adb failed: {' '.join(cmd)}\n{(res.stderr or res.stdout).strip()}")
    return res


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def list_user_apps(serial: str | None) -> dict[str, str | None]:
    out = adb(serial, "shell", "pm list packages --user 0 -3 -i").stdout
    apps: dict[str, str | None] = {}
    for line in out.splitlines():
        m = re.match(r"^package:(\S+?)(?:\s+installer=(\S*))?$", line.strip())
        if m:
            apps[m.group(1)] = m.group(2) or None
    return dict(sorted(apps.items()))


def get_app_label(serial: str | None, pkg: str) -> str | None:
    out = adb(serial, "shell", f"cmd package dump {shlex.quote(pkg)}", timeout=60).stdout
    m = re.search(r"non-localized label=([^\r\n]+)", out)
    return m.group(1).strip() if m else None


def package_apks(serial: str | None, pkg: str) -> list[str]:
    out = adb(serial, "shell", f"pm path --user 0 {shlex.quote(pkg)}").stdout
    return [line.removeprefix("package:").strip() for line in out.splitlines() if line.startswith("package:")]


def extract_apk_icon(apk_paths: list[Path], out_dir: Path, pkg: str, aapt2: str | None) -> str | None:
    """Best-effort icon extraction from pulled APKs (aapt2 -> ZIP launcher fallback)."""
    # 1. aapt2 badging (highest DPI entry)
    if aapt2:
        for apk in apk_paths:
            if not apk.exists():
                continue
            res = subprocess.run(
                [aapt2, "dump", "badging", str(apk)],
                text=True,
                capture_output=True,
                check=False,
            )
            if res.returncode == 0:
                matches = re.findall(r"application-icon-\d+:'([^']+)'", res.stdout)
                with zipfile.ZipFile(apk) as zf:
                    names = set(zf.namelist())
                    for entry in reversed(matches):
                        if entry in names and entry.lower().endswith(ICON_EXTS):
                            ext = Path(entry).suffix.lower() or ".png"
                            dest = out_dir / "icons" / f"{pkg}{ext}"
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(zf.read(entry))
                            return str(dest.relative_to(out_dir))

    # 2. Fallback: scan APK ZIPs for launcher/icon raster assets
    candidates: list[tuple[int, Path, str]] = []
    for apk in apk_paths:
        if not apk.exists():
            continue
        with zipfile.ZipFile(apk) as zf:
            for name in zf.namelist():
                low = name.lower()
                if not low.endswith(ICON_EXTS):
                    continue
                if not any(k in low for k in ("ic_launcher", "launcher_icon", "app_icon", "mipmap", "drawable")):
                    continue
                score = 0
                if "ic_launcher" in low:
                    score += 50
                if "xxxhdpi" in low:
                    score += 40
                elif "xxhdpi" in low:
                    score += 30
                elif "xhdpi" in low:
                    score += 20
                elif "hdpi" in low:
                    score += 10
                if "foreground" in low:
                    score += 5
                candidates.append((score, apk, name))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    _, best_apk, best_entry = candidates[0]
    ext = Path(best_entry).suffix.lower() or ".png"
    dest = out_dir / "icons" / f"{pkg}{ext}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(best_apk) as zf:
        dest.write_bytes(zf.read(best_entry))
    return str(dest.relative_to(out_dir))


def fetch_play_icon(pkg: str, out_dir: Path) -> str | None:
    """Best-effort Play Store listing icon fetch."""
    url = f"https://play.google.com/store/apps/details?id={pkg}&hl=en&gl=US"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError):
        return None

    m = re.search(r"https://play-lh\.googleusercontent\.com/[A-Za-z0-9_-]+(?:=[^\"'\\s<>]+)?", html)
    if not m:
        return None
    img_url = m.group(0).split("=")[0] + "=s256"
    try:
        with urllib.request.urlopen(urllib.request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"}), timeout=10) as resp:
            data = resp.read()
            ctype = (resp.headers.get("Content-Type") or "").lower()
    except (urllib.error.URLError, TimeoutError):
        return None

    if not data:
        return None
    ext = ".webp" if "webp" in ctype else ".jpg" if "jpeg" in ctype else ".png"
    dest = out_dir / "icons" / f"{pkg}{ext}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return str(dest.relative_to(out_dir))


def cmd_backup(args: argparse.Namespace) -> int:
    out_dir = args.out.expanduser().resolve()
    apks_root = out_dir / "apks"
    apks_root.mkdir(parents=True, exist_ok=True)
    aapt2 = shutil.which("aapt2")

    apps = list_user_apps(args.serial)
    play_apps: list[dict] = []
    non_play_apps: list[dict] = []
    failures: list[dict[str, str]] = []

    for i, (pkg, installer) in enumerate(apps.items(), 1):
        label = get_app_label(args.serial, pkg) if args.labels else None
        if installer in PLAY_INSTALLERS:
            icon_rel = fetch_play_icon(pkg, out_dir) if args.play_icons else None
            play_apps.append({"package": pkg, "label": label, "installer": installer, "icon": icon_rel})
            print(f"[{i}/{len(apps)}] play {pkg}{' [icon]' if icon_rel else ''}")
            continue

        remote_paths = package_apks(args.serial, pkg)
        if not remote_paths:
            failures.append({"package": pkg, "error": "no apk paths"})
            continue

        pkg_dir = apks_root / pkg
        pkg_dir.mkdir(parents=True, exist_ok=True)
        pulled: list[str] = []
        hashes: dict[str, str] = {}

        try:
            for idx, remote in enumerate(remote_paths):
                name = Path(remote).name or f"split_{idx}.apk"
                if (pkg_dir / name).exists():
                    name = f"{Path(name).stem}_{idx}.apk"
                dest = pkg_dir / name
                adb(args.serial, "pull", remote, str(dest))
                rel = str(dest.relative_to(out_dir))
                pulled.append(rel)
                hashes[rel] = sha256_file(dest)

            icon_rel = extract_apk_icon([out_dir / p for p in pulled], out_dir, pkg, aapt2)
            non_play_apps.append({
                "package": pkg,
                "label": label,
                "installer": installer,
                "apks": pulled,
                "sha256": hashes,
                "icon": icon_rel,
            })
            print(f"[{i}/{len(apps)}] apk  {pkg} ({len(pulled)} file){' [icon]' if icon_rel else ''}")
        except Exception as exc:
            failures.append({"package": pkg, "error": str(exc)})
            print(f"[{i}/{len(apps)}] err  {pkg}: {exc}")

    (out_dir / "manifest.json").write_text(
        json.dumps(
            {"play_store_apps": play_apps, "non_play_apps": non_play_apps, "failures": failures},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    play_txt = "\n".join(f"{item['label'] or item['package']} ({item['package']})" for item in play_apps)
    (out_dir / "play-store-apps.txt").write_text(play_txt + ("\n" if play_txt else ""), encoding="utf-8")

    restore_lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        f'SERIAL="${{1:-{args.serial or ""}}}"',
        'ADB=(adb ${SERIAL:+-s "$SERIAL"})',
        'DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"',
        "",
    ]
    for entry in non_play_apps:
        if not args.include_samsung_store and entry["installer"] in SAMSUNG_STORE_INSTALLERS:
            continue
        files = " ".join(f'"$DIR/{shlex.quote(p)}"' for p in entry["apks"])
        sub = "install-multiple" if len(entry["apks"]) > 1 else "install"
        restore_lines += [
            f"# {entry['label'] or entry['package']} ({entry['installer'] or 'sideloaded'})",
            f'"${{ADB[@]}}" {sub} -r {files}',
            "",
        ]

    restore_path = out_dir / "restore.sh"
    restore_path.write_text("\n".join(restore_lines), encoding="utf-8")
    restore_path.chmod(0o755)

    icon_count = sum(1 for x in non_play_apps + play_apps if x.get("icon"))
    print(f"\nPlay: {len(play_apps)} | APK: {len(non_play_apps)} | Icons: {icon_count} | Failed: {len(failures)}")
    return 0


def main() -> int:
    if not shutil.which("adb"):
        raise SystemExit("adb not found in PATH")
    p = argparse.ArgumentParser(description="Lean Android user-app backup with icons.")
    p.add_argument("--serial", default=os.environ.get("ANDROID_SERIAL"))
    p.add_argument("--out", type=Path, default=Path("android-apps-backup"))
    p.add_argument("--labels", action="store_true", help="Query app labels (slower).")
    p.add_argument("--play-icons", action="store_true", help="Also fetch Play Store icons over HTTP.")
    p.add_argument("--include-samsung-store", action="store_true", help="Keep Galaxy Store/Good Lock in restore.sh.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup", help="Pull non-Play APKs, extract icons, write manifest + restore.sh")
    args = p.parse_args()
    return cmd_backup(args) if args.cmd == "backup" else 0


if __name__ == "__main__":
    raise SystemExit(main())

