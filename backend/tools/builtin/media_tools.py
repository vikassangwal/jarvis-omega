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

logger = logging.getLogger("vega.tools.media")


# =============================================================================
# MEDIA TOOLS IMPLEMENTATION
# =============================================================================

class MediaProcessor:
    """Media processing utilities."""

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
        """Run ffmpeg command."""
        cmd = [MediaProcessor._get_ffmpeg(), "-y"] + args
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return proc.returncode, stdout.decode(errors="replace"), stderr.decode(errors="replace")
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return -1, "", "Timeout"

    @staticmethod
    async def get_media_info(file_path: str) -> dict:
        """Get media file information using ffprobe."""
        cmd = [
            MediaProcessor._get_ffprobe(),
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            file_path,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode == 0:
            return json.loads(stdout.decode())
        return {"error": stderr.decode()}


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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = [
            "-i", str(input_file),
            "-c:a", "libmp3lame" if format == "mp3" else format,
            "-b:a", bitrate,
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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = ["-i", str(input_file), "-vn", "-c:a", "libmp3lame" if format == "mp3" else format, "-b:a", bitrate]

        if start_time:
            args.extend(["-ss", str(start_time)])
        if duration:
            args.extend(["-t", str(duration)])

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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = ["-i", str(input_file), "-ss", str(start_time), "-c", "copy"]

        if duration:
            args.extend(["-t", str(duration)])
        elif end_time:
            args.extend(["-t", str(end_time - start_time)])

        args.append(str(output_file))

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_merge(params: dict) -> dict:
    """Merge multiple audio files."""
    inputs = params.get("inputs", [])
    output_path = params.get("output", "")
    format = params.get("format", "mp3")

    if not inputs or not output_path:
        return {"success": False, "error": "Inputs and output required"}

    for inp in inputs:
        if not Path(inp).exists():
            return {"success": False, "error": f"Input file not found: {inp}"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        # Create concat file
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            for inp in inputs:
                f.write(f"file '{Path(inp).absolute()}'\n")
            concat_file = f.name

        try:
            args = [
                "-f", "concat", "-safe", "0",
                "-i", concat_file,
                "-c:a", "libmp3lame" if format == "mp3" else format,
                str(output_file),
            ]
            code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

            if code == 0:
                return {"success": True, "output": str(output_file), "size": output_file.stat().st_size}
            return {"success": False, "error": stderr}
        finally:
            os.unlink(concat_file)
    except Exception as e:
        return {"success": False, "error": str(e)}


async def audio_info(params: dict) -> dict:
    """Get audio file information."""
    input_path = params.get("input", "")

    if not input_path:
        return {"success": False, "error": "Input path required"}

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "File not found"}

    info = await MediaProcessor.get_media_info(str(input_file))
    return {"success": True, "info": info}


async def audio_normalize(params: dict) -> dict:
    """Normalize audio volume."""
    input_path = params.get("input", "")
    output_path = params.get("output", "")
    target_level = params.get("target_level", -16)  # LUFS

    if not input_path or not output_path:
        return {"success": False, "error": "Input and output paths required"}

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        # Two-pass normalization
        # First pass: measure
        args1 = [
            "-i", str(input_file),
            "-af", f"loudnorm=I={target_level}:TP=-1.5:LRA=11:print_format=json",
            "-f", "null", "-",
        ]
        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args1)

        if code != 0:
            return {"success": False, "error": stderr}

        # Parse measured values
        import re
        json_match = re.search(r'\{.*\}', stderr)
        if not json_match:
            return {"success": False, "error": "Could not parse loudnorm output"}

        measured = json.loads(json_match.group())

        # Second pass: normalize
        args2 = [
            "-i", str(input_file),
            "-af", f"loudnorm=I={target_level}:TP=-1.5:LRA=11:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:offset={measured['target_offset']}:linear=true:print_format=summary",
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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = [
            "-i", str(input_file),
            "-c:v", video_codec,
            "-crf", str(crf),
            "-preset", preset,
            "-c:a", audio_codec,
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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = ["-i", str(input_file), "-ss", str(start_time), "-c", "copy"]

        if duration:
            args.extend(["-t", str(duration)])
        elif end_time:
            args.extend(["-t", str(end_time - start_time)])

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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    try:
        args = ["-i", str(input_file), "-vf", f"fps={fps}"]

        if scale:
            args[-1] += f",scale={scale}"

        if start_time:
            args.insert(1, str(start_time))
            args.insert(1, "-ss")

        if duration:
            args.extend(["-t", str(duration)])

        args.extend(["-f", "image2", str(output_path / f"frame_%06d.{format}")])

        code, stdout, stderr = await MediaProcessor.run_ffmpeg(args)

        if code == 0:
            frames = list(output_path.glob(f"frame_*.{format}"))
            return {"success": True, "frames": len(frames), "output_dir": str(output_path)}
        return {"success": False, "error": stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_merge(params: dict) -> dict:
    """Merge multiple video files."""
    inputs = params.get("inputs", [])
    output_path = params.get("output", "")
    format = params.get("format", "mp4")

    if not inputs or not output_path:
        return {"success": False, "error": "Inputs and output required"}

    for inp in inputs:
        if not Path(inp).exists():
            return {"success": False, "error": f"Input file not found: {inp}"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            for inp in inputs:
                f.write(f"file '{Path(inp).absolute()}'\n")
            concat_file = f.name

        try:
            args = [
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
            os.unlink(concat_file)
    except Exception as e:
        return {"success": False, "error": str(e)}


async def video_info(params: dict) -> dict:
    """Get video file information."""
    input_path = params.get("input", "")

    if not input_path:
        return {"success": False, "error": "Input path required"}

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "File not found"}

    info = await MediaProcessor.get_media_info(str(input_file))
    return {"success": True, "info": info}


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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        if width and height:
            scale_filter = f"scale={width}:{height}"
        elif width:
            scale_filter = f"scale={width}:-1" if keep_aspect else f"scale={width}:{height}"
        else:
            scale_filter = f"scale=-1:{height}"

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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = ["-i", str(input_file)]

        if format.lower() in ["jpg", "jpeg"]:
            args.extend(["-q:v", str(quality)])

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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        if width and height:
            if keep_aspect:
                scale_filter = f"scale='min({width},iw)':'min({height},ih)':force_original_aspect_ratio=decrease"
            else:
                scale_filter = f"scale={width}:{height}"
        elif width:
            scale_filter = f"scale={width}:-1"
        else:
            scale_filter = f"scale=-1:{height}"

        args = [
            "-i", str(input_file),
            "-vf", scale_filter,
            "-q:v", str(quality),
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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        args = [
            "-i", str(input_file),
            "-vf", f"crop={width}:{height}:{x}:{y}",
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

    input_file = Path(input_path)
    if not input_file.exists():
        return {"success": False, "error": "Input file not found"}

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    filters = {
        "grayscale": "format=gray",
        "sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131",
        "invert": "negate",
        "blur": f"boxblur={int(intensity*5)}",
        "sharpen": f"unsharp=5:5:{intensity}:5:5:0",
        "brightness": f"eq=brightness={intensity-1}",
        "contrast": f"eq=contrast={intensity}",
        "saturate": f"eq=saturation={intensity}",
        "vignette": f"vignette=a={intensity}",
    }

    filter_str = filters.get(filter_name)
    if not filter_str:
        return {"success": False, "error": f"Unknown filter: {filter_name}"}

    try:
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