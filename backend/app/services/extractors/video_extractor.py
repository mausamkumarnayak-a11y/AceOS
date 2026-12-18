"""Video processing service extracting audio via FFmpeg and delegating transcription."""

from pathlib import Path
import shutil
import subprocess
import tempfile

from ...config import Settings
from .audio_extractor import extract_audio
from .base import ExtractionError, ExtractionResult


def resolve_ffmpeg_binary(settings: Settings) -> str | None:
    """Locate configured FFmpeg executable or discover it on PATH."""
    if settings.ffmpeg_path:
        candidate = Path(settings.ffmpeg_path)
        if candidate.exists() and candidate.is_file():
            return str(candidate)
        return None
    return shutil.which("ffmpeg")


def extract_video(file_path: Path, settings: Settings) -> ExtractionResult:
    """Extract audio from MP4/MOV via FFmpeg and transcribe with the audio service."""
    ffmpeg_bin = resolve_ffmpeg_binary(settings)
    if not ffmpeg_bin:
        raise ExtractionError(
            "Video processing requires FFmpeg, which is not installed or configured on this server."
        )

    temp_wav_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            temp_wav_path = Path(tmp.name)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(file_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-t",
            str(settings.max_media_duration_seconds),
            str(temp_wav_path),
        ]

        try:
            subprocess.run(
                cmd,
                capture_output=True,
                check=True,
                timeout=120,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ExtractionError("Video audio extraction timed out.") from exc
        except subprocess.CalledProcessError as exc:
            raise ExtractionError("FFmpeg failed to extract audio from video file.") from exc

        audio_result = extract_audio(temp_wav_path, settings)
        ext_label = file_path.suffix.lstrip(".").upper() or "VIDEO"
        audio_result.meta_label = audio_result.meta_label.replace("WAV", ext_label, 1)
        if audio_result.segments:
            audio_result.segments[0].unit_label = "Video transcript"
        return audio_result
    finally:
        if temp_wav_path and temp_wav_path.exists():
            try:
                temp_wav_path.unlink()
            except OSError:
                pass
