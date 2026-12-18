# Android App Backup (Samsung / User 0)

A lean, read-only backup strategy for user-installed Android apps (`user 0`, `-3` third-party packages) designed to keep storage small while preserving the ability to restore non-Play Store apps via ADB.

## Directory Layout

```text
<backup-dir>/
├── manifest.json          # Structured record of Play Store apps, non-Play apps, hashes, icons, and failures
├── play-store-apps.txt    # Plain-text list of Play Store apps (package names / labels)
├── restore.sh             # Executable ADB restore script for non-Play APKs
├── apks/                  # Pulled APK files (including split APKs) for non-Play apps only
│   └── <package_name>/
│       └── base.apk
└── icons/                 # Best-effort extracted app icons (<package_name>.<ext>)
```

## What Is Backed Up

* **User-installed apps only (`pm list packages --user 0 -3 -i`):** Focuses on apps installed in the primary user profile (Owner / user `0`).
* **Play Store apps (`com.android.vending`):**
  * Stored as metadata only (`package`, `installer`, optional `label`).
  * Optional listing icons saved to `icons/` if `--play-icons` is used.
  * Listed in `play-store-apps.txt` for quick manual or store-based reinstallation.
* **Non-Play apps (F-Droid, APKUpdater, direct/sideloaded APKs):**
  * Full APK files pulled into `apks/<package_name>/` (handles split APKs via `install-multiple`).
  * SHA-256 checksums recorded in `manifest.json`.
  * Best-effort icon extraction saved to `icons/` using `aapt2` (highest DPI raster icon) with a ZIP launcher-asset fallback.
  * Included in `restore.sh` for offline ADB reinstallation.

## What Is NOT Backed Up

* **Private app data:** Logins, local databases, chat histories, settings, and 2FA seeds are not accessible via ADB on non-rooted devices. Export sensitive data (e.g., Aegis vaults, notes, authenticator seeds) separately.
* **Play Store APKs:** Excluded intentionally to avoid bulk; reinstall these directly from the Play Store using `play-store-apps.txt`.
* **System / preloaded apps:** Excluded by default.
* **Work Profile / Secure Folder:** Scope is strictly Android user `0` (Owner).
* **Galaxy Store / Good Lock noise (in `restore.sh`):** By default, packages installed by `com.sec.android.app.samsungapps`, `com.samsung.android.app.updatecenter`, and `com.samsung.android.goodlock` are omitted from `restore.sh` (pass `--include-samsung-store` if you want them included).
* **Edge-case icons / language packs:** Apps that only ship adaptive XML icons or non-launcher resource packages (such as TTS/voice/language packs) may have `"icon": null` in `manifest.json`.

## Usage

### Create / Update Backup

```bash
# Non-Play APKs + offline APK icons (using aapt2)
python3 android_backup.py --serial <SERIAL> --out ~/backups/s23-apps backup

# Also fetch Play Store icons over HTTP
python3 android_backup.py --serial <SERIAL> --out ~/backups/s23-apps --play-icons backup
```

Optional flags:

* `--labels`: Query app labels (slower).
* `--include-samsung-store`: Include Galaxy Store, Update Center, and Good Lock packages in `restore.sh`.

### Restore Non-Play Apps via ADB

```bash
~/backups/s23-apps/restore.sh <SERIAL>
```

> **Note:** Sideloaded and F-Droid apps remain installable via `adb install` regardless of Google's developer verification requirements. For on-device installs/updates of unverified apps, enable the one-time **Advanced Flow** under Developer Options.

## Requirements on Host (Fedora)

* `adb` (`sudo dnf install android-tools`)
* `aapt2` (from Android SDK Build-Tools, e.g. `android sdk install "build-tools/37.0.0"`, symlinked into `~/.local/bin/aapt2`) for reliable icon extraction.