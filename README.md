# JBA Video Downloader v1.0

A professional, dark-themed desktop video download manager built with Python.

## Quick Start

```bash
# First run – auto-installs required packages
python jba_downloader.py

# Or install manually first
pip install -r requirements.txt
python jba_downloader.py
```

## Requirements
- Python 3.8+
- FFmpeg (must be installed separately for MP3 conversion and some formats)
  - Windows: https://ffmpeg.org/download.html (add to PATH)
  - macOS:   `brew install ffmpeg`
  - Ubuntu:  `sudo apt install ffmpeg`

## Features

| Feature | Details |
|---|---|
| Supported sites | YouTube, Vimeo, Twitter/X, TikTok, Dailymotion, and 1000+ others via yt-dlp |
| Quality selection | Best, 1080p, 720p, 480p, 360p, MP3 |
| Concurrent downloads | Configurable 1–6 (default 3) |
| Pause & Resume | Full pause/resume via yt-dlp partial files (.part) |
| Playlist support | Auto-detects playlists, choose single video or all |
| Playlist UI | Collapsible group with progress summary |
| State persistence | All downloads & state saved in `~/.jba_downloader/` |
| Transcription | Optional via `openai-whisper` (install prompt inside app) |
| Error handling | Retry button, error message display, resume after network failure |

## Transcription (Optional)

Click the ◈ button on any completed download. The app will offer to install
`openai-whisper` if not present. Model sizes:

- **tiny** – ~39MB, very fast
- **base** – ~74MB, recommended
- **small** – ~244MB, better accuracy
- **medium** – ~769MB, high accuracy
- **large** – ~1.5GB, best quality

## State & Settings Location

```
~/.jba_downloader/
  state.json     ← all download history
  settings.json  ← user preferences
  tmp/           ← temp audio for transcription
```
