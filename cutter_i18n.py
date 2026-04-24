"""UI strings for Video Cutter (English default, German optional)."""

from __future__ import annotations

from typing import Any

UI: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "Video Cutter",
        "status_ready": "Load a video — FFmpeg or DaVinci Deliver below",
        "video_source": "Video source",
        "drop_hint_ok": "Drop file here\n(MP4, MKV, MOV, …)",
        "drop_hint_no_dnd": "Drag & drop unavailable\n(use Browse)",
        "drop_dnd_fail": "Drag & drop unavailable\n(use Browse)",
        "no_file": "No file loaded",
        "browse": "Browse…",
        "ffmpeg_codec": "FFmpeg codec",
        "safe_out": "Do not overwrite output (on clash: _2, _3, …)",
        "scenes_title": "Scenes (start / end)",
        "scenes_hint": (
            "VLC-style times. “Slot” column: enter list position (1…n) and Enter to move the row. "
            "“Partial cut”: checkboxes on the left; only checked scenes export. "
            "In/Out apply to the active row (status line)."
        ),
        "hdr_slot": "Slot",
        "hdr_num": "#",
        "hdr_start": "Start",
        "hdr_end": "End",
        "chrono_chk": "Sort by start time",
        "add_scene": "+ Scene",
        "partial_cut": "Partial cut",
        "all_scenes": "All scenes",
        "preview_title": "Preview (OpenCV)",
        "preview_hint": (
            "Timeline: seek. Play / Pause / Stop. "
            "In (I) / Out (O) go to the active scene (status under “Scenes”). "
            "Keyboard I/O except in time fields."
        ),
        "no_video": "No video",
        "play": "Play",
        "pause": "Pause",
        "stop": "Stop",
        "mark_in": "In (I)",
        "mark_out": "Out (O)",
        "btn_ffmpeg": "FFmpeg",
        "btn_davinci": "DaVinci",
        "settings_title": "Settings — DaVinci",
        "settings_lang": "Language",
        "settings_lang_en": "English",
        "settings_lang_de": "German",
        "settings_davinci_header": "DaVinci Resolve (Deliver)",
        "settings_davinci_intro": (
            "Render preset: exactly as in Resolve Deliver (case sensitive). "
            "Leave empty for automatic fallbacks."
        ),
        "settings_preset": "Preset name",
        "settings_output_dir": "Output folder (Deliver)",
        "settings_optional_header": "Optional paths (empty = default search as in davinci_api)",
        "settings_optional_hint": "Resolve.exe, scripting modules folder, fusionscript.dll — only if non-standard.",
        "settings_resolve_exe": "Resolve.exe (optional)",
        "settings_resolve_modules": "Scripting modules folder (optional)",
        "settings_resolve_dll": "fusionscript.dll (optional)",
        "settings_browse": "…",
        "settings_save": "Save",
        "settings_cancel": "Cancel",
        "dlg_scenes": "Scenes",
        "dlg_reorder": "Order",
        "dlg_drag_drop": "Drag & drop",
        "dlg_error": "Error",
        "dlg_settings": "Settings",
        "dlg_player": "Player",
        "dlg_davinci": "DaVinci",
        "dlg_opencv": "OpenCV",
        "err_no_video": "Please load a video first (Browse or drag & drop).",
        "err_save_settings": "Could not save settings:\n{e}",
        "scene_keep_one": "At least one scene must remain.",
        "reorder_need_int": "Enter a whole number (list position 1 … number of scenes).",
        "dnd_need_video": "Please drop a supported video file.",
        "no_valid_drop": "No valid video in the drop.",
        "preview_open_fail": "Could not open: {name} (file in use?)",
        "preview_frame_hint": "Could not read preview at start — move the timeline or press Play.",
        "partial_none": "Partial cut: check at least one scene, or switch to “All scenes”.",
        "scene_row_fill": "Scene {row}: fill start and end.",
        "scene_row_bad_time": "Scene {row}: {detail}",
        "scene_row_order": "Scene {row}: end must be after start.",
        "no_valid_scenes": "No valid scenes.",
        "time_empty": "empty",
        "time_invalid": "invalid time: {raw!r}",
        "time_colons": "too many colons: {raw!r}",
        "opencv_missing": "opencv-python-headless is missing.\npip install opencv-python-headless",
        "player_need_video": "Load a video first.",
        "davinci_windows_only": "Resolve automation only works on Windows.",
        "davinci_import_fail": "davinci_api.py missing or import error:\n{e}",
        "ffmpeg_render_fail": "Render failed. See console for details.",
        "loaded": "Loaded: {name}",
        "status_ffmpeg_working": "FFmpeg ({label})…",
        "status_davinci_working": "DaVinci Resolve…",
        "status_davinci_done": "DaVinci done → {dir} ({name}…)",
        "status_davinci_err": "DaVinci error",
        "status_ffmpeg_err": "Render error (ffmpeg).",
        "status_done": "Done: {name}",
        "dlg_resolve": "DaVinci Resolve",
        "scene_status": "Active row for In/Out: {cur} of {n}  ·  Export: {sort} ({mode})",
        "sort_chrono": "by start time",
        "sort_list": "list order",
        "mode_partial": "checked scenes only",
        "mode_all": "all scenes",
        "fd_video": "Video",
        "fd_all": "All files",
        "ph_pos": "1…n",
        "ph_start": "00:00:00",
        "ph_end": "00:00:05",
    },
    "de": {
        "app_title": "Video Cutter",
        "status_ready": "Video laden — unten FFmpeg oder DaVinci Deliver",
        "video_source": "Videoquelle",
        "drop_hint_ok": "Datei hierher ziehen\n(MP4, MKV, MOV, …)",
        "drop_hint_no_dnd": "Datei hierher ziehen\n(tkinterdnd2 fehlt — pip install tkinterdnd2)",
        "drop_dnd_fail": "Drag & Drop nicht verfügbar\n(Datei über „Durchsuchen“ wählen)",
        "no_file": "Keine Datei geladen",
        "browse": "Durchsuchen…",
        "ffmpeg_codec": "FFmpeg-Codec",
        "safe_out": "Ausgabe nicht überschreiben (bei Kollision: _2, _3, …)",
        "scenes_title": "Szenen (Start / Ende)",
        "scenes_hint": (
            "VLC-Zeitformat. Spalte „Platz“: gewünschte Listenposition (1…n) eintragen und Enter — "
            "diese Zeile rutscht dorthin. „Teilschnitt“: nur angehakte Szenen exportieren. "
            "In/Out: aktive Zeile (Statuszeile)."
        ),
        "hdr_slot": "Platz",
        "hdr_num": "#",
        "hdr_start": "Start",
        "hdr_end": "Ende",
        "chrono_chk": "Nach Startzeit sortieren",
        "add_scene": "+ Szene",
        "partial_cut": "Teilschnitt",
        "all_scenes": "Alle Szenen",
        "preview_title": "Vorschau (OpenCV)",
        "preview_hint": (
            "Zeitleiste: Springen. Play / Pause / Stop. "
            "In (I) / Out (O) landen in der aktiven Szene (Statuszeile unter „Szenen“). "
            "Tastatur I/O außerhalb der Zeitfelder."
        ),
        "no_video": "Kein Video",
        "play": "Play",
        "pause": "Pause",
        "stop": "Stop",
        "mark_in": "In (I)",
        "mark_out": "Out (O)",
        "btn_ffmpeg": "FFmpeg",
        "btn_davinci": "DaVinci",
        "settings_title": "Einstellungen — DaVinci",
        "settings_lang": "Sprache",
        "settings_lang_en": "Englisch",
        "settings_lang_de": "Deutsch",
        "settings_davinci_header": "DaVinci Resolve (Deliver)",
        "settings_davinci_intro": (
            "Render-Preset: exakt wie in Resolve Deliver (Groß-/Kleinschreibung). "
            "Leer lassen für automatische Fallbacks."
        ),
        "settings_preset": "Preset-Name",
        "settings_output_dir": "Ausgabeordner (Deliver)",
        "settings_optional_header": "Optionale Pfade (leer = Standard-Suche wie in davinci_api)",
        "settings_optional_hint": "Resolve.exe, Scripting-Modules-Ordner, fusionscript.dll — nur bei abweichender Installation.",
        "settings_resolve_exe": "Resolve.exe (optional)",
        "settings_resolve_modules": "Scripting Modules-Ordner (optional)",
        "settings_resolve_dll": "fusionscript.dll (optional)",
        "settings_browse": "…",
        "settings_save": "Speichern",
        "settings_cancel": "Abbrechen",
        "dlg_scenes": "Szenen",
        "dlg_reorder": "Reihenfolge",
        "dlg_drag_drop": "Drag & Drop",
        "dlg_error": "Fehler",
        "dlg_settings": "Einstellungen",
        "dlg_player": "Player",
        "dlg_davinci": "DaVinci",
        "dlg_opencv": "OpenCV",
        "err_no_video": "Bitte erst ein Video auswählen oder per Drag & Drop laden.",
        "err_save_settings": "Speichern fehlgeschlagen:\n{e}",
        "scene_keep_one": "Mindestens eine Szene muss bestehen bleiben.",
        "reorder_need_int": "Bitte eine ganze Zahl (Listenposition 1 … Anzahl Szenen) eingeben.",
        "dnd_need_video": "Bitte eine unterstützte Videodatei ablegen.",
        "no_valid_drop": "Kein gültiges Video in der Ablage erkannt.",
        "preview_open_fail": "Konnte nicht öffnen: {name} (Datei von anderem Programm geöffnet?)",
        "preview_frame_hint": "Vorschau: Start-Frame nicht lesbar — Zeitleiste bewegen oder Play drücken.",
        "partial_none": "Teilschnitt: mindestens eine Szene anhaken, oder „Alle Szenen“ wählen.",
        "scene_row_fill": "Szene {row}: Start und Ende ausfüllen.",
        "scene_row_bad_time": "Szene {row}: {detail}",
        "scene_row_order": "Szene {row}: Ende muss nach Start liegen.",
        "no_valid_scenes": "Keine gültigen Szenen.",
        "time_empty": "leer",
        "time_invalid": "ungültige Zeit: {raw!r}",
        "time_colons": "zu viele Doppelpunkte: {raw!r}",
        "opencv_missing": "opencv-python-headless fehlt.\npip install opencv-python-headless",
        "player_need_video": "Bitte zuerst ein Video laden.",
        "davinci_windows_only": "Die Resolve-Automation funktioniert nur unter Windows.",
        "davinci_import_fail": "davinci_api.py fehlt oder Import-Fehler:\n{e}",
        "ffmpeg_render_fail": "Rendering fehlgeschlagen. Details in der Konsole.",
        "loaded": "Geladen: {name}",
        "status_ffmpeg_working": "FFmpeg ({label})…",
        "status_davinci_working": "DaVinci Resolve…",
        "status_davinci_done": "DaVinci fertig → {dir} ({name}…)",
        "status_davinci_err": "DaVinci-Fehler",
        "status_ffmpeg_err": "Fehler beim Rendern (ffmpeg).",
        "status_done": "Fertig: {name}",
        "dlg_resolve": "DaVinci Resolve",
        "scene_status": "Aktive Zeile für In/Out: {cur} von {n}  ·  Export: {sort} ({mode})",
        "sort_chrono": "Startzeit ↑",
        "sort_list": "Listen-Reihenfolge",
        "mode_partial": "nur angehakte Szenen",
        "mode_all": "alle Szenen",
        "fd_video": "Video",
        "fd_all": "Alle Dateien",
        "ph_pos": "1…n",
        "ph_start": "00:00:00",
        "ph_end": "00:00:05",
    },
}


def tr(lang: str, key: str, **kwargs: Any) -> str:
    lg = (lang or "en").lower()[:2]
    if lg not in UI:
        lg = "en"
    d = UI[lg]
    s = d.get(key) or UI["en"].get(key) or key
    if kwargs:
        try:
            return s.format(**kwargs)
        except Exception:
            return s
    return s
