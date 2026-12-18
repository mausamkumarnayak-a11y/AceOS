"""Modular audio transcription service preferring CPU faster-whisper."""

from pathlib import Path
import wave

from ...config import Settings
from .base import ExtractedSegment, ExtractionError, ExtractionResult

_MODEL_CACHE: dict[tuple[str, str], object] = {}


def get_whisper_model(model_name: str, compute_type: str):
    """Lazy-load faster-whisper on CPU only when transcription is invoked."""
    cache_key = (model_name, compute_type)
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]

    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ExtractionError(
            "Audio transcription requires optional dependency 'faster-whisper', which is not installed."
        ) from exc

    model = WhisperModel(model_name, device="cpu", compute_type=compute_type)
    _MODEL_CACHE[cache_key] = model
    return model


def _probe_wav_duration_seconds(file_path: Path) -> float | None:
    if file_path.suffix.lower() != ".wav":
        return None
    try:
        with wave.open(str(file_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / float(rate)
    except Exception as exc:
        raise ExtractionError("Corrupted or unreadable WAV audio file.") from exc
    return None


def extract_audio(file_path: Path, settings: Settings) -> ExtractionResult:
    """Transcribe an audio file (MP3, WAV, M4A) using lazy-loaded CPU transcription."""
    duration = _probe_wav_duration_seconds(file_path)
    if duration is not None and duration > settings.max_media_duration_seconds:
        raise ExtractionError(
            f"Audio duration ({int(duration)}s) exceeds limit of {settings.max_media_duration_seconds}s."
        )

    model = get_whisper_model(settings.whisper_model, settings.whisper_compute_type)

    try:
        segments_iter, info = model.transcribe(str(file_path), beam_size=1)
        info_duration = getattr(info, "duration", None) or duration
        if info_duration and info_duration > settings.max_media_duration_seconds:
            raise ExtractionError(
                f"Audio duration ({int(info_duration)}s) exceeds limit of {settings.max_media_duration_seconds}s."
            )

        texts = [getattr(seg, "text", "").strip() for seg in segments_iter]
        transcript = " ".join(t for t in texts if t).strip()
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"Audio transcription failed: {type(exc).__name__}.") from exc

    if not transcript:
        raise ExtractionError("Audio file produced an empty transcript.")

    ext_label = file_path.suffix.lstrip(".").upper() or "AUDIO"
    dur_str = f", {int(info_duration)}s" if info_duration else ""

    return ExtractionResult(
        segments=[
            ExtractedSegment(
                text=transcript,
                page_number=1,
                unit_label="Audio transcript",
            )
        ],
        page_count=1,
        meta_label=f"{ext_label}{dur_str}",
        extraction_status="completed",
        extraction_note=f"Transcribed with CPU faster-whisper ({settings.whisper_model}).",
    )
