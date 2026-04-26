# Video Cutter

![Video Cutter — main window](UI.png)

Desktop GUI to trim videos with **FFmpeg** (local encode; **`ffmpeg` must be on your `PATH`**) or **DaVinci Resolve Studio** (Deliver preset — the Resolve automation path is built for **Studio**, not the free Resolve release). Uses **CustomTkinter**, optional **drag & drop** (`tkinterdnd2`), **OpenCV** preview, and multiple scene rows with export order options.

## Features (short)

- Load a video (browse or drag & drop), set **start/end** times per scene (VLC-style timecodes), optional **partial export** (checkboxes) and **sort by start time** vs list order.
- **FFmpeg**: NVENC or CPU H.264/HEVC from a dropdown; multi-scene builds use `filter_complex` + `concat`. Optional **“do not overwrite”** adds `_2`, `_3`, … before the extension if the output file already exists.
- **DaVinci Resolve Studio** (Windows only): imports the clip via scripting, appends trimmed segments to a timeline, and starts a **Deliver** render using your preset name from settings. **Free DaVinci Resolve is not supported** for this integration (media import / API usage).
- **Autosave** of scene rows (and related options) for the last loaded file path (`cutter_scene_autosave.json` next to the app). **Reset** clears that file when a video was loaded, so the next launch does not restore a session you explicitly cleared; closing the app still writes autosave whenever a file is loaded and there is something to persist.
- **Timeline converter** (collapsible): **import markers** (**EDL** / **FCPXML**, Browse) and **format conversion** (EDL ↔ CSV ↔ FCPXML) in one panel. A compact **checkbox** next to the panel title toggles **auto-remove exported scenes** after a successful **FFmpeg** or **DaVinci** run (no long label; the behavior is the same as before).

## Requirements

- **Python 3.10+** (recommended) for running from source; Python packages: see `requirements.txt`.
- **FFmpeg**: install FFmpeg and ensure the `ffmpeg` executable is on your system **`PATH`**. Local cuts and preview-related tooling invoke `ffmpeg` / `ffprobe` by name — if they are not found, encoding and some checks will fail (including the frozen **VideoCutter.exe** unless you ship FFmpeg separately or extend `PATH`).
- **DaVinci Resolve Studio** (Windows): required for the **DaVinci** button workflow (scripting, **ImportMedia**, timeline, Deliver). The free **DaVinci Resolve** edition does **not** support the way this app loads and processes media through the API; use **Studio**.

## Install (development)

1. Clone or copy the project (exclude private folders per your policy).
2. Run **`install.bat`** (or `python -m pip install -r requirements.txt`).
3. Start the app: **`python cutter.py`** or your existing launcher batch file.

## One-file EXE (`onefile.bat` + `VideoCutter.spec`)

1. Install PyInstaller: `pip install pyinstaller`.
2. Run **`onefile.bat`**, which builds from **`VideoCutter.spec`** (one-file, windowed, bundled CustomTkinter / optional `tkinterdnd2`).
3. Find **`dist\VideoCutter.exe`**. PyInstaller does **not** bundle FFmpeg — **`ffmpeg` / `ffprobe` must still be on `PATH`** on the target PC. If something is still missing at runtime, extend **`VideoCutter.spec`** (e.g. more `collect_all(...)` or `hiddenimports`) and rebuild — keep the spec **committed** so GitHub and teammates get the same recipe.

## Configuration

- **`cutter_app_config.json`** — created next to the script: DaVinci preset, output folder, optional Resolve paths, **UI language** (`en` / `de`).
- First launch defaults to **English**; change language under **⚙ Settings**.

## License

This project is released under the **MIT License** — see `LICENSE`, unless you explicitly choose another license for your fork.
