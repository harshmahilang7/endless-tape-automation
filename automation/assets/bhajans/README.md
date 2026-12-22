# 2.5D Bhajan Drop-In Folder

Drop any authentic Hindi devotional Bhajan `.mp3` or `.wav` (for example, generated via Suno or Udio) into this folder, plus an optional `.srt` file with the same base name for synced Hindi lyrics.

- `default_bg.png` & `default_cutout.png`: Pre-staged 0-credit 2.5D Krishna temple background and transparent cutout used automatically if Google Flow is not invoked.
- Run **2.5D Bhajan 2K Stream Autopilot** from GitHub Actions (`.github/workflows/bhajan_25d.yml`) with `target_seconds: 28800` for a full **8-hour 2K (`2560x1440`)** stream or `0` for song length.
