"""Video Cutter — GUI mit Design-Kit-Palette, Drag & Drop, Codec-Wahl und OpenCV-Player."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any, Callable, Optional

CONFIG_PATH = Path(__file__).resolve().parent / "cutter_app_config.json"
SCENE_AUTOSAVE_PATH = Path(__file__).resolve().parent / "cutter_scene_autosave.json"

import customtkinter as ctk
from PIL import Image

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:
    DND_FILES = None  # type: ignore[assignment]
    TkinterDnD = None  # type: ignore[assignment]

from theme_palette import PALETTE_DARK, PALETTE_LIGHT

BTN_RADIUS = 10
BTN_H = 36
FONT_APP_TITLE = ("Segoe UI Black", 18)
FONT_UI = ("Segoe UI", 14)
FONT_UI_SM = ("Segoe UI", 12)
FONT_HINT = ("Segoe UI", 11)
FONT_SECTION = ("Segoe UI Semibold", 15)
FONT_BTN = ("Segoe UI Black", 10)
FONT_BTN_PRIMARY = ("Segoe UI Black", 11)

# Anzeige-Label → FFmpeg-Argumente nach -to (Video)
FFMPEG_CODECS: dict[str, tuple[str, ...]] = {
    "H.264 NVENC (NVIDIA)": ("-c:v", "h264_nvenc", "-preset", "p6", "-cq", "18"),
    "HEVC NVENC (NVIDIA)": ("-c:v", "hevc_nvenc", "-preset", "p6", "-cq", "22"),
    "H.264 CPU (libx264)": ("-c:v", "libx264", "-preset", "medium", "-crf", "18"),
    "HEVC CPU (libx265)": ("-c:v", "libx265", "-preset", "medium", "-crf", "22"),
}


def normalize_ffmpeg_time_token(raw: str) -> str:
    s = raw.strip().lower().replace(" ", "")
    s = s.replace("h", ":").replace("m", ":").replace("s", "")
    return s


def parse_time_to_seconds(raw: str, *, lang: str = "en") -> float:
    from cutter_i18n import tr

    lg = lang if lang in ("en", "de") else "en"
    s = normalize_ffmpeg_time_token(raw)
    if not s:
        raise ValueError(tr(lg, "time_empty"))
    parts = s.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError as e:
        raise ValueError(tr(lg, "time_invalid", raw=raw)) from e
    raise ValueError(tr(lg, "time_colons", raw=raw))


def seconds_to_timecode(sec: float) -> str:
    """HH:MM:SS.mmm für Eingabefelder (VLC-ähnlich)."""
    if sec < 0:
        sec = 0.0
    ms = int(round((sec - int(sec)) * 1000))
    s_int = int(sec) + (1 if ms >= 1000 else 0)
    ms = ms % 1000
    h = s_int // 3600
    m = (s_int % 3600) // 60
    s = s_int % 60
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def parse_dropped_paths(data: str | bytes) -> list[Path]:
    if isinstance(data, (bytes, bytearray)):
        data = data.decode("utf-8", errors="replace")
    data = data.strip().strip("\x00")
    if not data:
        return []
    blocks = [b.strip() for b in re.split(r"[\n\r\x00]+", data) if b.strip()]
    if not blocks:
        blocks = [data]
    collected: list[Path] = []
    for block in blocks:
        block = re.sub(r"^file:(//)+", "", block.strip(), flags=re.I).strip()
        block = unquote(block)
        if sys.platform == "win32" and re.match(r"^/[a-zA-Z]:[/\\]", block):
            block = block[1:]
        out: list[str] = []
        rest = block
        while rest:
            if rest.startswith("{"):
                end = rest.find("}")
                if end == -1:
                    break
                out.append(rest[1:end])
                rest = rest[end + 1 :].lstrip()
            else:
                m = re.match(r"(\S+)", rest)
                if not m:
                    break
                out.append(m.group(1))
                rest = rest[m.end() :].lstrip()
        collected.extend(Path(p) for p in out if p)
    return collected


VIDEO_SUFFIXES = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".mpeg", ".mpg"}


def _ffprobe_has_audio_stream(path: Path) -> bool:
    """True wenn mindestens ein Audiostream existiert (ffprobe im PATH)."""
    kw: dict[str, Any] = dict(
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=45,
    )
    if sys.platform == "win32":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    try:
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(path),
            ],
            **kw,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    return r.returncode == 0 and bool((r.stdout or b"").decode("utf-8", errors="replace").strip())


class VideoCutterApp(ctk.CTk):
    @staticmethod
    def _normalize_lang(raw: Any) -> str:
        s = (str(raw) if raw is not None else "en").strip().lower()[:2]
        return s if s in ("en", "de") else "en"

    def _tr(self, key: str, **kwargs: Any) -> str:
        from cutter_i18n import tr

        return tr(self._lang, key, **kwargs)

    def __init__(self) -> None:
        ctk.set_default_color_theme("blue")
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=PALETTE_DARK["bg"])

        if TkinterDnD is not None:
            try:
                self.TkdndVersion = TkinterDnD._require(self)  # type: ignore[attr-defined]
            except Exception:
                pass

        self._pal: dict[str, str] = dict(PALETTE_DARK)
        self._appearance = ctk.StringVar(value="dark")

        self._window_w = 940
        self._window_h = 820
        self.geometry(f"{self._window_w}x{self._window_h}")
        self.minsize(720, 600)

        self.input_file: Path | None = None
        self.output_file: Path | None = None
        self._app_config: dict[str, str] = {}
        self._load_app_config()
        self._lang = self._normalize_lang(self._app_config.get("ui_language", "en"))
        self.title(self._tr("app_title"))
        self._settings_win: Optional[ctk.CTkToplevel] = None

        # --- OpenCV-Player ---
        self._cap: cv2.VideoCapture | None = None
        self._cap_path: Path | None = None
        self._player_fps: float = 25.0
        self._player_duration_sec: float = 1.0
        self._player_playing: bool = False
        self._player_after_id: str | None = None
        self._preview_ctk_image: ctk.CTkImage | None = None
        self._preview_placeholder: ctk.CTkImage | None = None
        self._player_pos_sec: float = 0.0
        self._slider_suppress: bool = False

        self._scene_rows: list[dict[str, Any]] = []
        self._active_scene_index: int = 0
        self._scenes_scroll: ctk.CTkScrollableFrame | None = None
        self._scene_select_mode: bool = False
        self._var_chrono_sort = ctk.BooleanVar(value=True)
        self._restoring_autosave: bool = False
        self._autosave_after_id: str | None = None

        self._var_auto_remove_exported = ctk.BooleanVar(value=False)
        self._var_import_format = ctk.StringVar(value="EDL")
        self._var_convert_from = ctk.StringVar(value="EDL")
        self._var_convert_to = ctk.StringVar(value="FCPXML")
        self._convert_src_var = ctk.StringVar(value="")
        self._convert_dst_var = ctk.StringVar(value="")
        self._pending_remove_indices: list[int] = []
        self._convert_expanded: bool = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build()
        self._apply_palette()
        self._try_restore_scene_autosave()
        self.protocol("WM_DELETE_WINDOW", self._on_close_request)
        self._place_main_window_centered()

    def _place_main_window_centered(self) -> None:
        self.update_idletasks()
        w, h = self._window_w, self._window_h
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - 24)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _place_toplevel_near_parent(self, win: ctk.CTkToplevel, w: int, h: int) -> None:
        """Popup nahe am Hauptfenster (rechts, sonst links bzw. in den sichtbaren Bereich)."""
        self.update_idletasks()
        win.update_idletasks()
        px = int(self.winfo_rootx())
        py = int(self.winfo_rooty())
        pw = int(self.winfo_width())
        ph = int(self.winfo_height())
        gap = 12
        scr_w = int(self.winfo_screenwidth())
        scr_h = int(self.winfo_screenheight())
        x = px + pw + gap
        y = py + max(0, (ph - h) // 2)
        if x + w > scr_w - 16:
            x = px - w - gap
        if x < 8:
            x = max(8, min(px + pw // 2 - w // 2, scr_w - w - 8))
        if y + h > scr_h - 48:
            y = max(8, scr_h - h - 48)
        if y < 8:
            y = 8
        win.geometry(f"{w}x{h}+{x}+{y}")

    def _on_close_request(self) -> None:
        self._write_scene_autosave_sync()
        self.destroy()

    def _scene_autosave_payload(self) -> dict[str, Any] | None:
        if not self.input_file:
            return None
        picks = [bool(r["pick_var"].get()) for r in self._scene_rows]
        return {
            "version": 1,
            "input_file": str(self.input_file.resolve()),
            "scene_pairs": [[r["start"].get(), r["end"].get()] for r in self._scene_rows],
            "active_scene_index": self._active_scene_index,
            "chrono_sort": bool(self._var_chrono_sort.get()),
            "scene_select_mode": self._scene_select_mode,
            "picks": picks,
        }

    def _clear_scene_autosave_file(self) -> None:
        """Delete scene autosave JSON if present."""
        try:
            if SCENE_AUTOSAVE_PATH.is_file():
                SCENE_AUTOSAVE_PATH.unlink()
        except OSError:
            pass

    def _write_scene_autosave_sync(self) -> None:
        if getattr(self, "_restoring_autosave", False):
            return
        payload = self._scene_autosave_payload()
        if payload is None:
            return
        try:
            SCENE_AUTOSAVE_PATH.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _write_scene_autosave(self) -> None:
        self._autosave_after_id = None
        self._write_scene_autosave_sync()

    def _schedule_autosave_scenes(self) -> None:
        if getattr(self, "_restoring_autosave", False):
            return
        if self._autosave_after_id is not None:
            try:
                self.after_cancel(self._autosave_after_id)
            except Exception:
                pass
        self._autosave_after_id = self.after(450, self._write_scene_autosave)

    def _try_restore_scene_autosave(self) -> None:
        if not SCENE_AUTOSAVE_PATH.is_file():
            return
        try:
            data = json.loads(SCENE_AUTOSAVE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        if not isinstance(data, dict) or data.get("version") != 1:
            return
        sp = (data.get("input_file") or "").strip()
        if not sp:
            return
        vid = Path(sp)
        if not vid.is_file():
            return
        raw_pairs = data.get("scene_pairs")
        if not isinstance(raw_pairs, list) or len(raw_pairs) == 0:
            return
        norm_pairs: list[tuple[str, str]] = []
        for pr in raw_pairs:
            if isinstance(pr, (list, tuple)) and len(pr) >= 2:
                norm_pairs.append((str(pr[0]), str(pr[1])))
            else:
                return
        picks_saved = data.get("picks")
        picks_list: list[bool] | None = None
        if isinstance(picks_saved, list) and len(picks_saved) == len(norm_pairs):
            picks_list = [bool(x) for x in picks_saved]
        sm = bool(data.get("scene_select_mode", False))
        self._restoring_autosave = True
        try:
            self._set_input_file(vid)
            self._var_chrono_sort.set(bool(data.get("chrono_sort", True)))
            rebuild_picks = None if sm else picks_list
            self._rebuild_scene_rows_from_pairs(norm_pairs, rebuild_picks)
            ac = int(data.get("active_scene_index", 0))
            self._set_active_scene(max(0, min(ac, len(self._scene_rows) - 1)))
            if sm:
                if not self._scene_select_mode:
                    self._toggle_scene_select_mode()
                if picks_list:
                    for i, row in enumerate(self._scene_rows):
                        if i < len(picks_list):
                            row["pick_var"].set(picks_list[i])
            else:
                if self._scene_select_mode:
                    self._toggle_scene_select_mode()
            self._update_scene_status_label()
            self._apply_palette()
        except Exception:
            pass
        finally:
            self._restoring_autosave = False
        self._write_scene_autosave_sync()

    def _button_kw(
        self,
        variant: str = "ghost",
        *,
        height: int = BTN_H,
        font: tuple | None = None,
        width: int | None = None,
    ) -> dict[str, Any]:
        p = self._pal
        kw: dict[str, Any] = dict(
            corner_radius=BTN_RADIUS,
            font=font or FONT_BTN,
            height=height,
            border_width=2,
            border_color=p["btn_rim"],
        )
        if width is not None:
            kw["width"] = width
        if variant == "ghost":
            kw.update(
                fg_color=p["panel_elev"],
                hover_color=p["border"],
                text_color=p["text"],
            )
        elif variant == "primary_emphasis":
            kw.update(
                fg_color=p["cyan_dim"],
                hover_color=p["cyan"],
                text_color=p["text"],
                border_color=p["primary_border"],
                font=FONT_BTN_PRIMARY,
            )
        elif variant == "stop_soft":
            kw.update(
                fg_color=p["panel_elev"],
                hover_color=p["border"],
                text_color=p["stop"],
            )
        elif variant == "accent_ghost":
            kw.update(
                fg_color=p["panel_elev"],
                hover_color=p["cyan_dim"],
                text_color=p["cyan"],
            )
        elif variant == "gold_soft":
            kw.update(
                fg_color=p["panel_elev"],
                hover_color=p["border"],
                text_color=p["gold"],
            )
        return kw

    def _build(self) -> None:
        p = self._pal

        self._frame_top = ctk.CTkFrame(self, corner_radius=0, height=56)
        self._frame_top.grid(row=0, column=0, sticky="ew")
        self._frame_top.grid_columnconfigure(1, weight=1)

        self._lbl_title = ctk.CTkLabel(
            self._frame_top,
            text=self._tr("app_title"),
            font=FONT_APP_TITLE,
            fg_color="transparent",
        )
        self._lbl_title.grid(row=0, column=0, padx=(18, 10), pady=12, sticky="w")

        self._lbl_status = ctk.CTkLabel(
            self._frame_top,
            text=self._tr("status_ready"),
            font=FONT_UI,
            fg_color="transparent",
        )
        self._lbl_status.grid(row=0, column=1, sticky="w", padx=6, pady=12)

        self._btn_settings = ctk.CTkButton(
            self._frame_top,
            text="⚙",
            width=44,
            command=self._open_settings,
            **self._button_kw("ghost"),
        )
        self._btn_settings.grid(row=0, column=2, padx=(4, 14), pady=8, sticky="e")

        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.grid(row=1, column=0, sticky="nsew", padx=12, pady=(8, 10))
        self._body.grid_columnconfigure(0, weight=1)
        self._body.grid_rowconfigure(0, weight=1)

        self._scroll = ctk.CTkScrollableFrame(
            self._body,
            fg_color=p["bg"],
            scrollbar_fg_color=p["panel"],
            scrollbar_button_color=p["border"],
            scrollbar_button_hover_color=p["cyan_dim"],
        )
        self._scroll.grid(row=0, column=0, sticky="nsew")
        self._scroll.grid_columnconfigure(0, weight=1)

        # Card: Quelle
        self._card_src = ctk.CTkFrame(self._scroll, corner_radius=10, border_width=1)
        self._card_src.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._card_src.grid_columnconfigure(0, weight=1)

        self._lbl_src_title = ctk.CTkLabel(
            self._card_src,
            text=self._tr("video_source"),
            font=FONT_SECTION,
            fg_color="transparent",
        )
        self._lbl_src_title.grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        self._drop_host = ctk.CTkFrame(self._card_src, corner_radius=8, border_width=2, height=120)
        self._drop_host.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        self._drop_host.grid_propagate(False)
        self._drop_host.grid_columnconfigure(0, weight=1)

        self._lbl_drop = ctk.CTkLabel(
            self._drop_host,
            text=(self._tr("drop_hint_no_dnd") if DND_FILES is None else self._tr("drop_hint_ok")),
            font=FONT_UI,
            fg_color="transparent",
            justify="center",
        )
        self._lbl_drop.grid(row=0, column=0, pady=28)

        self._lbl_file = ctk.CTkLabel(
            self._card_src,
            text=self._tr("no_file"),
            font=FONT_UI_SM,
            fg_color="transparent",
            anchor="w",
            wraplength=820,
        )
        self._lbl_file.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 4))

        row_btns = ctk.CTkFrame(self._card_src, fg_color="transparent")
        row_btns.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 10))
        row_btns.grid_columnconfigure(2, weight=1)

        self._btn_browse = ctk.CTkButton(
            row_btns,
            text=self._tr("browse"),
            width=130,
            command=self.select_file,
            **self._button_kw("ghost"),
        )
        self._btn_browse.grid(row=0, column=0, padx=4, pady=2, sticky="w")

        self._lbl_codec = ctk.CTkLabel(
            row_btns,
            text=self._tr("ffmpeg_codec"),
            font=FONT_UI,
            fg_color="transparent",
        )
        self._lbl_codec.grid(row=0, column=1, padx=(16, 6), pady=2, sticky="e")

        codec_keys = list(FFMPEG_CODECS.keys())
        self._codec_var = ctk.StringVar(value=codec_keys[0])
        self._codec_combo = ctk.CTkComboBox(
            row_btns,
            values=codec_keys,
            variable=self._codec_var,
            width=280,
            font=FONT_UI_SM,
            state="readonly",
        )
        self._codec_combo.grid(row=0, column=2, padx=4, pady=2, sticky="w")

        self._var_safe_output = ctk.BooleanVar(value=True)
        self._chk_safe_output = ctk.CTkCheckBox(
            self._card_src,
            text=self._tr("safe_out"),
            variable=self._var_safe_output,
            font=FONT_UI_SM,
            fg_color=p["panel"],
            border_color=p["border"],
            hover_color=p["border"],
            text_color=p["muted"],
            checkmark_color=p["cyan"],
        )
        self._chk_safe_output.grid(row=4, column=0, sticky="w", padx=10, pady=(0, 10))

        # Card: Zeiten
        self._card_time = ctk.CTkFrame(self._scroll, corner_radius=10, border_width=1)
        self._card_time.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        for col in (1, 2):
            self._card_time.grid_columnconfigure(col, weight=1)

        self._lbl_time_title = ctk.CTkLabel(
            self._card_time,
            text=self._tr("scenes_title"),
            font=FONT_SECTION,
            fg_color="transparent",
        )
        self._lbl_time_title.grid(row=0, column=0, columnspan=4, sticky="w", padx=10, pady=(8, 4))

        self._lbl_scene_status = ctk.CTkLabel(
            self._card_time,
            text="",
            font=FONT_UI_SM,
            fg_color="transparent",
            anchor="w",
            justify="left",
        )
        self._lbl_scene_status.grid(row=1, column=0, columnspan=4, sticky="ew", padx=10, pady=(0, 6))

        self._convert_shell = ctk.CTkFrame(self._card_time, fg_color="transparent")
        self._convert_shell.grid(row=2, column=0, columnspan=4, sticky="ew", padx=10, pady=(0, 4))
        self._convert_header = ctk.CTkFrame(self._convert_shell, fg_color="transparent")
        self._convert_header.pack(fill="x")
        self._btn_convert_toggle = ctk.CTkButton(
            self._convert_header,
            text=self._tr("timeline_converter_open"),
            command=self._toggle_convert_panel,
            **self._button_kw("ghost"),
        )
        self._btn_convert_toggle.pack(side="left", anchor="w")
        self._chk_scene_autoremove = ctk.CTkCheckBox(
            self._convert_header,
            text=self._tr("scene_autoremove"),
            variable=self._var_auto_remove_exported,
            width=520,
            font=FONT_UI_SM,
            fg_color=p["panel"],
            border_color=p["border"],
            hover_color=p["border"],
            text_color=p["muted"],
            checkmark_color=p["cyan"],
        )
        self._chk_scene_autoremove.pack(side="left", padx=(10, 0), anchor="w", fill="x", expand=True)
        self._convert_inner = ctk.CTkFrame(self._convert_shell, fg_color=p["panel"], corner_radius=8)
        cr = self._convert_inner
        _pi = self._pal
        self._scene_import_row = ctk.CTkFrame(cr, fg_color="transparent")
        self._scene_import_row.pack(fill="x", padx=8, pady=(8, 6))
        self._scene_import_row.grid_columnconfigure(3, weight=1)
        self._lbl_scene_import = ctk.CTkLabel(
            self._scene_import_row,
            text=self._tr("scene_import_label"),
            font=FONT_UI_SM,
            fg_color="transparent",
        )
        self._lbl_scene_import.grid(row=0, column=0, padx=(0, 6), sticky="w")
        self._opt_scene_import_fmt = ctk.CTkOptionMenu(
            self._scene_import_row,
            values=["EDL", "FCPXML"],
            variable=self._var_import_format,
            width=110,
            font=FONT_UI_SM,
        )
        self._opt_scene_import_fmt.grid(row=0, column=1, padx=4, sticky="w")
        self._btn_scene_import_browse = ctk.CTkButton(
            self._scene_import_row,
            text=self._tr("scene_import_browse"),
            width=120,
            command=self._browse_scene_import,
            **self._button_kw("ghost"),
        )
        self._btn_scene_import_browse.grid(row=0, column=2, padx=4, sticky="w")

        sep_cv = ctk.CTkFrame(cr, height=1, fg_color=_pi["border"])
        sep_cv.pack(fill="x", padx=12, pady=(0, 4))
        rfmt = ctk.CTkFrame(cr, fg_color="transparent")
        rfmt.pack(fill="x", padx=8, pady=(4, 4))
        self._lbl_conv_from = ctk.CTkLabel(rfmt, text=self._tr("convert_from"), font=FONT_UI_SM, fg_color="transparent")
        self._lbl_conv_from.pack(side="left")
        self._opt_convert_from = ctk.CTkOptionMenu(
            rfmt, values=["EDL", "FCPXML", "CSV"], variable=self._var_convert_from, width=100, font=FONT_UI_SM
        )
        self._opt_convert_from.pack(side="left", padx=8)
        self._lbl_conv_to = ctk.CTkLabel(rfmt, text=self._tr("convert_to"), font=FONT_UI_SM, fg_color="transparent")
        self._lbl_conv_to.pack(side="left", padx=(16, 0))
        self._opt_convert_to = ctk.CTkOptionMenu(
            rfmt, values=["EDL", "FCPXML", "CSV"], variable=self._var_convert_to, width=100, font=FONT_UI_SM
        )
        self._opt_convert_to.pack(side="left", padx=8)
        rsrc = ctk.CTkFrame(cr, fg_color="transparent")
        rsrc.pack(fill="x", padx=8, pady=2)
        self._lbl_conv_src = ctk.CTkLabel(rsrc, text=self._tr("convert_src"), font=FONT_UI_SM, fg_color="transparent")
        self._lbl_conv_src.pack(side="left", padx=(0, 6))
        self._ent_conv_src = ctk.CTkEntry(rsrc, textvariable=self._convert_src_var, font=FONT_UI_SM)
        self._ent_conv_src.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._btn_conv_browse_src = ctk.CTkButton(
            rsrc, text=self._tr("convert_browse_src"), width=130, command=self._browse_convert_src, **self._button_kw("ghost")
        )
        self._btn_conv_browse_src.pack(side="right")
        rdst = ctk.CTkFrame(cr, fg_color="transparent")
        rdst.pack(fill="x", padx=8, pady=2)
        self._lbl_conv_dst = ctk.CTkLabel(rdst, text=self._tr("convert_dst"), font=FONT_UI_SM, fg_color="transparent")
        self._lbl_conv_dst.pack(side="left", padx=(0, 6))
        self._ent_conv_dst = ctk.CTkEntry(rdst, textvariable=self._convert_dst_var, font=FONT_UI_SM)
        self._ent_conv_dst.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._btn_conv_browse_dst = ctk.CTkButton(
            rdst, text=self._tr("convert_browse_dst"), width=130, command=self._browse_convert_dst, **self._button_kw("ghost")
        )
        self._btn_conv_browse_dst.pack(side="right")
        self._btn_convert_run = ctk.CTkButton(
            cr, text=self._tr("convert_run"), width=140, command=self._run_format_convert, **self._button_kw("primary_emphasis")
        )
        self._btn_convert_run.pack(anchor="w", padx=8, pady=(4, 10))

        self._card_time_hdr = ctk.CTkFrame(self._card_time, fg_color=p["panel_elev"])
        self._card_time_hdr.grid(row=3, column=0, columnspan=4, sticky="ew", padx=10, pady=(2, 0))
        self._card_time_hdr.grid_columnconfigure(4, weight=1)
        self._card_time_hdr.grid_columnconfigure(5, weight=1)
        ctk.CTkLabel(self._card_time_hdr, text="", width=28, font=FONT_UI_SM, fg_color="transparent").grid(
            row=0, column=0
        )
        ctk.CTkLabel(self._card_time_hdr, text="", width=12, font=FONT_UI_SM, fg_color="transparent").grid(
            row=0, column=1
        )
        self._lbl_hdr_slot = ctk.CTkLabel(
            self._card_time_hdr, text=self._tr("hdr_slot"), width=52, font=FONT_UI_SM, fg_color="transparent"
        )
        self._lbl_hdr_slot.grid(row=0, column=2, sticky="w")
        self._lbl_hdr_num = ctk.CTkLabel(
            self._card_time_hdr, text=self._tr("hdr_num"), width=26, font=FONT_UI_SM, fg_color="transparent"
        )
        self._lbl_hdr_num.grid(row=0, column=3, padx=(2, 4))
        self._lbl_hdr_start = ctk.CTkLabel(
            self._card_time_hdr, text=self._tr("hdr_start"), font=FONT_UI_SM, fg_color="transparent"
        )
        self._lbl_hdr_start.grid(row=0, column=4, sticky="w")
        self._lbl_hdr_end = ctk.CTkLabel(
            self._card_time_hdr, text=self._tr("hdr_end"), font=FONT_UI_SM, fg_color="transparent"
        )
        self._lbl_hdr_end.grid(row=0, column=5, sticky="w")

        self._scenes_scroll = ctk.CTkScrollableFrame(
            self._card_time,
            height=168,
            fg_color=p["panel"],
            scrollbar_fg_color=p["panel_elev"],
            scrollbar_button_color=p["border"],
            scrollbar_button_hover_color=p["cyan_dim"],
        )
        self._scenes_scroll.grid(row=4, column=0, columnspan=4, sticky="ew", padx=8, pady=(2, 6))

        self._append_scene_row("", "")
        self._sync_scene_row_highlights()

        self._card_time_add_row = ctk.CTkFrame(self._card_time, fg_color=p["panel_elev"])
        self._card_time_add_row.grid(row=5, column=0, columnspan=4, sticky="ew", padx=8, pady=(0, 10))
        _p = self._pal
        self._chk_chrono = ctk.CTkCheckBox(
            self._card_time_add_row,
            text=self._tr("chrono_chk"),
            variable=self._var_chrono_sort,
            font=FONT_UI_SM,
            fg_color=_p["panel"],
            border_color=_p["border"],
            hover_color=_p["border"],
            text_color=_p["muted"],
            checkmark_color=_p["cyan"],
        )
        self._chk_chrono.pack(side="left", padx=(0, 12))

        def _chrono_trace(*_a: Any) -> None:
            self._update_scene_status_label()
            self._schedule_autosave_scenes()

        self._var_chrono_sort.trace_add("write", _chrono_trace)
        self._btn_add_scene = ctk.CTkButton(
            self._card_time_add_row,
            text=self._tr("add_scene"),
            width=88,
            command=self._add_scene_row_clicked,
            **self._button_kw("ghost"),
        )
        self._btn_add_scene.pack(side="left", padx=2)
        self._btn_scene_pick = ctk.CTkButton(
            self._card_time_add_row,
            text=self._tr("partial_cut"),
            width=100,
            command=self._toggle_scene_select_mode,
            **self._button_kw("ghost"),
        )
        self._btn_scene_pick.pack(side="left", padx=8)

        # Card: Player
        self._card_prev = ctk.CTkFrame(self._scroll, corner_radius=10, border_width=1)
        self._card_prev.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self._card_prev.grid_columnconfigure(0, weight=1)
        self._card_prev.bind("<Button-1>", lambda _e: self._card_prev.focus_set())

        self._lbl_prev_title = ctk.CTkLabel(
            self._card_prev,
            text=self._tr("preview_title"),
            font=FONT_SECTION,
            fg_color="transparent",
        )
        self._lbl_prev_title.grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        self._lbl_prev_hint = ctk.CTkLabel(
            self._card_prev,
            text=self._tr("preview_hint"),
            font=FONT_HINT,
            fg_color="transparent",
            justify="left",
            anchor="w",
            wraplength=820,
        )
        self._lbl_prev_hint.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))

        self._preview_label = ctk.CTkLabel(
            self._card_prev,
            text=self._tr("no_video"),
            fg_color=p["panel"],
            width=640,
            height=360,
        )
        self._preview_label.grid(row=2, column=0, padx=10, pady=(0, 6))
        self._preview_label.bind("<Button-1>", self._on_preview_click_focus)

        self._lbl_player_time = ctk.CTkLabel(
            self._card_prev,
            text="00:00:00.000 / 00:00:00.000",
            font=FONT_UI_SM,
            fg_color="transparent",
        )
        self._lbl_player_time.grid(row=3, column=0, padx=10, pady=(0, 4), sticky="w")

        self._time_slider = ctk.CTkSlider(
            self._card_prev,
            from_=0,
            to=1,
            number_of_steps=1000,
            command=self._on_timeline_slider,
        )
        self._time_slider.set(0)
        self._time_slider.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 8))

        ctrl = ctk.CTkFrame(self._card_prev, fg_color="transparent")
        ctrl.grid(row=5, column=0, sticky="w", padx=8, pady=(0, 10))

        self._btn_play = ctk.CTkButton(
            ctrl,
            text=self._tr("play"),
            width=72,
            command=self.player_play,
            **self._button_kw("ghost"),
        )
        self._btn_play.pack(side="left", padx=4)
        self._btn_pause = ctk.CTkButton(
            ctrl,
            text=self._tr("pause"),
            width=72,
            command=self.player_pause,
            **self._button_kw("ghost"),
        )
        self._btn_pause.pack(side="left", padx=4)
        self._btn_stop = ctk.CTkButton(
            ctrl,
            text=self._tr("stop"),
            width=72,
            command=self.player_stop,
            **self._button_kw("stop_soft"),
        )
        self._btn_stop.pack(side="left", padx=4)

        self._btn_mark_in = ctk.CTkButton(
            ctrl,
            text=self._tr("mark_in"),
            width=88,
            command=self._mark_in,
            **self._button_kw("accent_ghost"),
        )
        self._btn_mark_in.pack(side="left", padx=(18, 4))
        self._btn_mark_out = ctk.CTkButton(
            ctrl,
            text=self._tr("mark_out"),
            width=88,
            command=self._mark_out,
            **self._button_kw("accent_ghost"),
        )
        self._btn_mark_out.pack(side="left", padx=4)

        # Bottom bar
        self._bar = ctk.CTkFrame(self, corner_radius=0, height=44)
        self._bar.grid(row=2, column=0, sticky="ew")

        self._seg = ctk.CTkSegmentedButton(
            self._bar,
            values=["dark", "light"],
            variable=self._appearance,
            command=lambda _v: self._on_appearance(),
            font=FONT_UI_SM,
        )
        self._seg.pack(side="left", padx=12, pady=6)

        self._bar_actions = ctk.CTkFrame(self._bar, fg_color="transparent")
        self._bar_actions.pack(side="right", padx=8, pady=4)
        self._btn_reset = ctk.CTkButton(
            self._bar_actions,
            text=self._tr("btn_reset"),
            width=100,
            command=self._reset_project,
            **self._button_kw("ghost"),
        )
        self._btn_reset.pack(side="left", padx=4)
        self._btn_ffmpeg = ctk.CTkButton(
            self._bar_actions,
            text=self._tr("btn_ffmpeg"),
            width=120,
            command=self.start_cutting_thread,
            **self._button_kw("primary_emphasis"),
        )
        self._btn_ffmpeg.pack(side="left", padx=4)
        self._btn_davinci = ctk.CTkButton(
            self._bar_actions,
            text=self._tr("btn_davinci"),
            width=120,
            command=self.start_davinci_thread,
            **self._button_kw("gold_soft"),
        )
        self._btn_davinci.pack(side="left", padx=4)

        self._setup_dnd()
        self._install_io_shortcuts()

    def _on_return_submit(self, _event: Any = None) -> str:
        self.start_cutting_thread()
        return "break"

    def _on_preview_click_focus(self, _event: Any) -> None:
        self._card_prev.focus_set()

    def _widget_tree_contains(self, start: tk.Misc | None, target: tk.Misc | None) -> bool:
        if start is None or target is None:
            return False
        cur: tk.Misc | None = start
        while cur is not None:
            if cur == target:
                return True
            try:
                cur = cur.master  # type: ignore[assignment]
            except Exception:
                break
        return False

    def _io_shortcut_allowed(self) -> bool:
        w = self.focus_get()
        if w is None:
            return True
        for row in self._scene_rows:
            if self._widget_tree_contains(w, row["start"]) or self._widget_tree_contains(w, row["end"]):
                return False
            if self._widget_tree_contains(w, row["pos"]):
                return False
            if self._widget_tree_contains(w, row["pick_cb"]):
                return False
        if self._widget_tree_contains(w, self._codec_combo):
            return False
        if hasattr(self, "_chk_safe_output") and self._widget_tree_contains(w, self._chk_safe_output):
            return False
        if hasattr(self, "_chk_chrono") and self._widget_tree_contains(w, self._chk_chrono):
            return False
        if self._settings_win is not None:
            try:
                if self._settings_win.winfo_exists() and self._widget_tree_contains(w, self._settings_win):
                    return False
            except Exception:
                pass
        cur: tk.Misc | None = w
        while cur is not None:
            if isinstance(cur, (ctk.CTkEntry, ctk.CTkTextbox)):
                return False
            try:
                cur = cur.master  # type: ignore[assignment]
            except Exception:
                break
        return True

    def _install_io_shortcuts(self) -> None:
        for seq in ("<KeyPress-i>", "<KeyPress-I>", "<KeyPress-o>", "<KeyPress-O>", "<KeyPress-p>", "<KeyPress-P>"):
            self.bind_all(seq, self._on_global_io_key)

    def _on_global_io_key(self, event: Any) -> str | None:
        if not self._io_shortcut_allowed():
            return None
        sym = (getattr(event, "keysym", "") or "").lower()
        if sym == "i":
            self._mark_in()
            return "break"
        if sym == "o":
            self._mark_out()
            return "break"
        if sym == "p":
            self._add_scene_row_clicked()
            return "break"
        return None

    def _dnd_surfaces_for_register(self) -> list[Any]:
        """tkinterdnd2 muss auf dem Widget landen, das den Klick bekommt — bei CTk oft das interne Canvas."""
        names = ("_card_src", "_drop_host", "_lbl_drop", "_card_prev", "_preview_label")
        surfaces: list[Any] = []
        seen: set[int] = set()

        def add(w: Any) -> None:
            if w is None or not hasattr(w, "drop_target_register"):
                return
            for surf in (getattr(w, "_canvas", None) or w,):
                if surf is None or not hasattr(surf, "drop_target_register"):
                    continue
                sid = id(surf)
                if sid in seen:
                    continue
                seen.add(sid)
                surfaces.append(surf)

        add(self)
        for name in names:
            add(getattr(self, name, None))
        return surfaces

    def _setup_dnd(self) -> None:
        if DND_FILES is None or TkinterDnD is None:
            return
        ok = False
        for surf in self._dnd_surfaces_for_register():
            try:
                surf.drop_target_register(DND_FILES)
                surf.dnd_bind("<<Drop>>", self._on_file_drop)
                ok = True
            except Exception:
                continue
        if not ok:
            self._lbl_drop.configure(text=self._tr("drop_dnd_fail"))

    def _on_file_drop(self, event: Any) -> None:
        raw = getattr(event, "data", None)
        if raw is None:
            raw = getattr(event, "Data", "") or ""
        paths = parse_dropped_paths(raw or "")
        for path in paths:
            if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES:
                # Nicht im <<Drop>>-Callback direkt CTkImage/PhotoImage setzen — Tcl-Fehler „pyimage… doesn't exist“.
                resolved = path.resolve()
                self.after(1, lambda p=resolved: self._set_input_file(p))
                return
        if paths:
            messagebox.showinfo(self._tr("dlg_drag_drop"), self._tr("dnd_need_video"))
        self._set_status(self._tr("no_valid_drop"), self._pal["muted"])

    def _set_status(self, text: str, color: str | None = None) -> None:
        kw: dict[str, Any] = {"text": text}
        if color:
            kw["text_color"] = color
        self._lbl_status.configure(**kw)

    def _cancel_player_tick(self) -> None:
        if self._player_after_id is not None:
            try:
                self.after_cancel(self._player_after_id)
            except Exception:
                pass
            self._player_after_id = None

    def _release_cap(self) -> None:
        self._cancel_player_tick()
        self._player_playing = False
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self._cap_path = None

    def _ensure_preview_placeholder(self) -> ctk.CTkImage:
        """CTkLabel + image=None kann TclError (tote pyimage) auslösen — dauerhaftes Platzhalterbild."""
        if self._preview_placeholder is None:
            pix = Image.new("RGB", (64, 36), (30, 30, 40))
            self._preview_placeholder = ctk.CTkImage(light_image=pix, dark_image=pix, size=(64, 36))
        return self._preview_placeholder

    def _reset_preview_to_empty(self) -> None:
        ph = self._ensure_preview_placeholder()
        self._preview_ctk_image = ph
        try:
            self._preview_label.configure(image=ph, text=self._tr("no_video"))
            self.update_idletasks()
        except tk.TclError:
            self.after_idle(lambda: self._preview_label.configure(image=ph, text=self._tr("no_video")))

    def _unique_ffmpeg_output_path(self) -> Path:
        """Zielpfad für FFmpeg; bei aktivem Schutz freie Namen mit _2, _3, … vor dem Suffix."""
        assert self.input_file is not None
        base = self.output_file or self.input_file.with_name(self.input_file.stem + "_cut" + self.input_file.suffix)
        if not self._var_safe_output.get():
            return base
        if not base.exists():
            return base
        stem = base.stem
        ext = base.suffix
        parent = base.parent
        for n in range(2, 10000):
            cand = parent / f"{stem}_{n}{ext}"
            if not cand.exists():
                return cand
        return parent / f"{stem}_{int(time.time_ns())}{ext}"

    def _unique_davinci_output_basename(self, stem: str, out_dir: Path) -> str:
        """Resolve CustomName ohne Kollision (Datei im Zielordner mit üblicher Endung)."""
        base = f"{stem}_cut"
        if not self._var_safe_output.get():
            return base
        exts = (".mp4", ".mov", ".mxf", ".avi", ".mkv", ".m4v", ".mpg", ".mpeg", ".webm", ".wmv")

        def taken(name: str) -> bool:
            for e in exts:
                try:
                    if (out_dir / f"{name}{e}").is_file():
                        return True
                except OSError:
                    continue
            try:
                for p in out_dir.glob(f"{name}.*"):
                    if p.is_file() and p.suffix.lower() in exts:
                        return True
            except OSError:
                pass
            return False

        if not taken(base):
            return base
        for n in range(2, 10000):
            bn = f"{base}_{n}"
            if not taken(bn):
                return bn
        return f"{base}_{int(time.time_ns())}"

    def _set_input_file(self, path: Path) -> None:
        self.input_file = path.resolve()
        self.output_file = self.input_file.with_name(self.input_file.stem + "_cut.mp4")
        self._lbl_file.configure(text=str(self.input_file))
        self._set_status(self._tr("loaded", name=self.input_file.name), self._pal["muted"])
        self._reload_media()
        self._schedule_autosave_scenes()

    def _reload_media(self) -> None:
        self._release_cap()
        self._reset_preview_to_empty()
        self._lbl_player_time.configure(text="00:00:00.000 / 00:00:00.000")
        self._slider_suppress = True
        self._time_slider.configure(from_=0, to=1, number_of_steps=100)
        self._time_slider.set(0)
        self._slider_suppress = False
        self._player_pos_sec = 0.0
        self._player_duration_sec = 1.0

        if cv2 is None or not self.input_file or not self.input_file.is_file():
            return

        cap = cv2.VideoCapture(str(self.input_file))
        if not cap.isOpened():
            self._set_status(
                self._tr("preview_open_fail", name=self.input_file.name),
                self._pal.get("stop", "#e53935"),
            )
            return

        self._cap = cap
        self._cap_path = self.input_file
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if fps <= 1e-3:
            fps = 25.0
        self._player_fps = fps
        nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = nframes / fps if nframes > 0 else 0.0
        if duration <= 0:
            duration = max(float(cap.get(cv2.CAP_PROP_DURATION) or 0.0) / 1000.0, 0.1)
        if duration <= 0:
            duration = 1.0
        self._player_duration_sec = duration

        self._slider_suppress = True
        steps = max(400, min(8000, int(duration * 60)))
        self._time_slider.configure(from_=0, to=duration, number_of_steps=steps)
        self._time_slider.set(0)
        self._slider_suppress = False
        self._player_pos_sec = 0.0
        self._seek_show_frame(0.0)
        self._update_time_label()

    def _read_frame_at_sec(self, cap: Any, sec: float) -> Any | None:
        """Nach Seek liefert OpenCV oft erst beim 2.–3. read() ein Bild; POS_FRAMES ist manchmal zuverlässiger."""
        if cap is None or cv2 is None:
            return None
        sec = max(0.0, float(sec))
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000.0)
        for _ in range(6):
            ok, frame = cap.read()
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                return frame
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if fps <= 1e-3:
            fps = float(getattr(self, "_player_fps", 25.0) or 25.0)
        fi = int(sec * fps)
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, fi))
        for _ in range(6):
            ok, frame = cap.read()
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                return frame
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        for _ in range(4):
            ok, frame = cap.read()
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                return frame
        return None

    def _seek_show_frame(self, sec: float) -> None:
        if self._cap is None or cv2 is None:
            return
        sec = max(0.0, min(sec, self._player_duration_sec))
        self._player_pos_sec = sec
        frame = self._read_frame_at_sec(self._cap, sec)
        if frame is None:
            if sec <= 1e-3:
                self._set_status(
                    self._tr("preview_frame_hint"),
                    self._pal["muted"],
                )
            return
        self._display_frame(frame)
        self._slider_suppress = True
        self._time_slider.set(sec)
        self._slider_suppress = False
        self._update_time_label()

    def _apply_preview_image_deferred(self, img: ctk.CTkImage) -> None:
        """Ein zweiter Versuch nach idle, falls configure während eines fremden Tcl-Events fehlschlägt."""
        self._preview_ctk_image = img
        try:
            self._preview_label.configure(image=img, text="")
            self.update_idletasks()
        except tk.TclError:
            pass

    def _display_frame(self, frame: Any) -> None:
        if frame is None or not hasattr(frame, "shape") or frame.size == 0:
            return
        h, w = frame.shape[:2]
        max_w, max_h = 640, 360
        scale = min(max_w / w, max_h / h, 1.0)
        nw, nh = int(w * scale), int(h * scale)
        if nw > 0 and nh > 0:
            frame = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        shp = frame.shape
        if len(shp) == 2:
            rgb = cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)
        elif shp[2] == 4:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGRA2RGB)
        else:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        im = Image.fromarray(rgb.copy())
        if im.mode != "RGB":
            im = im.convert("RGB")
        w_px, h_px = max(im.width, 1), max(im.height, 1)
        new_img = ctk.CTkImage(light_image=im, dark_image=im, size=(w_px, h_px))
        try:
            self._preview_ctk_image = new_img
            self._preview_label.configure(image=new_img, text="")
            self.update_idletasks()
        except tk.TclError:
            self.after_idle(lambda i=new_img: self._apply_preview_image_deferred(i))

    def _update_time_label(self) -> None:
        cur = seconds_to_timecode(self._player_pos_sec)
        tot = seconds_to_timecode(self._player_duration_sec)
        self._lbl_player_time.configure(text=f"{cur} / {tot}")

    def _on_timeline_slider(self, value: float) -> None:
        if self._slider_suppress:
            return
        self.player_pause()
        self._seek_show_frame(float(value))

    def player_play(self) -> None:
        if cv2 is None:
            messagebox.showerror(self._tr("dlg_opencv"), self._tr("opencv_missing"))
            return
        if self._cap is None and self.input_file:
            self._reload_media()
        if self._cap is None:
            messagebox.showinfo(self._tr("dlg_player"), self._tr("player_need_video"))
            return
        self._cancel_player_tick()
        self._player_playing = True
        self._player_tick()

    def player_pause(self) -> None:
        self._player_playing = False
        self._cancel_player_tick()

    def player_stop(self) -> None:
        self.player_pause()
        self._seek_show_frame(0.0)

    def _player_tick(self) -> None:
        if not self._player_playing or self._cap is None:
            return
        ok, frame = self._cap.read()
        if not ok or frame is None:
            self._player_playing = False
            self._cancel_player_tick()
            return
        self._player_pos_sec = float(self._cap.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
        frame_dur = 1.0 / max(self._player_fps, 1.0)
        if self._player_pos_sec >= self._player_duration_sec - frame_dur * 0.5:
            self._player_playing = False
            self._cancel_player_tick()
            self._seek_show_frame(min(self._player_pos_sec, self._player_duration_sec))
            return
        self._display_frame(frame)
        self._slider_suppress = True
        self._time_slider.set(self._player_pos_sec)
        self._slider_suppress = False
        self._update_time_label()
        delay_ms = max(1, int(1000.0 / max(self._player_fps, 1.0)))
        self._player_after_id = self.after(delay_ms, self._player_tick)

    def _mark_in(self) -> None:
        if not self._scene_rows:
            return
        idx = max(0, min(self._active_scene_index, len(self._scene_rows) - 1))
        tc = seconds_to_timecode(self._player_pos_sec)
        es = self._scene_rows[idx]["start"]
        es.delete(0, "end")
        es.insert(0, tc)
        self._schedule_autosave_scenes()

    def _mark_out(self) -> None:
        if not self._scene_rows:
            return
        idx = max(0, min(self._active_scene_index, len(self._scene_rows) - 1))
        tc = seconds_to_timecode(self._player_pos_sec)
        ee = self._scene_rows[idx]["end"]
        ee.delete(0, "end")
        ee.insert(0, tc)
        self._schedule_autosave_scenes()

    def _set_active_scene(self, index: int) -> None:
        if not self._scene_rows:
            return
        self._active_scene_index = max(0, min(index, len(self._scene_rows) - 1))
        self._sync_scene_row_highlights()

    def _sync_scene_row_highlights(self) -> None:
        p = self._pal
        for i, row in enumerate(self._scene_rows):
            active = i == self._active_scene_index
            row["frame"].configure(
                fg_color=p["cyan_dim"] if active else p["panel"],
                corner_radius=6,
                border_width=1,
                border_color=p["cyan"] if active else p["border"],
            )
            row["strip"].configure(fg_color=p["cyan"] if active else p["muted"])
            row["lbl"].configure(
                text_color=p["cyan"] if active else p["text"],
                font=FONT_UI if active else FONT_UI_SM,
            )
        self._update_scene_status_label()

    def _update_scene_status_label(self) -> None:
        n = len(self._scene_rows)
        if n == 0:
            self._lbl_scene_status.configure(text="")
            return
        cur = self._active_scene_index + 1
        sort_txt = self._tr("sort_chrono") if self._var_chrono_sort.get() else self._tr("sort_list")
        mode_txt = self._tr("mode_partial") if self._scene_select_mode else self._tr("mode_all")
        self._lbl_scene_status.configure(text=self._tr("scene_status", cur=cur, n=n, sort=sort_txt, mode=mode_txt))

    def _move_scene_to_display_position(self, from_idx: int, target_1based: int) -> None:
        n = len(self._scene_rows)
        if n <= 1 or from_idx < 0 or from_idx >= n:
            return
        t = max(1, min(n, int(target_1based))) - 1
        if t == from_idx:
            return
        prev_active = self._active_scene_index
        pairs = [(r["start"].get(), r["end"].get()) for r in self._scene_rows]
        picks = [bool(r["pick_var"].get()) for r in self._scene_rows] if self._scene_select_mode else None
        order = list(range(n))
        val = order.pop(from_idx)
        order.insert(t, val)
        new_active = order.index(prev_active)
        new_pairs = [pairs[i] for i in order]
        new_picks = [picks[i] for i in order] if picks is not None else None
        self._rebuild_scene_rows_from_pairs(new_pairs, new_picks)
        self._set_active_scene(new_active)

    def _apply_scene_platz_entry(self, from_idx: int, entry: ctk.CTkEntry) -> None:
        raw = entry.get().strip()
        entry.delete(0, "end")
        if not raw:
            return
        try:
            pos = int(raw)
        except ValueError:
            messagebox.showinfo(self._tr("dlg_reorder"), self._tr("reorder_need_int"))
            return
        self._move_scene_to_display_position(from_idx, pos)

    def _toggle_scene_select_mode(self) -> None:
        self._scene_select_mode = not self._scene_select_mode
        if self._scene_select_mode:
            for row in self._scene_rows:
                row["pick_var"].set(False)
                row["pick_cb"].grid(row=0, column=0, padx=(2, 4), pady=2)
            self._btn_scene_pick.configure(text=self._tr("all_scenes"))
        else:
            for row in self._scene_rows:
                row["pick_cb"].grid_remove()
            self._btn_scene_pick.configure(text=self._tr("partial_cut"))
        self._update_scene_status_label()
        self._apply_palette()
        self._schedule_autosave_scenes()

    def _append_scene_row(self, start: str, end: str, *, pick: bool = False) -> None:
        assert self._scenes_scroll is not None
        idx = len(self._scene_rows)
        p = self._pal
        rf = ctk.CTkFrame(self._scenes_scroll, fg_color=p["panel"])
        rf.pack(fill="x", pady=2)
        rf.grid_columnconfigure(4, weight=1)
        rf.grid_columnconfigure(5, weight=1)

        pick_var = ctk.BooleanVar(value=pick)
        pick_cb = ctk.CTkCheckBox(
            rf,
            text="",
            variable=pick_var,
            width=26,
            height=26,
            checkbox_width=18,
            checkbox_height=18,
            command=self._schedule_autosave_scenes,
        )
        pick_cb.grid(row=0, column=0, padx=(2, 4), pady=2)
        if not self._scene_select_mode:
            pick_cb.grid_remove()

        strip = ctk.CTkFrame(rf, width=10, height=32, corner_radius=3, fg_color=p["muted"])
        strip.grid(row=0, column=1, sticky="ns", padx=(2, 2), pady=6)
        _sc = getattr(strip, "_canvas", None)
        if _sc is not None:
            _sc.bind("<Button-1>", lambda _e, j=idx: self._set_active_scene(j))
        else:
            strip.bind("<Button-1>", lambda _e, j=idx: self._set_active_scene(j))

        pos_e = ctk.CTkEntry(rf, placeholder_text=self._tr("ph_pos"), width=52, font=FONT_UI_SM, height=30)
        pos_e.grid(row=0, column=2, padx=(0, 4), pady=2)

        lbl = ctk.CTkLabel(rf, text=str(idx + 1), width=26, font=FONT_UI_SM, fg_color="transparent")
        lbl.grid(row=0, column=3, padx=(2, 4), pady=4)

        es = ctk.CTkEntry(rf, placeholder_text="00:00:00", font=FONT_UI_SM, height=30)
        es.grid(row=0, column=4, sticky="ew", padx=4, pady=2)
        if start:
            es.insert(0, start)

        ee = ctk.CTkEntry(rf, placeholder_text=self._tr("ph_end"), font=FONT_UI_SM, height=30)
        ee.grid(row=0, column=5, sticky="ew", padx=4, pady=2)
        if end:
            ee.insert(0, end)

        def focus_in(_e: Any = None, j: int = idx) -> None:
            self._set_active_scene(j)

        es.bind("<FocusIn>", focus_in)
        ee.bind("<FocusIn>", focus_in)
        pos_e.bind("<FocusIn>", focus_in)
        es.bind("<Return>", self._on_return_submit)
        ee.bind("<Return>", self._on_return_submit)

        def _scene_field_changed(_e: Any = None) -> None:
            self._schedule_autosave_scenes()

        es.bind("<KeyRelease>", _scene_field_changed)
        es.bind("<FocusOut>", _scene_field_changed)
        ee.bind("<KeyRelease>", _scene_field_changed)
        ee.bind("<FocusOut>", _scene_field_changed)

        def on_pos_return(_e: Any, j: int = idx, pe: ctk.CTkEntry = pos_e) -> str:
            self._apply_scene_platz_entry(j, pe)
            return "break"

        pos_e.bind("<Return>", on_pos_return)

        def row_click(_e: Any, j: int = idx) -> None:
            self._set_active_scene(j)

        rf.bind("<Button-1>", row_click)
        lbl.bind("<Button-1>", row_click)

        def do_remove(j: int = idx) -> None:
            self._set_active_scene(j)
            self._remove_scene_at(j)

        rm = ctk.CTkButton(rf, text="×", width=32, command=do_remove, **self._button_kw("stop_soft"))
        rm.grid(row=0, column=6, padx=4, pady=2)

        self._scene_rows.append(
            {
                "frame": rf,
                "pick_cb": pick_cb,
                "pick_var": pick_var,
                "strip": strip,
                "pos": pos_e,
                "lbl": lbl,
                "start": es,
                "end": ee,
                "rm": rm,
            }
        )

    def _renumber_scene_labels(self) -> None:
        for i, row in enumerate(self._scene_rows):
            row["lbl"].configure(text=str(i + 1))

    def _remove_scene_at(self, index: int) -> None:
        if len(self._scene_rows) <= 1:
            messagebox.showinfo(self._tr("dlg_scenes"), self._tr("scene_keep_one"))
            return
        pairs: list[tuple[str, str]] = []
        picks: list[bool] | None = (
            [bool(r["pick_var"].get()) for r in self._scene_rows] if self._scene_select_mode else None
        )
        for row in self._scene_rows:
            pairs.append((row["start"].get(), row["end"].get()))
        pairs.pop(index)
        if picks is not None:
            picks.pop(index)
        self._rebuild_scene_rows_from_pairs(pairs, picks)
        self._set_active_scene(min(index, len(self._scene_rows) - 1))

    def _rebuild_scene_rows_from_pairs(self, pairs: list[tuple[str, str]], picks: list[bool] | None = None) -> None:
        assert self._scenes_scroll is not None
        for w in self._scenes_scroll.winfo_children():
            w.destroy()
        self._scene_rows.clear()
        for j, (s, e) in enumerate(pairs):
            pk = bool(picks[j]) if picks is not None and j < len(picks) else False
            self._append_scene_row(s.strip(), e.strip(), pick=pk)
        self._renumber_scene_labels()
        self._sync_scene_row_highlights()
        self._apply_palette()
        self._schedule_autosave_scenes()

    def _reset_project(self) -> None:
        """Video entfernen, alle Szenen löschen, eine leere Standardzeile, UI wie frischer Start."""
        self.player_pause()
        had_saveable_state = self.input_file is not None
        if self._autosave_after_id is not None:
            try:
                self.after_cancel(self._autosave_after_id)
            except Exception:
                pass
            self._autosave_after_id = None
        self.input_file = None
        self.output_file = None
        self._lbl_file.configure(text=self._tr("no_file"))
        self._release_cap()
        self._reset_preview_to_empty()
        self._lbl_player_time.configure(text="00:00:00.000 / 00:00:00.000")
        self._slider_suppress = True
        self._time_slider.configure(from_=0, to=1, number_of_steps=1000)
        self._time_slider.set(0)
        self._slider_suppress = False
        self._player_duration_sec = 1.0
        self._player_pos_sec = 0.0
        if self._scene_select_mode:
            self._toggle_scene_select_mode()
        self._var_chrono_sort.set(True)
        self._rebuild_scene_rows_from_pairs([("", "")], None)
        self._set_active_scene(0)
        self._set_status(self._tr("status_ready"), self._pal["muted"])
        if had_saveable_state:
            self._clear_scene_autosave_file()
        self._schedule_autosave_scenes()

    def _add_scene_row_clicked(self) -> None:
        self._append_scene_row("", "")
        self._renumber_scene_labels()
        self._set_active_scene(len(self._scene_rows) - 1)
        self._apply_palette()
        self._schedule_autosave_scenes()

    def _parse_scenes_indices(self, indices: list[int]) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for i in indices:
            row = self._scene_rows[i]
            sr = row["start"].get().strip()
            er = row["end"].get().strip()
            if not sr or not er:
                raise ValueError(self._tr("scene_row_fill", row=i + 1))
            try:
                t0 = parse_time_to_seconds(sr, lang=self._lang)
                t1 = parse_time_to_seconds(er, lang=self._lang)
            except ValueError as e:
                raise ValueError(self._tr("scene_row_bad_time", row=i + 1, detail=str(e))) from e
            if t1 <= t0:
                raise ValueError(self._tr("scene_row_order", row=i + 1))
            out.append((t0, t1))
        if not out:
            raise ValueError(self._tr("no_valid_scenes"))
        return out

    def _scenes_for_export(self) -> list[tuple[float, float]]:
        if self._scene_select_mode:
            picked = [i for i, r in enumerate(self._scene_rows) if r["pick_var"].get()]
            if not picked:
                raise ValueError(self._tr("partial_none"))
            raw = self._parse_scenes_indices(picked)
        else:
            raw = self._parse_scenes_indices(list(range(len(self._scene_rows))))
        if self._var_chrono_sort.get():
            raw = sorted(raw, key=lambda t: (t[0], t[1]))
        return raw

    def select_file(self) -> None:
        fp = filedialog.askopenfilename(
            filetypes=[
                (self._tr("fd_video"), "*.mp4 *.mkv *.avi *.mov *.webm *.m4v"),
                (self._tr("fd_all"), "*.*"),
            ]
        )
        if fp:
            self._set_input_file(Path(fp))

    def _on_appearance(self) -> None:
        mode = (self._appearance.get() or "dark").strip().lower()
        if mode == "light":
            self._pal = dict(PALETTE_LIGHT)
            ctk.set_appearance_mode("light")
        else:
            self._pal = dict(PALETTE_DARK)
            ctk.set_appearance_mode("dark")
        self._apply_palette()

    def _apply_ui_language(self) -> None:
        self._lang = self._normalize_lang(self._app_config.get("ui_language", "en"))
        self.title(self._tr("app_title"))
        self._lbl_title.configure(text=self._tr("app_title"))
        if self.input_file:
            self._set_status(self._tr("loaded", name=self.input_file.name), self._pal["muted"])
        else:
            self._set_status(self._tr("status_ready"), self._pal["muted"])
        self._lbl_src_title.configure(text=self._tr("video_source"))
        self._lbl_drop.configure(
            text=(self._tr("drop_hint_no_dnd") if DND_FILES is None else self._tr("drop_hint_ok"))
        )
        self._lbl_file.configure(text=self._tr("no_file") if not self.input_file else str(self.input_file))
        self._btn_browse.configure(text=self._tr("browse"))
        self._lbl_codec.configure(text=self._tr("ffmpeg_codec"))
        self._chk_safe_output.configure(text=self._tr("safe_out"))
        self._lbl_time_title.configure(text=self._tr("scenes_title"))
        self._lbl_hdr_slot.configure(text=self._tr("hdr_slot"))
        self._lbl_hdr_num.configure(text=self._tr("hdr_num"))
        self._lbl_hdr_start.configure(text=self._tr("hdr_start"))
        self._lbl_hdr_end.configure(text=self._tr("hdr_end"))
        self._chk_chrono.configure(text=self._tr("chrono_chk"))
        self._btn_add_scene.configure(text=self._tr("add_scene"))
        self._btn_scene_pick.configure(
            text=self._tr("all_scenes") if self._scene_select_mode else self._tr("partial_cut")
        )
        self._lbl_prev_title.configure(text=self._tr("preview_title"))
        self._lbl_prev_hint.configure(text=self._tr("preview_hint"))
        if self._cap is None:
            self._preview_label.configure(text=self._tr("no_video"))
        self._btn_play.configure(text=self._tr("play"))
        self._btn_pause.configure(text=self._tr("pause"))
        self._btn_stop.configure(text=self._tr("stop"))
        self._btn_mark_in.configure(text=self._tr("mark_in"))
        self._btn_mark_out.configure(text=self._tr("mark_out"))
        self._btn_reset.configure(text=self._tr("btn_reset"))
        self._btn_ffmpeg.configure(text=self._tr("btn_ffmpeg"))
        self._btn_davinci.configure(text=self._tr("btn_davinci"))
        self._lbl_scene_import.configure(text=self._tr("scene_import_label"))
        self._btn_scene_import_browse.configure(text=self._tr("scene_import_browse"))
        self._chk_scene_autoremove.configure(text=self._tr("scene_autoremove"))
        self._lbl_conv_from.configure(text=self._tr("convert_from"))
        self._lbl_conv_to.configure(text=self._tr("convert_to"))
        self._lbl_conv_src.configure(text=self._tr("convert_src"))
        self._lbl_conv_dst.configure(text=self._tr("convert_dst"))
        self._btn_conv_browse_src.configure(text=self._tr("convert_browse_src"))
        self._btn_conv_browse_dst.configure(text=self._tr("convert_browse_dst"))
        self._btn_convert_run.configure(text=self._tr("convert_run"))
        self._btn_convert_toggle.configure(
            text=self._tr("timeline_converter_close")
            if self._convert_expanded
            else self._tr("timeline_converter_open")
        )
        for row in self._scene_rows:
            row["pos"].configure(placeholder_text=self._tr("ph_pos"))
            row["start"].configure(placeholder_text=self._tr("ph_start"))
            row["end"].configure(placeholder_text=self._tr("ph_end"))
        self._update_scene_status_label()

    def _apply_palette(self) -> None:
        p = self._pal
        self.configure(fg_color=p["bg"])
        self._frame_top.configure(fg_color=p["panel"])
        self._body.configure(fg_color="transparent")
        self._scroll.configure(
            fg_color=p["bg"],
            scrollbar_fg_color=p["panel"],
            scrollbar_button_color=p["border"],
            scrollbar_button_hover_color=p["cyan_dim"],
        )
        self._scenes_scroll.configure(
            fg_color=p["panel"],
            scrollbar_fg_color=p["panel_elev"],
            scrollbar_button_color=p["border"],
            scrollbar_button_hover_color=p["cyan_dim"],
        )
        self._card_time_hdr.configure(fg_color=p["panel_elev"])
        self._card_time_add_row.configure(fg_color=p["panel_elev"])

        for card in (self._card_src, self._card_time, self._card_prev):
            card.configure(fg_color=p["panel_elev"], border_color=p["border"])

        self._lbl_title.configure(text_color=p["text"])
        self._lbl_status.configure(text_color=p["muted"])
        self._lbl_src_title.configure(text_color=p["text"])
        self._drop_host.configure(fg_color=p["panel"], border_color=p["cyan_dim"])
        self._lbl_drop.configure(text_color=p["muted"])
        self._lbl_file.configure(text_color=p["text"])
        self._btn_browse.configure(**self._button_kw("ghost"))
        self._lbl_codec.configure(text_color=p["text"])
        self._codec_combo.configure(
            fg_color=p["panel"],
            border_color=p["border"],
            button_color=p["panel_elev"],
            button_hover_color=p["border"],
            dropdown_fg_color=p["panel_elev"],
            dropdown_hover_color=p["border"],
            text_color=p["text"],
            dropdown_text_color=p["text"],
        )

        self._lbl_time_title.configure(text_color=p["text"])
        for lbl in (self._lbl_hdr_slot, self._lbl_hdr_num, self._lbl_hdr_start, self._lbl_hdr_end):
            lbl.configure(text_color=p["text"])
        for w in self._card_time.winfo_children():
            if isinstance(w, ctk.CTkLabel) and w not in (
                self._lbl_time_title,
                self._lbl_scene_status,
            ):
                w.configure(text_color=p["text"])
        self._lbl_scene_status.configure(text_color=p["cyan"])
        for row in self._scene_rows:
            for key in ("start", "end", "pos"):
                row[key].configure(
                    fg_color=p["panel"],
                    border_color=p["border"],
                    text_color=p["text"],
                )
            row["rm"].configure(**self._button_kw("stop_soft"))
            row["pick_cb"].configure(
                fg_color=p["panel"],
                border_color=p["border"],
                hover_color=p["border"],
                checkmark_color=p["cyan"],
            )
        self._sync_scene_row_highlights()

        if hasattr(self, "_chk_chrono"):
            self._chk_chrono.configure(
                fg_color=p["panel"],
                border_color=p["border"],
                hover_color=p["border"],
                text_color=p["muted"],
                checkmark_color=p["cyan"],
            )
        if hasattr(self, "_chk_safe_output"):
            self._chk_safe_output.configure(
                fg_color=p["panel"],
                border_color=p["border"],
                hover_color=p["border"],
                text_color=p["muted"],
                checkmark_color=p["cyan"],
            )
        if hasattr(self, "_chk_scene_autoremove"):
            self._chk_scene_autoremove.configure(
                fg_color=p["panel"],
                border_color=p["border"],
                hover_color=p["border"],
                text_color=p["muted"],
                checkmark_color=p["cyan"],
            )
        if hasattr(self, "_btn_scene_import_browse"):
            self._btn_scene_import_browse.configure(**self._button_kw("ghost"))
        if hasattr(self, "_opt_scene_import_fmt"):
            self._opt_scene_import_fmt.configure(
                fg_color=p["panel"],
                button_color=p["panel_elev"],
                button_hover_color=p["border"],
                dropdown_fg_color=p["panel_elev"],
                dropdown_hover_color=p["border"],
                text_color=p["text"],
                dropdown_text_color=p["text"],
            )
        if hasattr(self, "_lbl_scene_import"):
            self._lbl_scene_import.configure(text_color=p["text"])
        if hasattr(self, "_btn_convert_toggle"):
            self._btn_convert_toggle.configure(**self._button_kw("ghost"))
        if hasattr(self, "_convert_inner"):
            self._convert_inner.configure(fg_color=p["panel"])
        if hasattr(self, "_opt_convert_from"):
            self._opt_convert_from.configure(
                fg_color=p["panel"],
                button_color=p["panel_elev"],
                button_hover_color=p["border"],
                dropdown_fg_color=p["panel_elev"],
                dropdown_hover_color=p["border"],
                text_color=p["text"],
                dropdown_text_color=p["text"],
            )
        if hasattr(self, "_opt_convert_to"):
            self._opt_convert_to.configure(
                fg_color=p["panel"],
                button_color=p["panel_elev"],
                button_hover_color=p["border"],
                dropdown_fg_color=p["panel_elev"],
                dropdown_hover_color=p["border"],
                text_color=p["text"],
                dropdown_text_color=p["text"],
            )
        if hasattr(self, "_lbl_conv_from"):
            self._lbl_conv_from.configure(text_color=p["text"])
        if hasattr(self, "_lbl_conv_to"):
            self._lbl_conv_to.configure(text_color=p["text"])
        if hasattr(self, "_lbl_conv_src"):
            self._lbl_conv_src.configure(text_color=p["text"])
        if hasattr(self, "_lbl_conv_dst"):
            self._lbl_conv_dst.configure(text_color=p["text"])
        if hasattr(self, "_ent_conv_src"):
            self._ent_conv_src.configure(
                fg_color=p["panel"],
                border_color=p["border"],
                text_color=p["text"],
            )
        if hasattr(self, "_ent_conv_dst"):
            self._ent_conv_dst.configure(
                fg_color=p["panel"],
                border_color=p["border"],
                text_color=p["text"],
            )
        if hasattr(self, "_btn_conv_browse_src"):
            self._btn_conv_browse_src.configure(**self._button_kw("ghost"))
        if hasattr(self, "_btn_conv_browse_dst"):
            self._btn_conv_browse_dst.configure(**self._button_kw("ghost"))
        if hasattr(self, "_btn_convert_run"):
            self._btn_convert_run.configure(**self._button_kw("primary_emphasis"))
        if hasattr(self, "_btn_scene_pick"):
            self._btn_scene_pick.configure(**self._button_kw("ghost"))
        if hasattr(self, "_btn_add_scene"):
            self._btn_add_scene.configure(**self._button_kw("ghost"))

        self._lbl_prev_title.configure(text_color=p["text"])
        self._lbl_prev_hint.configure(text_color=p["muted"])
        self._preview_label.configure(fg_color=p["panel"])
        self._lbl_player_time.configure(text_color=p["muted"])
        self._time_slider.configure(
            fg_color=p["panel"],
            progress_color=p["cyan_dim"],
            button_color=p["cyan"],
            button_hover_color=p["cyan_hover"],
        )
        self._btn_play.configure(**self._button_kw("ghost"))
        self._btn_pause.configure(**self._button_kw("ghost"))
        self._btn_stop.configure(**self._button_kw("stop_soft"))
        self._btn_mark_in.configure(**self._button_kw("accent_ghost"))
        self._btn_mark_out.configure(**self._button_kw("accent_ghost"))

        self._bar.configure(fg_color=p["panel_elev"])
        self._seg.configure(
            fg_color=p["panel"],
            selected_color=p["cyan_dim"],
            selected_hover_color=p["cyan"],
            unselected_color=p["panel_elev"],
            unselected_hover_color=p["border"],
            text_color=p["text"],
        )
        self._btn_settings.configure(**self._button_kw("ghost"))
        self._btn_reset.configure(**self._button_kw("ghost"))
        self._btn_ffmpeg.configure(**self._button_kw("primary_emphasis"))
        self._btn_davinci.configure(**self._button_kw("gold_soft"))

    # -------------------------------------------------------------- Schnitt
    def _default_app_config(self) -> dict[str, str]:
        return {
            "ui_language": "en",
            "davinci_preset": "YouTube - 1080p",
            "davinci_output_dir": str(Path.home() / "Videos"),
            "resolve_exe": "",
            "resolve_modules": "",
            "resolve_dll": "",
        }

    def _load_app_config(self) -> None:
        base = self._default_app_config()
        if CONFIG_PATH.is_file():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for k in base:
                        if k in data and data[k] is not None:
                            base[k] = str(data[k])
            except Exception:
                pass
        self._app_config = base

    def _save_app_config(self) -> None:
        try:
            CONFIG_PATH.write_text(
                json.dumps(self._app_config, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as e:
            messagebox.showerror(self._tr("dlg_settings"), self._tr("err_save_settings", e=e))

    def _open_settings(self) -> None:
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.focus_force()
            return
        win = ctk.CTkToplevel(self)
        self._settings_win = win
        win.title(self._tr("settings_title"))
        win.transient(self)
        win.grab_set()
        self._place_toplevel_near_parent(win, 560, 560)

        p = self._pal
        win.configure(fg_color=p["bg"])
        btn_row = ctk.CTkFrame(win, fg_color=p["panel"])
        btn_row.pack(fill="x", side="bottom")
        root = ctk.CTkScrollableFrame(win, fg_color=p["bg"])
        root.pack(fill="both", expand=True, padx=12, pady=12)

        lang_en = self._tr("settings_lang_en")
        lang_de = self._tr("settings_lang_de")
        lang_seg_var = ctk.StringVar(value=lang_de if self._lang == "de" else lang_en)

        ctk.CTkLabel(
            root,
            text=self._tr("settings_lang"),
            font=FONT_SECTION,
            fg_color="transparent",
            text_color=p["text"],
        ).pack(anchor="w", pady=(0, 4))
        ctk.CTkSegmentedButton(
            root,
            values=[lang_en, lang_de],
            variable=lang_seg_var,
            font=FONT_UI_SM,
            fg_color=p["panel"],
            selected_color=p["cyan_dim"],
            selected_hover_color=p["cyan"],
            unselected_color=p["panel_elev"],
            unselected_hover_color=p["border"],
            text_color=p["text"],
        ).pack(anchor="w", pady=(0, 12))

        ctk.CTkLabel(
            root,
            text=self._tr("settings_davinci_header"),
            font=FONT_SECTION,
            fg_color="transparent",
            text_color=p["text"],
        ).pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(
            root,
            text=self._tr("settings_davinci_intro"),
            font=FONT_HINT,
            fg_color="transparent",
            text_color=p["muted"],
            wraplength=500,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

        ctk.CTkLabel(
            root, text=self._tr("settings_preset"), font=FONT_UI_SM, fg_color="transparent", text_color=p["text"]
        ).pack(anchor="w")
        ent_preset = ctk.CTkEntry(root, font=FONT_UI, width=480)
        ent_preset.pack(fill="x", pady=(0, 12))
        ent_preset.insert(0, self._app_config.get("davinci_preset", ""))

        ctk.CTkLabel(
            root, text=self._tr("settings_output_dir"), font=FONT_UI_SM, fg_color="transparent", text_color=p["text"]
        ).pack(anchor="w")
        row_out = ctk.CTkFrame(root, fg_color="transparent")
        row_out.pack(fill="x", pady=(0, 12))
        ent_out = ctk.CTkEntry(row_out, font=FONT_UI)
        ent_out.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ent_out.insert(0, self._app_config.get("davinci_output_dir", ""))

        def browse_out() -> None:
            d = filedialog.askdirectory()
            if d:
                ent_out.delete(0, "end")
                ent_out.insert(0, d)

        ctk.CTkButton(
            row_out, text=self._tr("settings_browse"), width=36, command=browse_out, **self._button_kw("ghost")
        ).pack(side="right")

        ctk.CTkLabel(
            root,
            text=self._tr("settings_optional_header"),
            font=FONT_SECTION,
            fg_color="transparent",
            text_color=p["text"],
        ).pack(anchor="w", pady=(12, 4))
        ctk.CTkLabel(
            root,
            text=self._tr("settings_optional_hint"),
            font=FONT_HINT,
            fg_color="transparent",
            text_color=p["muted"],
            wraplength=500,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

        def _labeled_entry(label_key: str, key: str) -> ctk.CTkEntry:
            ctk.CTkLabel(
                root, text=self._tr(label_key), font=FONT_UI_SM, fg_color="transparent", text_color=p["text"]
            ).pack(anchor="w")
            e = ctk.CTkEntry(root, font=FONT_UI_SM, width=480)
            e.pack(fill="x", pady=(0, 8))
            e.insert(0, self._app_config.get(key, ""))
            return e

        ent_exe = _labeled_entry("settings_resolve_exe", "resolve_exe")
        ent_mod = _labeled_entry("settings_resolve_modules", "resolve_modules")
        ent_dll = _labeled_entry("settings_resolve_dll", "resolve_dll")

        def on_save() -> None:
            self._app_config["ui_language"] = "de" if (lang_seg_var.get() or "") == lang_de else "en"
            self._app_config["davinci_preset"] = ent_preset.get().strip()
            self._app_config["davinci_output_dir"] = ent_out.get().strip()
            self._app_config["resolve_exe"] = ent_exe.get().strip()
            self._app_config["resolve_modules"] = ent_mod.get().strip()
            self._app_config["resolve_dll"] = ent_dll.get().strip()
            self._save_app_config()
            self._apply_ui_language()
            win.destroy()
            self._settings_win = None

        def on_close() -> None:
            win.destroy()
            self._settings_win = None

        ctk.CTkButton(
            btn_row, text=self._tr("settings_save"), width=120, command=on_save, **self._button_kw("primary_emphasis")
        ).pack(side="right", padx=10, pady=10)
        ctk.CTkButton(btn_row, text=self._tr("settings_cancel"), width=100, command=on_close, **self._button_kw("ghost")).pack(
            side="right", padx=4, pady=10
        )
        win.protocol("WM_DELETE_WINDOW", on_close)

    def _export_row_indices(self) -> list[int]:
        if self._scene_select_mode:
            return [i for i, r in enumerate(self._scene_rows) if r["pick_var"].get()]
        return list(range(len(self._scene_rows)))

    def _import_fps_for_edl(self) -> float:
        return max(float(getattr(self, "_player_fps", 25.0) or 25.0), 1.0)

    def _toggle_convert_panel(self) -> None:
        self._convert_expanded = not self._convert_expanded
        if self._convert_expanded:
            self._btn_convert_toggle.configure(text=self._tr("timeline_converter_close"))
            self._convert_inner.pack(fill="x", padx=0, pady=(6, 0))
        else:
            self._btn_convert_toggle.configure(text=self._tr("timeline_converter_open"))
            self._convert_inner.pack_forget()

    def _browse_scene_import(self) -> None:
        fmt = self._var_import_format.get().strip().upper()
        if fmt == "FCPXML":
            fts = [(self._tr("fd_fcpxml"), "*.fcpxml *.xml"), (self._tr("fd_all"), "*.*")]
        else:
            fts = [(self._tr("fd_edl"), "*.edl *.txt"), (self._tr("fd_all"), "*.*")]
        fp = filedialog.askopenfilename(filetypes=fts)
        if not fp:
            return
        self._import_scene_file(Path(fp))

    def _import_scene_file(self, path: Path) -> None:
        from scene_formats import load_scenes

        fmt = self._var_import_format.get().strip().upper()
        try:
            spans = load_scenes(path, fmt, self._import_fps_for_edl())
        except Exception as e:
            messagebox.showerror(self._tr("dlg_error"), self._tr("import_failed", e=e))
            return
        if not spans:
            messagebox.showwarning(self._tr("import_replace_title"), self._tr("import_none_found"))
            return
        choice = messagebox.askyesnocancel(
            self._tr("import_replace_title"),
            self._tr("import_replace_body"),
        )
        if choice is None:
            return
        self._apply_scene_spans(spans, replace=bool(choice))

    def _apply_scene_spans(self, spans: list[Any], *, replace: bool) -> None:
        pairs = [(seconds_to_timecode(s.start_sec), seconds_to_timecode(s.end_sec)) for s in spans]
        if replace:
            picks = [True] * len(pairs) if self._scene_select_mode else None
            self._rebuild_scene_rows_from_pairs(pairs, picks)
            self._set_active_scene(0)
        else:
            for s, e in pairs:
                self._append_scene_row(s, e, pick=True if self._scene_select_mode else False)
            self._renumber_scene_labels()
            self._sync_scene_row_highlights()
            self._apply_palette()
        self._schedule_autosave_scenes()

    def _browse_convert_src(self) -> None:
        fmt = self._var_convert_from.get().strip().upper()
        if fmt == "FCPXML":
            fts = [(self._tr("fd_fcpxml"), "*.fcpxml *.xml"), (self._tr("fd_all"), "*.*")]
        elif fmt == "CSV":
            fts = [(self._tr("fd_csv"), "*.csv *.tsv"), (self._tr("fd_all"), "*.*")]
        else:
            fts = [(self._tr("fd_edl"), "*.edl *.txt"), (self._tr("fd_all"), "*.*")]
        fp = filedialog.askopenfilename(filetypes=fts)
        if fp:
            self._convert_src_var.set(fp)

    def _browse_convert_dst(self) -> None:
        fmt = self._var_convert_to.get().strip().upper()
        if fmt == "FCPXML":
            fts = [(self._tr("fd_fcpxml"), "*.fcpxml"), (self._tr("fd_all"), "*.*")]
        elif fmt == "CSV":
            fts = [(self._tr("fd_csv"), "*.csv"), (self._tr("fd_all"), "*.*")]
        else:
            fts = [(self._tr("fd_edl"), "*.edl"), (self._tr("fd_all"), "*.*")]
        fp = filedialog.asksaveasfilename(filetypes=fts, defaultextension=f".{fmt.lower()}")
        if fp:
            self._convert_dst_var.set(fp)

    def _run_format_convert(self) -> None:
        from scene_formats import convert_file

        src = Path(self._convert_src_var.get().strip())
        dst = Path(self._convert_dst_var.get().strip())
        if not str(src) or not str(dst):
            messagebox.showwarning(self._tr("dlg_error"), self._tr("convert_paths_required"))
            return
        if self._var_convert_from.get().strip().upper() == self._var_convert_to.get().strip().upper():
            messagebox.showwarning(self._tr("dlg_error"), self._tr("convert_same_format"))
            return
        clip = self.input_file.name if self.input_file else "clip.mp4"
        try:
            convert_file(
                src,
                dst,
                self._var_convert_from.get().strip().upper(),
                self._var_convert_to.get().strip().upper(),
                self._import_fps_for_edl(),
                clip_name=clip,
            )
        except Exception as e:
            messagebox.showerror(self._tr("dlg_error"), self._tr("convert_fail", e=e))
            return
        messagebox.showinfo(self._tr("import_replace_title"), self._tr("convert_ok", path=str(dst)))

    def _remove_exported_scenes_after_success(self) -> None:
        if not self._var_auto_remove_exported.get():
            return
        export_set = set(self._pending_remove_indices)
        if not export_set:
            return
        n = len(self._scene_rows)
        keep = [i for i in range(n) if i not in export_set]
        if len(keep) == n:
            return
        if not keep:
            if self._scene_select_mode:
                self._rebuild_scene_rows_from_pairs([("", "")], [False])
            else:
                self._rebuild_scene_rows_from_pairs([("", "")], None)
            self._set_active_scene(0)
            self._schedule_autosave_scenes()
            return
        pairs = [(self._scene_rows[i]["start"].get(), self._scene_rows[i]["end"].get()) for i in keep]
        picks = (
            [bool(self._scene_rows[i]["pick_var"].get()) for i in keep] if self._scene_select_mode else None
        )
        self._rebuild_scene_rows_from_pairs(pairs, picks)
        self._set_active_scene(0)
        self._schedule_autosave_scenes()

    def start_cutting_thread(self) -> None:
        if not self.input_file:
            messagebox.showerror(self._tr("dlg_error"), self._tr("err_no_video"))
            return
        try:
            scenes = self._scenes_for_export()
        except ValueError as e:
            messagebox.showerror(self._tr("dlg_scenes"), str(e))
            return
        self._pending_remove_indices = self._export_row_indices()
        label = self._codec_var.get() or ""
        self._set_status(self._tr("status_ffmpeg_working", label=label), self._pal.get("gold", "#c9a227"))
        self._btn_reset.configure(state="disabled")
        self._btn_ffmpeg.configure(state="disabled")
        self._btn_davinci.configure(state="disabled")
        out_path = self._unique_ffmpeg_output_path()
        threading.Thread(target=self.cut_video, args=(scenes, out_path), daemon=True).start()

    def start_davinci_thread(self) -> None:
        if sys.platform != "win32":
            messagebox.showinfo(self._tr("dlg_davinci"), self._tr("davinci_windows_only"))
            return
        if not self.input_file:
            messagebox.showerror(self._tr("dlg_error"), self._tr("err_no_video"))
            return
        try:
            scenes = self._scenes_for_export()
        except ValueError as e:
            messagebox.showerror(self._tr("dlg_scenes"), str(e))
            return
        self._pending_remove_indices = self._export_row_indices()
        self._set_status(self._tr("status_davinci_working"), self._pal.get("gold", "#c9a227"))
        self._btn_reset.configure(state="disabled")
        self._btn_ffmpeg.configure(state="disabled")
        self._btn_davinci.configure(state="disabled")
        assert self.input_file is not None
        cfg = dict(self._app_config)
        out_dir_str = (cfg.get("davinci_output_dir") or "").strip()
        out_dir = Path(out_dir_str).expanduser() if out_dir_str else Path.home() / "Videos"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        render_name = self._unique_davinci_output_basename(self.input_file.stem, out_dir)
        threading.Thread(target=self._davinci_worker, args=(scenes, render_name), daemon=True).start()

    def _davinci_worker(self, scenes: list[tuple[float, float]], render_basename: str) -> None:
        from cutter_i18n import tr

        lg = self._lang

        def ui(fn: Callable[[], None]) -> None:
            self.after(0, fn)

        def enable_btns() -> None:
            self._btn_reset.configure(state="normal")
            self._btn_ffmpeg.configure(state="normal")
            self._btn_davinci.configure(state="normal")

        try:
            from davinci_api import (
                ResolveError,
                apply_project_timeline_settings,
                cleanup_timelines,
                connect_resolve,
                render_with_preset,
                scripting_thread,
                set_resolve_path_overrides,
                to_forward,
            )
        except ImportError as e:
            ui(
                lambda err=str(e): messagebox.showerror(
                    tr(lg, "dlg_davinci"), tr(lg, "davinci_import_fail", e=err)
                )
            )
            ui(enable_btns)
            return

        cfg = dict(self._app_config)
        set_resolve_path_overrides(
            resolve_exe=cfg.get("resolve_exe") or None,
            modules_dir=cfg.get("resolve_modules") or None,
            fusionscript_dll=cfg.get("resolve_dll") or None,
        )

        out_dir_str = (cfg.get("davinci_output_dir") or "").strip()
        out_dir = Path(out_dir_str).expanduser() if out_dir_str else Path.home() / "Videos"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        preset = (cfg.get("davinci_preset") or "").strip() or None
        assert self.input_file is not None

        def log_status(msg: str) -> None:
            ui(lambda m=msg: self._lbl_status.configure(text=m, text_color=self._pal["muted"]))

        try:
            with scripting_thread():
                _resolve, project, media_pool, _root = connect_resolve(
                    status_callback=log_status,
                    auto_launch=True,
                )
                clips = media_pool.ImportMedia([to_forward(str(self.input_file))])
                if not clips:
                    raise ResolveError("ImportMedia lieferte keine Clips.")
                clip = clips[0]
                time.sleep(0.25)
                cleanup_timelines(project, media_pool, name_prefix="CutterGUI_")
                fps_raw = clip.GetClipProperty("FPS") or "25"
                res = clip.GetClipProperty("Resolution") or "1920x1080"
                apply_project_timeline_settings(project, fps_raw, res)

                def _fps_float(val: Any) -> float:
                    try:
                        return float(str(val).strip().split()[0])
                    except Exception:
                        return 25.0

                fps_f = _fps_float(fps_raw)
                try:
                    clip_frames = int(clip.GetClipProperty("Frames") or 0)
                except Exception:
                    clip_frames = 0

                tl_name = f"CutterGUI_{int(time.time())}"
                timeline = media_pool.CreateEmptyTimeline(tl_name)
                if timeline is None:
                    raise ResolveError("Leere Timeline konnte nicht erstellt werden.")
                project.SetCurrentTimeline(timeline)
                try:
                    rec = timeline.GetStartFrame()
                    rec = int(rec) if rec is not None else 0
                except Exception:
                    rec = 0

                for start_sec, end_sec in scenes:
                    duration_frames = max(1, int(round((end_sec - start_sec) * fps_f)))
                    start_f = int(round(start_sec * fps_f))
                    end_f = start_f + duration_frames - 1
                    if clip_frames > 0:
                        start_f = max(0, min(start_f, clip_frames - 1))
                        end_f = max(start_f, min(end_f, clip_frames - 1))
                    clip_info: dict[str, Any] = {
                        "mediaPoolItem": clip,
                        "startFrame": start_f,
                        "endFrame": end_f,
                        "trackIndex": 1,
                        "recordFrame": rec,
                        "mediaType": 1,
                    }
                    appended = media_pool.AppendToTimeline([clip_info])
                    if not appended:
                        raise ResolveError(
                            "Timeline-Schnitt fehlgeschlagen (AppendToTimeline). "
                            "Resolve-Version prüfen oder Zeiten erneut setzen."
                        )
                    rec += end_f - start_f + 1

                render_with_preset(
                    project,
                    output_dir=str(out_dir),
                    output_name=render_basename,
                    preset_name=preset,
                    status_callback=log_status,
                )
            ui(
                lambda rn=render_basename, od=out_dir: self._set_status(
                    tr(lg, "status_davinci_done", dir=str(od), name=rn),
                    self._pal.get("cyan", "#00c8ff"),
                )
            )
            ui(self._remove_exported_scenes_after_success)
        except ResolveError as e:
            ui(lambda: self._set_status(tr(lg, "status_davinci_err"), self._pal["stop"]))
            ui(lambda msg=str(e): messagebox.showerror(tr(lg, "dlg_resolve"), msg))
        except Exception as e:
            ui(lambda: self._set_status(tr(lg, "status_davinci_err"), self._pal["stop"]))
            ui(lambda msg=str(e): messagebox.showerror(tr(lg, "dlg_davinci"), msg))
        finally:
            ui(enable_btns)

    def cut_video(self, scenes: list[tuple[float, float]], out_path: Path) -> None:
        from cutter_i18n import tr

        lg = self._lang
        assert self.input_file is not None
        out = out_path

        codec_label = self._codec_var.get() or next(iter(FFMPEG_CODECS))
        v_extra = list(FFMPEG_CODECS.get(codec_label, FFMPEG_CODECS[next(iter(FFMPEG_CODECS))]))

        def ui(fn: Callable[[], None]) -> None:
            self.after(0, fn)

        run_kw: dict[str, Any] = dict(
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if sys.platform == "win32":
            run_kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]

        try:
            if len(scenes) == 1:
                st, en = scenes[0]
                command = [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(self.input_file),
                    "-ss",
                    str(st),
                    "-to",
                    str(en),
                    *v_extra,
                    "-c:a",
                    "aac",
                    "-b:a",
                    "320k",
                    str(out),
                ]
                subprocess.run(command, **run_kw)
            else:
                # concat erwartet [v0][a0][v1][a1]… — nicht alle v dann alle a.
                vchains: list[str] = []
                achains: list[str] = []
                for i, (st, en) in enumerate(scenes):
                    stf = f"{st:.6f}"
                    enf = f"{en:.6f}"
                    vchains.append(f"[0:v]trim=start={stf}:end={enf},setpts=PTS-STARTPTS[v{i}]")
                    achains.append(f"[0:a]atrim=start={stf}:end={enf},asetpts=PTS-STARTPTS[a{i}]")
                n = len(scenes)
                concat_in = "".join(f"[v{i}][a{i}]" for i in range(n))
                has_audio = _ffprobe_has_audio_stream(self.input_file)
                if has_audio:
                    fc = ";".join(vchains + achains) + f";{concat_in}concat=n={n}:v=1:a=1[outv][outa]"
                    command = [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(self.input_file),
                        "-filter_complex",
                        fc,
                        "-map",
                        "[outv]",
                        "-map",
                        "[outa]",
                        *v_extra,
                        "-c:a",
                        "aac",
                        "-b:a",
                        "320k",
                        str(out),
                    ]
                else:
                    concat_v = "".join(f"[v{i}]" for i in range(n))
                    fc = ";".join(vchains) + f";{concat_v}concat=n={n}:v=1:a=0[outv]"
                    command = [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(self.input_file),
                        "-filter_complex",
                        fc,
                        "-map",
                        "[outv]",
                        *v_extra,
                        "-an",
                        str(out),
                    ]
                subprocess.run(command, **run_kw)
            ui(
                lambda: self._set_status(
                    tr(lg, "status_done", name=out.name),
                    self._pal.get("cyan", "#00c8ff"),
                )
            )
            ui(self._remove_exported_scenes_after_success)
        except subprocess.CalledProcessError as e:
            err = ""
            if e.stderr:
                err = e.stderr.decode("utf-8", errors="replace")[-800:]
            print(err)
            ui(lambda: self._set_status(tr(lg, "status_ffmpeg_err"), self._pal["stop"]))
            ui(lambda: messagebox.showerror(tr(lg, "btn_ffmpeg"), tr(lg, "ffmpeg_render_fail")))
        finally:

            def _enable_render_buttons() -> None:
                self._btn_reset.configure(state="normal")
                self._btn_ffmpeg.configure(state="normal")
                self._btn_davinci.configure(state="normal")

            ui(_enable_render_buttons)


if __name__ == "__main__":
    app = VideoCutterApp()
    app.mainloop()
