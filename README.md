# Linux Video Recording & Media Suite

A lightweight, zero-bloat Python + Tkinter desktop suite for post-processing screen recordings and managing local video libraries.

## Included Tools
1. **Auto Trim Videos (`auto_trim.py`)**: Automatically snips leading/trailing silence and frozen frames via FFmpeg, auto-crops vertical pillarbox bars (with NVIDIA NVENC + `libx264` CPU fallback), skips active OBS recordings safely, and moves originals to Trash.
2. **Video Renamer (`renamer.py`)**: Batch-renames clips sequentially with live before/after previews and one-click Undo.
3. **Video Duplicate Finder (`dedupe.py`)**: Scans video directories using size, partial hash, and byte-verified SHA-256 matching while ignoring `.trickplay` metadata folders.

## Requirements
- Python 3.8+ with Tkinter (`sudo apt install python3-tk`)
- FFmpeg & FFprobe (`sudo apt install ffmpeg`)

## Usage
```bash
python3 auto_trim.py
python3 renamer.py
python3 dedupe.py
```
## Screenshots

### Auto Trim Videos
![Auto Trim Videos](auto-trim-clean.png)

### Video Renamer
![Video Renamer](<Screenshot from 2026-12-29 15-48-12.png>)

### Video Duplicate Finder
![Video Duplicate Finder](<Screenshot from 2026-12-29 15-48-15.png>)

