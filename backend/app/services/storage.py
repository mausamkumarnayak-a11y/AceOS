"""File validation, sanitization, and controlled local storage service."""

import hashlib
import mimetypes
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings

ALLOWED_EXTENSIONS: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    ".pptx": {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/zip",
        "application/octet-stream",
    },
    ".txt": {"text/plain", "application/octet-stream"},
    ".srt": {"application/x-subrip", "text/srt", "text/plain", "application/octet-stream"},
    ".vtt": {"text/vtt", "text/plain", "application/octet-stream"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".mp3": {"audio/mpeg", "audio/mp3", "application/octet-stream"},
    ".wav": {"audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream"},
    ".m4a": {"audio/mp4", "audio/x-m4a", "audio/m4a", "video/mp4", "application/octet-stream"},
    ".mp4": {"video/mp4", "application/octet-stream"},
    ".mov": {"video/quicktime", "video/mp4", "application/octet-stream"},
}

DANGEROUS_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".sh", ".ps1", ".msi", ".dll", ".com", ".scr",
    ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".jar", ".py", ".php",
    ".rb", ".pl", ".cgi", ".app", ".deb", ".rpm", ".html", ".htm", ".svg",
}


class FileValidationError(Exception):
    """Raised when an uploaded file fails validation or size checks."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class StoredFile:
    original_name: str
    extension: str
    mime_type: str
    storage_path: Path
    relative_ref: str
    size_bytes: int
    sha256_hash: str


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters from an uploaded filename."""
    if not filename:
        raise FileValidationError("Filename is missing.")
    # Reject explicit traversal patterns before normalizing
    if ".." in filename or "\x00" in filename:
        raise FileValidationError("Invalid filename.")

    base = Path(filename.replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", base).strip(" .")
    if not cleaned:
        raise FileValidationError("Invalid filename after sanitization.")
    return cleaned[:200]


def _verify_magic_bytes(extension: str, content: bytes) -> None:
    if len(content) == 0:
        raise FileValidationError("Uploaded file is empty.")

    head = content[:64]

    if extension == ".pdf":
        if not head.lstrip().startswith(b"%PDF-"):
            raise FileValidationError("File content does not match PDF format.")
    elif extension in {".docx", ".pptx"}:
        if not (head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06")):
            raise FileValidationError(f"File content does not match {extension.upper()} archive format.")
    elif extension == ".png":
        if not head.startswith(b"\x89PNG\r\n\x1a\n"):
            raise FileValidationError("File content does not match PNG format.")
    elif extension in {".jpg", ".jpeg"}:
        if not head.startswith(b"\xff\xd8\xff"):
            raise FileValidationError("File content does not match JPEG format.")
    elif extension in {".txt", ".srt", ".vtt"}:
        # Reject binary files disguised as text (check for null bytes outside UTF-16 BOM)
        is_utf16_bom = head.startswith((b"\xff\xfe", b"\xfe\xff"))
        if not is_utf16_bom and b"\x00" in content[:4096]:
            raise FileValidationError(f"Binary content is not allowed in {extension.upper()} files.")
    elif extension == ".wav":
        if not (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"):
            raise FileValidationError("File content does not match WAV format.")
    elif extension == ".mp3":
        is_id3 = head.startswith(b"ID3")
        is_mpeg_sync = len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0
        if not (is_id3 or is_mpeg_sync):
            raise FileValidationError("File content does not match MP3 format.")
    elif extension in {".m4a", ".mp4", ".mov"}:
        # ISO Base Media File Format: ftyp box usually at bytes 4..8, or moov/mdat/wide
        box_tags = (b"ftyp", b"moov", b"mdat", b"wide", b"free")
        if len(head) < 12 or head[4:8] not in box_tags:
            raise FileValidationError(f"File content does not match {extension.upper()} media format.")


def validate_and_store_file(
    *,
    filename: str,
    content: bytes,
    declared_mime: str | None,
    session_id: str,
    settings: Settings,
) -> StoredFile:
    """Validate extension, MIME, size, and magic bytes, then save to controlled storage."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if not ext or ext in DANGEROUS_EXTENSIONS:
        raise FileValidationError(f"Unsupported or disallowed file type: {ext or 'unknown'}")

    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(f"Unsupported file extension: {ext}")

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise FileValidationError(
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
            status_code=413,
        )

    if declared_mime:
        normalized_mime = declared_mime.split(";")[0].strip().lower()
        allowed_mimes = ALLOWED_EXTENSIONS[ext]
        if normalized_mime and normalized_mime not in allowed_mimes:
            raise FileValidationError(
                f"MIME type '{normalized_mime}' does not match extension '{ext}'."
            )

    _verify_magic_bytes(ext, content)

    guessed_mime = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    sha256_hex = hashlib.sha256(content).hexdigest()

    # Controlled storage directory per session, preventing path traversal
    base_dir = Path(settings.upload_dir).resolve()
    safe_session = re.sub(r"[^A-Za-z0-9_-]+", "_", session_id)
    session_dir = (base_dir / safe_session).resolve()
    if not str(session_dir).startswith(str(base_dir)):
        raise FileValidationError("Invalid storage destination.")
    session_dir.mkdir(parents=True, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = (session_dir / unique_name).resolve()
    if not str(dest_path).startswith(str(session_dir)):
        raise FileValidationError("Invalid storage file path.")

    dest_path.write_bytes(content)

    return StoredFile(
        original_name=safe_name,
        extension=ext,
        mime_type=guessed_mime,
        storage_path=dest_path,
        relative_ref=f"{safe_session}/{unique_name}",
        size_bytes=len(content),
        sha256_hash=sha256_hex,
    )


def cleanup_stored_file(storage_path: Path | str | None) -> None:
    """Safely remove a stored file on processing failure."""
    if not storage_path:
        return
    try:
        path = Path(storage_path)
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        pass
