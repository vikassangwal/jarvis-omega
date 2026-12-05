"""
JARVIS OMEGA - Media Tools
===========================
Built-in tools for media processing:
- Audio: convert, transcribe, synthesize, analyze
- Video: convert, extract frames, trim, merge
- Images: convert, resize, crop, filter, OCR
- Speech: STT/TTS integration
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter
from tools.builtin.file_tools import get_workspace

logger = logging.getLogger("vega.tools.media")

MAX_MEDIA_INPUT_BYTES = 500 * 1024 * 1024  # 500 MB
MAX_MEDIA_DIMENSION = 7680
MAX_MEDIA_DURATION_SEC = 1800
_MEDIA_SEMAPHORE = asyncio.Semaphore(2)


def _resolve_media_input(raw_path: str) -> Path:
    resolved = get_workspace().resolve_path(raw_path)
    if not resolved.exists() or not resolved.is_file():
        raise FileNotFoundError(f"Input file not found: {raw_path}")
    if resolved.stat().st_size > MAX_MEDIA_INPUT_BYTES:
        raise ValueError(f"Media file exceeds maximum size limit ({MAX_MEDIA_INPUT_BYTES} bytes)")
    return resolved


def _resolve_media_output(raw_path: str) -> Path:
    ws = get_workspace()
    resolved = ws.resolve_path(raw_path)
    ws.ensure_parent(resolved)
    return resolved


def _validate_int(val: Any, name: str, minimum: int, maximum: int) -> int:
    try:
        num = int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid integer for {name}: {val!r}") from exc
    if num < minimum or num > maximum:
        raise ValueError(f"{name} out of allowed range [{minimum}, {maximum}]")
    return num


def _validate_float(val: Any, name: str, minimum: float, maximum: float) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid number for {name}: {val!r}") from exc
    if num < minimum or num > maximum:
        raise ValueError(f"{name} out of allowed range [{minimum}, {maximum}]")
    return num


def _safe_concat_entry(path: Path) -> str:
    raw = str(path)
    if any(ch in raw for ch in ("\n", "\r", "\x00", "'", '"')):
        raise ValueError("Unsafe characters in media concat file path")
    return f"file '{raw}'\n"


# =============================================================================
# MEDIA TOOLS IMPLEMENTATION
# =============================================================================

_ALLOWED_AUDIO_CODECS = frozenset({"libmp3lame", "aac", "flac", "pcm_s16le", "libvorbis", "libopus", "copy", "mp3", "wav", "ogg", "m4a"})
_ALLOWED_VIDEO_CODECS = frozenset({"libx264", "libx265", "libvpx-vp9", "copy", "h264", "hevc"})
_ALLOWED_PRESETS = frozenset({"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"})
_BITRATE_RE = re.compile(r"^\d{2,5}[kKmM]?$") if "re" in globals() else None


def _validate_choice(value: Any, allowed: frozenset[str], name: str) -> str:
    cleaned = str(value or "").strip().lower()
    if cleaned not in allowed:
        raise ValueError(f"Unsupported {name}: {cleaned!r}")
    return cleaned


def _validate_bitrate(value: Any) -> str:
    import re as _re
    cleaned = str(value or "192k").strip()
    if not _re.fullmatch(r"\d{2,5}[kKmM]?", cleaned):
        raise ValueError(f"Invalid bitrate format: {cleaned!r}")
    return cleaned


class MediaProcessor:
    """Media processing utilities with bounded concurrency, memory/duration caps, and safe timeouts."""

    @staticmethod
    def _get_ffmpeg() -> str:
        """Get ffmpeg path."""
        return shutil.which("ffmpeg") or "ffmpeg"

    @staticmethod
    def _get_ffprobe() -> str:
        """Get ffprobe path."""
        return shutil.which("ffprobe") or "ffprobe"

    @staticmethod
    async def run_ffmpeg(args: list[str], timeout: int = 300) -> tuple[int, str, str]:
        """Run ffmpeg command under concurrency semaphore with strict timeout and cleanup."""
        bounded_timeout = max(5, min(int(timeout), MAX_MEDIA_DURATION_SEC))
        protocol_args = [] if "-protocol_whitelist" in args else ["-protocol_whitelist", "file,pipe"]
        cmd = [MediaProcessor._get_ffmpeg(), "-y", "-nostdin"] + protocol_args + args
        async with _MEDIA_SEMAPHORE:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=bounded_timeout)
                return proc.returncode, stdout.decode(errors="replace"), stderr.decode(errors="replace")
            except asyncio.TimeoutError:
                proc.kill()
                try:
                    await asyncio.wait_for(proc.communicate(), timeout=5)
                except asyncio.TimeoutError:
                    pass
                return -1, "", "FFmpeg execution timed out and was terminated"

    @staticmethod
    async def get_media_info(file_path: str, timeout: int = 30) -> dict:
        """Get media file information using ffprobe with timeout."""
        resolved = _resolve_media_input(file_path)
        cmd = [
            MediaProcessor._get_ffprobe(),
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(resolved),
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return {"error": "ffprobe timed out"}
        if proc.returncode == 0:
            return json.loads(stdout.decode(errors="replace"))
        return {"error": stderr.decode(errors="replace")}


# =============================================================================
# AUDIO TOOLS
# =============================================================================

async def audio_convert(params: dict) -> dict:
    """Convert audio file format."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    format = params.get("format", "mp3")
    bitrate = params.get("bitrate", "192k")
    sample_rate = params.get("sample_rate", 44100)
    channels = params.get("channels", 2)

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        fmt_val = _validate_choice(format, _ALLOWED_AUDIO_CODECS, "audio codec/format")
        br_val = _validate_bitrate(bitrate)
        sample_rate = _validate_int(sample_rate, "sample_rate", 8000, 192000)
        channels = _validate_int(channels, "channels", 1, 8)
        args = [
            "-i", str(input_file),
            "-c:a", "libmp3lame" if fmt_val == "mp3" else fmt_val,
            "-b:a", br_val,
            "-ar", str(sample_rate),
            "-ac", str(channels),
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {
                "success": True,
                "output": str(output_file),
                "size": output_file.stat().st_size,
            }
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_extract(params: dict) -> dict:
    """Extract audio from video file."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    format = params.get("format", "mp3")
    bitrate = params.get("bitrate", "192k")
    start_time = params.get("start_time")
    duration = params.get("duration")

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        fmt_val = _validate_choice(format, _ALLOWED_AUDIO_CODECS, "audio codec/format")
        br_val = _validate_bitrate(bitrate)
        args = ["-i", str(input_file), "-vn", "-c:a", "libmp3lame" if fmt_val == "mp3" else fmt_val, "-b:a", br_val]

        if start_time is not None:
            args.extend(["-ss", str(_validate_float(start_time, "start_time", 0.0, 86400.0))])
        if duration is not None:
            args.extend(["-t", str(_validate_float(duration, "duration", 0.01, MAX_MEDIA_DURATION_SEC))])

        args.append(str(output_file))

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_trim(params: dict) -> dict:
    """Trim audio file."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    start_time = params.get("start_time", 0)
    end_time = params.get("end_time")
    duration = params.get("duration")

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        start_val = _validate_float(start_time, "start_time", 0.0, 86400.0)
        args = ["-i", str(input_file), "-ss", str(start_val), "-c", "copy"]

        if duration is not None:
            args.extend(["-t", str(_validate_float(duration, "duration", 0.01, MAX_MEDIA_DURATION_SEC))])
        elif end_time is not None:
            end_val = _validate_float(end_time, "end_time", 0.01, 86400.0)
            args.extend(["-t", str(max(0.01, end_val - start_val))])

        args.append(str(output_file))

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_merge(params: dict) -> dict:
    """Merge multiple audio files using workspace-contained paths and safe concat manifests."""
    inputs = params.get("inputs", [])
    output_path = params.get("output", "")
    format = params.get("format", "mp3")

    if not inputs or not output_path:
        return {"success": False, "error": "Inputs and output required"}

    try:
        resolved_inputs = [_resolve_media_input(inp) for inp in inputs]
        output_file = _resolve_media_output(output_path)

        ws_tmp = get_workspace().resolve_path(".tmp/media_concat")
        ws_tmp.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", dir=str(ws_tmp), delete=False, encoding="utf-8") as f:
            for resolved_inp in resolved_inputs:
                f.write(_safe_concat_entry(resolved_inp))
            concat_file = f.name

        try:
            args = [
                "-protocol_whitelist", "file,pipe",
                "-f", "concat", "-safe", "0",
                "-i", concat_file,
                "-c:a", "libmp3lame" if format == "mp3" else str(format),
                str(output_file),
            ]
            code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

            if code == 0:
                return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
            return {"success": False, "error": stderr}
        finally:
            if os.path.exists(concat_file):
                os.unlink(concat_file)
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_info(params: dict) -> dict:
    """Get audio file information."""
    input_path = params.get("input", "")

    if not input_path:
        return {"success": False, "error": "Input path required"}

    try:
        input_file = _resolve_media_input(input_path)
        info = await MediaProcessor.get_media_info(str(input_file))
        return {"success": True, "info": info}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_normalize(params: dict) -> dict:
    """Normalize audio volume."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    target_level = params.get("target_level", -16)  # LUFS

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        level_val = _validate_float(target_level, "target_level", -70.0, -5.0)
        args1 = [
            "-i", str(input_file),
            "-af", f"loudnorm=I={level_val}:TP=-1.5:LRA=11:print_format=json",
            "-f", "null", "-",
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args1)

        if code != 0:
            return {"success": False, "error": stderr}

        import re
        json_match = re.search(r'\{.*\}', stderr, re.DOTALL)
        if not json_match:
            return {"success": False, "error": "Could not parse loudnorm output"}

        measured = json.loads(json_match.group())

        args2 = [
            "-i", str(input_file),
            "-af", f"loudnorm=I={level_val}:TP=-1.5:LRA=11:measured_I={float(measured['input_i'])}:measured_TP={float(measured['input_tp'])}:measured_LRA={float(measured['input_lra'])}:measured_thresh={float(measured['input_thresh'])}:offset={float(measured['target_offset'])}:linear=true:print_format=summary",
            "-c:a", "libmp3lame",
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args2)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size, "measured": measured}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


# =============================================================================
# VIDEO TOOLS
# =============================================================================

async def video_convert(params: dict) -> dict:
    """Convert video file format."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    format = params.get("format", "mp4")
    video_codec = params.get("video_codec", "libx264")
    audio_codec = params.get("audio_codec", "aac")
    crf = params.get("crf", 23)
    preset = params.get("preset", "medium")

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        vc_val = _validate_choice(video_codec, _ALLOWED_VIDEO_CODECS, "video_codec")
        ac_val = _validate_choice(audio_codec, _ALLOWED_AUDIO_CODECS, "audio_codec")
        preset_val = _validate_choice(preset, _ALLOWED_PRESETS, "preset")
        crf_val = _validate_int(crf, "crf", 0, 51)
        args = [
            "-i", str(input_file),
            "-c:v", vc_val,
            "-crf", str(crf_val),
            "-preset", preset_val,
            "-c:a", ac_val,
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_trim(params: dict) -> dict:
    """Trim video file."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    start_time = params.get("start_time", 0)
    end_time = params.get("end_time")
    duration = params.get("duration")

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        start_val = _validate_float(start_time, "start_time", 0.0, 86400.0)
        args = ["-i", str(input_file), "-ss", str(start_val), "-c", "copy"]

        if duration is not None:
            args.extend(["-t", str(_validate_float(duration, "duration", 0.01, MAX_MEDIA_DURATION_SEC))])
        elif end_time is not None:
            end_val = _validate_float(end_time, "end_time", 0.01, 86400.0)
            args.extend(["-t", str(max(0.01, end_val - start_val))])

        args.append(str(output_file))

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_extract_frames(params: dict) -> dict:
    """Extract frames from video."""
    input_path = params.get("input", "")
    output_dir = params.get("output_dir", "")
    fps = params.get("fps", 1)
    format = params.get("format", "jpg")
    start_time = params.get("start_time")
    duration = params.get("duration")
    scale = params.get("scale")

    if not input_path or not output_dir:
        return {"success": False, "error": "Input and output directory required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_path = get_workspace().resolve_path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        fps_val = _validate_float(fps, "fps", 0.01, 120.0)
        fmt_safe = "png" if str(format).lower() == "png" else "jpg"
        vf = f"fps={fps_val}"
        if scale:
            import re
            if not re.fullmatch(r"-?\d{1,4}:-?\d{1,4}", str(scale)):
                return {"success": False, "error": "Invalid scale parameter"}
            vf += f",scale={scale}"

        args = ["-i", str(input_file), "-vf", vf]

        if start_time is not None:
            args.insert(1, str(_validate_float(start_time, "start_time", 0.0, 86400.0)))
            args.insert(1, "-ss")

        if duration is not None:
            args.extend(["-t", str(_validate_float(duration, "duration", 0.01, MAX_MEDIA_DURATION_SEC))])

        args.extend(["-f", "image2", str(output_path / f"frame_%06d.{fmt_safe}")])

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            frames = list(output_path.glob(f"frame_*.{fmt_safe}"))
            return {"success": True, "frames": len(frames), "output_dir": str(output_path)}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_merge(params: dict) -> dict:
    """Merge multiple video files using workspace-contained paths and safe concat manifests."""
    inputs = params.get("inputs", [])
    output_path = params.get("output", "")
    format = params.get("format", "mp4")

    if not inputs or not output_path:
        return {"success": False, "error": "Inputs and output required"}

    try:
        resolved_inputs = [_resolve_media_input(inp) for inp in inputs]
        output_file = _resolve_media_output(output_path)

        ws_tmp = get_workspace().resolve_path(".tmp/media_concat")
        ws_tmp.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", dir=str(ws_tmp), delete=False, encoding="utf-8") as f:
            for resolved_inp in resolved_inputs:
                f.write(_safe_concat_entry(resolved_inp))
            concat_file = f.name

        try:
            args = [
                "-protocol_whitelist", "file,pipe",
                "-f", "concat", "-safe", "0",
                "-i", concat_file,
                "-c", "copy",
                str(output_file),
            ]
            code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

            if code == 0:
                return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
            return {"success": False, "error": stderr}
        finally:
            if os.path.exists(concat_file):
                os.unlink(concat_file)
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_info(params: dict) -> dict:
    """Get video file information."""
    input_path = params.get("input", "")

    if not input_path:
        return {"success": False, "error": "Input path required"}

    try:
        input_file = _resolve_media_input(input_path)
        info = await MediaProcessor.get_media_info(str(input_file))
        return {"success": True, "info": info}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_resize(params: dict) -> dict:
    """Resize video."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    width = params.get("width")
    height = params.get("height")
    keep_aspect = params.get("keep_aspect", True)

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    if not width and not height:
        return {"success": False, "error": "Width or height required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        w_val = _validate_int(width, "width", 1, MAX_MEDIA_DIMENSION) if width else -1
        h_val = _validate_int(height, "height", 1, MAX_MEDIA_DIMENSION) if height else -1
        if width and height:
            scale_filter = f"scale={w_val}:{h_val}"
        elif width:
            scale_filter = f"scale={w_val}:-1"
        else:
            scale_filter = f"scale=-1:{h_val}"

        args = [
            "-i", str(input_file),
            "-vf", scale_filter,
            "-c:a", "copy",
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


# =============================================================================
# IMAGE TOOLS
# =============================================================================

async def image_convert(params: dict) -> dict:
    """Convert image format."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    format = params.get("format", "png")
    quality = params.get("quality", 90)

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        q_val = _validate_int(quality, "quality", 1, 100)
        args = ["-i", str(input_file)]

        if str(format).lower() in ["jpg", "jpeg"]:
            args.extend(["-q:v", str(q_val)])

        args.append(str(output_file))

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def image_resize(params: dict) -> dict:
    """Resize image."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    width = params.get("width")
    height = params.get("height")
    keep_aspect = params.get("keep_aspect", True)
    quality = params.get("quality", 90)

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    if not width and not height:
        return {"success": False, "error": "Width or height required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        q_val = _validate_int(quality, "quality", 1, 100)
        w_val = _validate_int(width, "width", 1, MAX_MEDIA_DIMENSION) if width else None
        h_val = _validate_int(height, "height", 1, MAX_MEDIA_DIMENSION) if height else None

        if w_val and h_val:
            if keep_aspect:
                scale_filter = f"scale='min({w_val},iw)':'min({h_val},ih)':force_original_aspect_ratio=decrease"
            else:
                scale_filter = f"scale={w_val}:{h_val}"
        elif w_val:
            scale_filter = f"scale={w_val}:-1"
        else:
            scale_filter = f"scale=-1:{h_val}"

        args = [
            "-i", str(input_file),
            "-vf", scale_filter,
            "-q:v", str(q_val),
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def image_crop(params: dict) -> dict:
    """Crop image."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    x = params.get("x", 0)
    y = params.get("y", 0)
    width = params.get("width")
    height = params.get("height")

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    if not width or not height:
        return {"success": False, "error": "Width and height required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        x_val = _validate_int(x, "x", 0, MAX_MEDIA_DIMENSION)
        y_val = _validate_int(y, "y", 0, MAX_MEDIA_DIMENSION)
        w_val = _validate_int(width, "width", 1, MAX_MEDIA_DIMENSION)
        h_val = _validate_int(height, "height", 1, MAX_MEDIA_DIMENSION)
        args = [
            "-i", str(input_file),
            "-vf", f"crop={w_val}:{h_val}:{x_val}:{y_val}",
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def image_filter(params: dict) -> dict:
    """Apply filter to image."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    filter_name = params.get("filter", "grayscale")
    intensity = params.get("intensity", 1.0)

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    try:
        input_file = _resolve_media_input(input_path)
        output_file = _resolve_media_output(output_path)
        val = _validate_float(intensity, "intensity", 0.0, 10.0)

        filters = {
            "grayscale": "format=gray",
            "sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131",
            "invert": "negate",
            "blur": f"boxblur={int(val*5)}",
            "sharpen": f"unsharp=5:5:{val}:5:5:0",
            "brightness": f"eq=brightness={val-1}",
            "contrast": f"eq=contrast={val}",
            "saturate": f"eq=saturation={val}",
            "vignette": f"vignette=a={val}",
        }

        filter_str = filters.get(filter_name)
        if not filter_str:
            return {"success": False, "error": f"Unknown filter: {filter_name}"}

        args = [
            "-i", str(input_file),
            "-vf", filter_str,
            str(output_file),
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


# =============================================================================
# REGISTRATION
# =============================================================================

def register_media_tools(registry: ToolRegistry) -> None:
    tools = [
        # Audio tools
        ("audio_convert", audio_convert, "Convert audio format", [
            ToolParameter("input", "string", "Input file path", required=True),
            ToolParameter("output", "string", "Output file path", required=True),
            ToolParameter("format", "string", "Output format: mp3, wav, flac, ogg, aac", default="mp3"),
            ToolParameter("bitrate", "string", "Audio bitrate", default="192k"),
            ToolParameter("sample_rate", "integer", "Sample rate", default=44100),
            ToolParameter("channels", "integer", "Audio channels", default=2),
        ], {"requires_approval": False, "sandboxed": True}),

        ("audio_extract", audio_extract, "Extract audio from video", [
            ToolParameter("input", "string", "Input video file", required=True),
            ToolParameter("output", "string", "Output audio file", required=True),
            ToolParameter("format", "string", "Output format: mp3, wav, flac", default="mp3"),
            ToolParameter("bitrate", "string", "Audio bitrate", default="192k"),
            ToolParameter("start_time", "number", "Start time in seconds"),
            ToolParameter("duration", "number", "Duration in seconds"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("audio_trim", audio_trim, "Trim audio file", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("start_time", "number", "Start time in seconds", default=0),
            ToolParameter("end_time", "number", "End time in seconds"),
            ToolParameter("duration", "number", "Duration in seconds"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("audio_merge", audio_merge, "Merge audio files", [
            ToolParameter("inputs", "array", "List of input files", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("format", "string", "Output format", default="mp3"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("audio_info", audio_info, "Get audio file info", [
            ToolParameter("input", "string", "Input file", required=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("audio_normalize", audio_normalize, "Normalize audio volume", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("target_level", "number", "Target LUFS level", default=-16),
        ], {"requires_approval": False, "sandboxed": True}),

        # Video tools
        ("video_convert", video_convert, "Convert video format", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("format", "string", "Output format: mp4, mkv, webm", default="mp4"),
            ToolParameter("video_codec", "string", "Video codec", default="libx264"),
            ToolParameter("audio_codec", "string", "Audio codec", default="aac"),
            ToolParameter("crf", "integer", "Constant Rate Factor (quality)", default=23),
            ToolParameter("preset", "string", "Encoding preset", default="medium"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("video_trim", video_trim, "Trim video file", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("start_time", "number", "Start time in seconds", default=0),
            ToolParameter("end_time", "number", "End time in seconds"),
            ToolParameter("duration", "number", "Duration in seconds"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("video_extract_frames", video_extract_frames, "Extract frames from video", [
            ToolParameter("input", "string", "Input video file", required=True),
            ToolParameter("output_dir", "string", "Output directory", required=True),
            ToolParameter("fps", "number", "Frames per second", default=1),
            ToolParameter("format", "string", "Image format: jpg, png", default="jpg"),
            ToolParameter("start_time", "number", "Start time in seconds"),
            ToolParameter("duration", "number", "Duration in seconds"),
            ToolParameter("scale", "string", "Scale filter: width:height"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("video_merge", video_merge, "Merge video files", [
            ToolParameter("inputs", "array", "List of input files", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("format", "string", "Output format", default="mp4"),
        ], {"requires_approval": False, "sandboxed": True}),

        ("video_info", video_info, "Get video file info", [
            ToolParameter("input", "string", "Input file", required=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("video_resize", video_resize, "Resize video", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("width", "integer", "Output width"),
            ToolParameter("height", "integer", "Output height"),
            ToolParameter("keep_aspect", "boolean", "Keep aspect ratio", default=True),
        ], {"requires_approval": False, "sandboxed": True}),

        # Image tools
        ("image_convert", image_convert, "Convert image format", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("format", "string", "Output format: png, jpg, webp, bmp", default="png"),
            ToolParameter("quality", "integer", "Quality 1-100", default=90),
        ], {"requires_approval": False, "sandboxed": True}),

        ("image_resize", image_resize, "Resize image", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("width", "integer", "Output width"),
            ToolParameter("height", "integer", "Output height"),
            ToolParameter("keep_aspect", "boolean", "Keep aspect ratio", default=True),
            ToolParameter("quality", "integer", "Quality 1-100", default=90),
        ], {"requires_approval": False, "sandboxed": True}),

        ("image_crop", image_crop, "Crop image", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("x", "integer", "X coordinate", default=0),
            ToolParameter("y", "integer", "Y coordinate", default=0),
            ToolParameter("width", "integer", "Crop width", required=True),
            ToolParameter("height", "integer", "Crop height", required=True),
        ], {"requires_approval": False, "sandboxed": True}),

        ("image_filter", image_filter, "Apply filter to image", [
            ToolParameter("input", "string", "Input file", required=True),
            ToolParameter("output", "string", "Output file", required=True),
            ToolParameter("filter", "string", "Filter: grayscale, sepia, invert, blur, sharpen, brightness, contrast, saturate, vignette", default="grayscale"),
            ToolParameter("intensity", "number", "Filter intensity", default=1.0),
        ], {"requires_approval": False, "sandboxed": True}),
    ]

    for name, func, desc, params, extra in tools:
        metadata = ToolMetadata(
            name=name,
            description=desc,
            category="media",
            parameters=params,
            returns={"type": "object"},
            sandboxed=extra.get("sandboxed", True),
            requires_approval=extra.get("requires_approval", False),
            tags=["media", "audio", "video", "image", "ffmpeg"],
        )
        registry.register(name, func, metadata)

    logger.info("Registered media tools")


__all__ = [
    "register_media_tools",
    "MediaProcessor",
]