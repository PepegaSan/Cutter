"""EDL / CSV / FCPXML scene lists — parse, write, and convert between formats."""

from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class SceneSpan:
    """One scene as seconds on the source (absolute in/out)."""

    start_sec: float
    end_sec: float


def seconds_to_edl_tc(sec: float, fps: float) -> str:
    """HH:MM:SS:FF (non-drop) for CMX-style EDL source fields."""
    if sec < 0:
        sec = 0.0
    fpi = max(int(round(fps)), 1)
    total_frames = int(round(sec * fpi))
    ff = total_frames % fpi
    rem = total_frames // fpi
    ss = rem % 60
    rem //= 60
    mm = rem % 60
    hh = rem // 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def edl_tc_to_seconds(tc: str, fps: float) -> float:
    parts = tc.strip().split(":")
    if len(parts) != 4:
        raise ValueError(f"Expected HH:MM:SS:FF, got {tc!r}")
    hh, mm, ss, ff = (int(p) for p in parts)
    fpi = max(float(fps), 1.0)
    return hh * 3600 + mm * 60 + ss + ff / fpi


def parse_edl(path: Path, fps: float = 25.0) -> list[SceneSpan]:
    """Parse simple CMX-style lines with source in/out in columns 4–5."""
    scenes: list[SceneSpan] = []
    pat = re.compile(
        r"^\s*\d+\s+\S+\s+V\s+\S+\s+(\d\d:\d\d:\d\d:\d\d)\s+(\d\d:\d\d:\d\d:\d\d)"
    )
    text = path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        m = pat.match(line)
        if not m:
            continue
        src_in, src_out = m.group(1), m.group(2)
        start = edl_tc_to_seconds(src_in, fps)
        end = edl_tc_to_seconds(src_out, fps)
        if end > start:
            scenes.append(SceneSpan(start_sec=start, end_sec=end))
    return scenes


def _parse_fcpx_rational(value: str) -> float:
    v = (value or "").strip()
    if not v.endswith("s"):
        raise ValueError(f"Unsupported FCPXML time token: {value!r}")
    core = v[:-1]
    if "/" in core:
        a, b = core.split("/", 1)
        return float(a) / float(b)
    return float(core)


def parse_fcpxml(path: Path) -> list[SceneSpan]:
    tree = ET.parse(path)
    root = tree.getroot()
    scenes: list[SceneSpan] = []
    for node in root.findall(".//asset-clip"):
        start_raw = node.attrib.get("start")
        dur_raw = node.attrib.get("duration")
        if not start_raw or not dur_raw:
            continue
        start = _parse_fcpx_rational(start_raw)
        dur = _parse_fcpx_rational(dur_raw)
        end = start + dur
        if end > start:
            scenes.append(SceneSpan(start_sec=start, end_sec=end))
    return scenes


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def parse_csv(path: Path) -> list[SceneSpan]:
    """
    Accepts CSV with a header row. Recognised columns (case/spacing tolerant):
    - start_sec + end_sec (float seconds)
    - start + end (float seconds)
    - start_timecode + end_timecode (HH:MM:SS.mmm — uses fps only if needed)
    """
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not text:
        return []
    reader = csv.DictReader(text)
    if not reader.fieldnames:
        return []
    fn = {_norm_key(c): c for c in reader.fieldnames}

    def pick(*candidates: str) -> str | None:
        for cand in candidates:
            k = _norm_key(cand)
            if k in fn:
                return fn[k]
        return None

    c_start_sec = pick("start_sec", "startseconds", "in_sec", "in")
    c_end_sec = pick("end_sec", "endseconds", "out_sec", "out")
    c_start_tc = pick("start_timecode", "starttimecode", "timecode_in")
    c_end_tc = pick("end_timecode", "endtimecode", "timecode_out")

    scenes: list[SceneSpan] = []
    for row in reader:
        if c_start_sec and c_end_sec:
            try:
                a = float((row.get(c_start_sec) or "").strip().replace(",", "."))
                b = float((row.get(c_end_sec) or "").strip().replace(",", "."))
            except ValueError:
                continue
            if b > a:
                scenes.append(SceneSpan(start_sec=a, end_sec=b))
        elif c_start_tc and c_end_tc:
            try:
                a = _parse_vlcish_time((row.get(c_start_tc) or "").strip())
                b = _parse_vlcish_time((row.get(c_end_tc) or "").strip())
            except Exception:
                continue
            if b > a:
                scenes.append(SceneSpan(start_sec=a, end_sec=b))
    if scenes:
        return scenes
    # Fallback: two numeric columns per row (no recognised header)
    for row in csv.reader(text.splitlines()):
        if len(row) < 2:
            continue
        try:
            a = float(row[0].strip().replace(",", "."))
            b = float(row[1].strip().replace(",", "."))
        except ValueError:
            continue
        if b > a:
            scenes.append(SceneSpan(start_sec=a, end_sec=b))
    return scenes


def _parse_vlcish_time(raw: str) -> float:
    """HH:MM:SS.mmm or HH:MM:SS / MM:SS.mmm / SS.mmm → seconds."""
    s = raw.strip()
    if not s:
        raise ValueError("empty")
    parts = s.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError as e:
        raise ValueError(raw) from e
    raise ValueError(raw)


def write_csv(scenes: Iterable[SceneSpan], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["start_sec", "end_sec"])
        for s in scenes:
            w.writerow([f"{s.start_sec:.6f}", f"{s.end_sec:.6f}"])


def write_edl(scenes: Iterable[SceneSpan], path: Path, fps: float = 25.0, reel: str = "AX") -> None:
    lines = [
        "TITLE: Video Cutter export",
        "FCM: NON-DROP FRAME",
        "",
    ]
    for i, s in enumerate(scenes, start=1):
        src_in = seconds_to_edl_tc(s.start_sec, fps)
        src_out = seconds_to_edl_tc(s.end_sec, fps)
        rec_in = seconds_to_edl_tc(0.0, fps)
        rec_out = seconds_to_edl_tc(max(0.0, s.end_sec - s.start_sec), fps)
        lines.append(
            f"{i:03d}  {reel:<8} V     C        {src_in} {src_out} {rec_in} {rec_out}"
        )
        lines.append("* FROM CLIP NAME: export.mp4")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_fcpxml(
    scenes: Iterable[SceneSpan],
    path: Path,
    fps: float = 25.0,
    clip_name: str = "clip.mp4",
) -> None:
    fpi = max(int(round(fps)), 1)
    seq = list(scenes)
    max_end = max((s.end_sec for s in seq), default=0.0)
    asset_frames = max(int(round(max_end * fpi)) + fpi * 120, fpi * 3600)
    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!DOCTYPE fcpxml>",
        '<fcpxml version="1.10">',
        "  <resources>",
        f'    <format id="r1" frameDuration="1/{fpi}s" width="1920" height="1080"/>',
        f'    <asset id="r2" name="{_xml_escape(clip_name)}" start="0s" duration="{asset_frames}/{fpi}s" hasVideo="1" hasAudio="1" format="r1"/>',
        "  </resources>",
        "  <library>",
        '    <event name="Video Cutter">',
        '      <project name="Exported markers">',
        f'        <sequence format="r1" duration="1/{fpi}s" tcStart="0s" tcFormat="NDF">',
        "          <spine>",
    ]
    offset_frames = 0
    for s in scenes:
        sf = int(round(s.start_sec * fpi))
        dur_f = max(1, int(round((s.end_sec - s.start_sec) * fpi)))
        parts.append(
            f'            <asset-clip name="scene" ref="r2" offset="{offset_frames}/{fpi}s" '
            f'start="{sf}/{fpi}s" duration="{dur_f}/{fpi}s"/>'
        )
        offset_frames += dur_f
    parts.extend(
        [
            "          </spine>",
            "        </sequence>",
            "      </project>",
            "    </event>",
            "</library>",
            "</fcpxml>",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def _xml_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def sniff_format(path: Path) -> str | None:
    suf = path.suffix.lower()
    if suf in (".edl",):
        return "EDL"
    if suf in (".fcpxml", ".xml"):
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:2000]
        except OSError:
            return None
        if "fcpxml" in head.lower():
            return "FCPXML"
        return "FCPXML"
    if suf in (".csv", ".tsv"):
        return "CSV"
    return None


def load_scenes(path: Path, fmt: str | None, fps: float) -> list[SceneSpan]:
    f = (fmt or sniff_format(path) or "").upper()
    if f == "EDL":
        return parse_edl(path, fps=fps)
    if f == "FCPXML":
        return parse_fcpxml(path)
    if f == "CSV":
        return parse_csv(path)
    raise ValueError(f"Unknown format: {fmt!r}")


def save_scenes(path: Path, fmt: str, scenes: Iterable[SceneSpan], fps: float, clip_name: str) -> None:
    f = fmt.upper()
    seq = list(scenes)
    if f == "EDL":
        write_edl(seq, path, fps=fps)
    elif f == "FCPXML":
        write_fcpxml(seq, path, fps=fps, clip_name=clip_name)
    elif f == "CSV":
        write_csv(seq, path)
    else:
        raise ValueError(f"Unknown format: {fmt!r}")


def convert_file(
    src: Path,
    dst: Path,
    src_fmt: str,
    dst_fmt: str,
    fps: float,
    clip_name: str = "clip.mp4",
) -> None:
    scenes = load_scenes(src, src_fmt, fps)
    if not scenes:
        raise ValueError("No scenes found in source file.")
    save_scenes(dst, dst_fmt, scenes, fps=fps, clip_name=clip_name)
