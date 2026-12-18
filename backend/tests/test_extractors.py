"""Unit tests for all document, media, URL extractors and intelligent chunker."""

from io import BytesIO
from pathlib import Path
import struct
from types import SimpleNamespace
import wave

from docx import Document as DocxDocument
import httpx
from PIL import Image
from pptx import Presentation
import pytest

from app.config import Settings
from app.services.chunker import chunk_segments
from app.services.extractors.audio_extractor import extract_audio
from app.services.extractors.base import ExtractedSegment, ExtractionError
from app.services.extractors.docx_extractor import extract_docx
from app.services.extractors.image_extractor import extract_image
from app.services.extractors.pdf_extractor import extract_pdf
from app.services.extractors.pptx_extractor import extract_pptx
from app.services.extractors.txt_extractor import extract_txt
from app.services.extractors.url_extractor import extract_url, validate_external_url
from app.services.extractors.video_extractor import extract_video


def _settings(tmp_path: Path, **overrides) -> Settings:
    base = Settings(
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(tmp_path / "uploads"),
        chunk_size=300,
        chunk_overlap=50,
    )
    return base.model_copy(update=overrides)


def build_valid_pdf_bytes(pages_lines: list[str]) -> bytes:
    """Construct a spec-compliant multi-page PDF 1.4 without external writer dependencies."""
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages, 3: Font
    page_ids = [4 + i * 2 for i in range(len(pages_lines))]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(pages_lines)} >>\nendobj\n".encode(
            "ascii"
        )
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for idx, text in enumerate(pages_lines):
        page_id = 4 + idx * 2
        content_id = page_id + 1
        lines = text.split("\n")
        ops = ["BT", "/F1 12 Tf", "50 750 Td", "14 TL"]
        for ln in lines:
            escaped = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({escaped}) Tj T*")
        ops.append("ET")
        stream_str = "\n".join(ops) + "\n"
        stream_bytes = stream_str.encode("latin-1")

        page_obj = (
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\n"
            f"endobj\n"
        ).encode("ascii")
        content_obj = (
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    out = BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return out.getvalue()


def _create_wav(path: Path, duration_seconds: float = 0.2) -> None:
    sample_rate = 8000
    frames = int(sample_rate * duration_seconds)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * frames, *([0] * frames)))


def test_pdf_multipage_extraction_and_corrupt_detection(tmp_path):
    settings = _settings(tmp_path)
    pdf_path = tmp_path / "Paper_2022.pdf"
    pdf_path.write_bytes(
        build_valid_pdf_bytes(
            [
                "Q1. Explain Stack and Queue operations (6 marks).",
                "Q3. Explain AVL rotations with a suitable example (8 marks).",
            ]
        )
    )

    res = extract_pdf(pdf_path, "Paper_2022.pdf", settings)
    assert res.page_count == 2
    assert res.paper_year == 2022
    assert len(res.segments) == 2
    assert res.segments[0].page_number == 1
    assert "Stack" in res.segments[0].text
    assert res.segments[1].page_number == 2
    assert "AVL rotations" in res.segments[1].text

    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nnot-valid-pdf-objects")
    with pytest.raises(ExtractionError):
        extract_pdf(bad_pdf, "corrupt.pdf", settings)


def test_docx_extraction_preserves_paragraphs_and_tables(tmp_path):
    docx_path = tmp_path / "notes.docx"
    doc = DocxDocument()
    doc.add_heading("Unit 3: Trees", level=1)
    doc.add_paragraph("AVL trees maintain height balance factor within [-1, 1].")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Operation"
    table.cell(0, 1).text = "Complexity"
    table.cell(1, 0).text = "Search"
    table.cell(1, 1).text = "O(log n)"
    doc.save(str(docx_path))

    res = extract_docx(docx_path)
    assert res.extraction_status == "completed"
    assert "Unit 3: Trees" in res.segments[0].text
    assert "AVL trees maintain height balance factor" in res.segments[0].text
    assert "Operation | Complexity" in res.segments[0].text
    assert "Search | O(log n)" in res.segments[0].text


def test_pptx_extraction_preserves_slide_numbers_and_notes(tmp_path):
    pptx_path = tmp_path / "slides.pptx"
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Binary Search Trees"
    s1.placeholders[1].text = "Left subtree < root < right subtree."
    s1.notes_slide.notes_text_frame.text = "Mention worst-case O(n) chain."

    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "AVL Rotations"
    s2.placeholders[1].text = "LL, RR, LR, RL rotations."
    prs.save(str(pptx_path))

    res = extract_pptx(pptx_path)
    assert res.page_count == 2
    assert len(res.segments) == 2
    assert res.segments[0].page_number == 1
    assert "Slide 1: Binary Search Trees" in res.segments[0].text
    assert "Notes: Mention worst-case O(n) chain." in res.segments[0].text
    assert res.segments[1].page_number == 2
    assert "LL, RR, LR, RL rotations." in res.segments[1].text


def test_txt_extraction_encodings_and_empty_rejection(tmp_path):
    utf16_file = tmp_path / "utf16.txt"
    utf16_file.write_bytes("Hashing resolves collisions via chaining.".encode("utf-16"))
    res = extract_txt(utf16_file)
    assert "Hashing resolves collisions" in res.segments[0].text

    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("   \n\t ", encoding="utf-8")
    with pytest.raises(ExtractionError):
        extract_txt(empty_file)


def test_image_ocr_graceful_and_mocked(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    img_path = tmp_path / "diagram.png"
    Image.new("RGB", (120, 60), color=(250, 246, 238)).save(str(img_path))

    # Graceful behavior when OCR is disabled or missing
    disabled_settings = _settings(tmp_path, ocr_enabled=False)
    res_no_ocr = extract_image(img_path, disabled_settings)
    assert res_no_ocr.extraction_status == "partial"
    assert res_no_ocr.page_count == 1
    assert res_no_ocr.segments == []

    # Mocked OCR extraction
    monkeypatch.setattr(
        "app.services.extractors.image_extractor.ocr_pil_image",
        lambda _img, _cfg: ("AVL Left Rotation Diagram", None),
    )
    res_ocr = extract_image(img_path, settings)
    assert res_ocr.extraction_status == "completed"
    assert res_ocr.segments[0].is_ocr is True
    assert "AVL Left Rotation Diagram" in res_ocr.segments[0].text


def test_audio_transcription_mocked_and_duration_guard(tmp_path, monkeypatch):
    wav_path = tmp_path / "lecture.wav"
    _create_wav(wav_path, duration_seconds=0.3)

    # Duration limit exceeded
    short_limit = _settings(tmp_path, max_media_duration_seconds=0)
    with pytest.raises(ExtractionError, match="exceeds limit"):
        extract_audio(wav_path, short_limit)

    # Mocked WhisperModel
    class FakeModel:
        def transcribe(self, _path, beam_size=1):
            segs = [
                SimpleNamespace(text="Today we cover"),
                SimpleNamespace(text="Dijkstra shortest path."),
            ]
            info = SimpleNamespace(duration=12.4)
            return segs, info

    monkeypatch.setattr(
        "app.services.extractors.audio_extractor.get_whisper_model",
        lambda _m, _c: FakeModel(),
    )
    res = extract_audio(wav_path, _settings(tmp_path))
    assert res.extraction_status == "completed"
    assert "Dijkstra shortest path" in res.segments[0].text


def test_video_extraction_mocked_ffmpeg_and_cleanup(tmp_path, monkeypatch):
    mp4_path = tmp_path / "class_recording.mp4"
    mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
    settings = _settings(tmp_path)

    # Missing FFmpeg returns clear controlled error
    monkeypatch.setattr(
        "app.services.extractors.video_extractor.resolve_ffmpeg_binary",
        lambda _s: None,
    )
    with pytest.raises(ExtractionError, match="FFmpeg"):
        extract_video(mp4_path, settings)

    # Mock FFmpeg + audio extraction
    created_temp_wavs: list[Path] = []
    monkeypatch.setattr(
        "app.services.extractors.video_extractor.resolve_ffmpeg_binary",
        lambda _s: "ffmpeg",
    )

    def fake_subprocess_run(cmd, **_kwargs):
        out_wav = Path(cmd[-1])
        created_temp_wavs.append(out_wav)
        _create_wav(out_wav, duration_seconds=0.2)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("app.services.extractors.video_extractor.subprocess.run", fake_subprocess_run)
    monkeypatch.setattr(
        "app.services.extractors.video_extractor.extract_audio",
        lambda _wav, _cfg: _settings(tmp_path)
        and __import__("app.services.extractors.base", fromlist=["ExtractionResult"]).ExtractionResult(
            segments=[ExtractedSegment(text="Graph BFS complexity is O(V + E).", page_number=1)],
            page_count=1,
            meta_label="WAV, 5s",
        ),
    )

    res = extract_video(mp4_path, settings)
    assert "Graph BFS complexity" in res.segments[0].text
    assert res.segments[0].unit_label == "Video transcript"
    # Temp WAV must be cleaned up
    assert len(created_temp_wavs) == 1
    assert not created_temp_wavs[0].exists()


def test_url_extraction_and_ssrf_protection(tmp_path, monkeypatch):
    settings = _settings(tmp_path)

    # SSRF blocking
    for unsafe_url in [
        "file:///etc/passwd",
        "ftp://example.com/data",
        "http://localhost:8000/health",
        "http://127.0.0.1:8000/health",
        "http://10.0.0.5/admin",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
    ]:
        with pytest.raises(ExtractionError):
            validate_external_url(unsafe_url)

    # Mock public DNS resolution for example.org
    monkeypatch.setattr(
        "app.services.extractors.url_extractor.socket.getaddrinfo",
        lambda host, port, type=None: [
            (2, 1, 6, "", ("93.184.216.34", port))
        ]
        if host == "example.org"
        else [(2, 1, 6, "", ("127.0.0.1", port))],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://example.org/avl":
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=(
                    "<html><head><title>AVL Tree Guide</title></head>"
                    "<body><nav>Skip menu</nav><main><h1>AVL Trees</h1>"
                    "<p>An AVL tree is a self-balancing binary search tree.</p>"
                    "</main><script>alert(1)</script></body></html>"
                ),
            )
        if str(request.url) == "https://example.org/redirect-local":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    res = extract_url("https://example.org/avl", settings, http_client=client)
    assert res.title == "AVL Tree Guide"
    assert "self-balancing binary search tree" in res.segments[0].text
    assert "Skip menu" not in res.segments[0].text
    assert "alert(1)" not in res.segments[0].text

    # Redirect to private/loopback IP must be blocked
    with pytest.raises(ExtractionError):
        extract_url("https://example.org/redirect-local", settings, http_client=client)


def test_youtube_url_oembed_and_transcript_fallback(monkeypatch, tmp_path: Path) -> None:
    import app.services.extractors.url_extractor as url_mod

    settings = _settings(tmp_path)
    monkeypatch.setattr(
        "app.services.extractors.url_extractor.socket.getaddrinfo",
        lambda host, port, type=None: [(2, 1, 6, "", ("142.250.190.78", port))],
    )

    def yt_handler(request: httpx.Request) -> httpx.Response:
        if "youtube.com/oembed" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "title": "Python Full Course for Beginners",
                    "author_name": "CodeWithHarry",
                },
                headers={"content-type": "application/json"},
            )
        return httpx.Response(429, text="Too Many Requests")

    client = httpx.Client(transport=httpx.MockTransport(yt_handler), follow_redirects=False)

    # 1. With transcript available
    monkeypatch.setattr(
        url_mod,
        "_fetch_youtube_transcript_text",
        lambda video_id, max_chars=25000: (
            "[00:00] Welcome to Python programming.\n"
            "[00:15] Variables, data types, and control flow.",
            "en",
        ),
    )
    res_full = extract_url(
        "https://youtu.be/UrsmFxElp5k?si=9x7hnsI0TwrBM91h",
        settings,
        http_client=client,
    )
    assert "Python Full Course for Beginners" in res_full.title
    assert res_full.extraction_status == "completed"
    assert "CodeWithHarry" in res_full.segments[0].text
    assert "Variables, data types" in res_full.segments[0].text

    # 2. Without transcript (fallback to oEmbed metadata, never failing with HTTP 429)
    monkeypatch.setattr(
        url_mod,
        "_fetch_youtube_transcript_text",
        lambda video_id, max_chars=25000: ("", None),
    )
    res_partial = extract_url(
        "https://www.youtube.com/watch?v=UrsmFxElp5k",
        settings,
        http_client=client,
    )
    assert "Python Full Course for Beginners" in res_partial.title
    assert res_partial.extraction_status == "partial"
    assert res_partial.extraction_note is not None
    assert "captions" in res_partial.extraction_note.lower() or "transcript" in res_partial.extraction_note.lower()
    assert "CodeWithHarry" in res_partial.segments[0].text


def test_chunker_preserves_metadata_order_and_question_marks():
    segments = [
        ExtractedSegment(
            text=(
                "Q3. Explain AVL rotations with a suitable example (8 marks).\n\n"
                "Left and right rotations restore balance factor after insertions. "
                "Double rotations handle LR and RL cases efficiently."
            ),
            page_number=3,
            unit_label="Page 3",
        ),
        ExtractedSegment(
            text="Q4. Compare BFS and DFS with complexity (10 marks).",
            page_number=4,
            unit_label="Page 4",
        ),
    ]
    chunks = chunk_segments(
        segments=segments,
        kind="paper",
        title="Paper_2022.pdf",
        paper_year=2022,
        chunk_size=140,
        chunk_overlap=30,
    )
    assert len(chunks) >= 3
    assert chunks[0].chunk_code == "P2022-p3-c1"
    assert chunks[0].page_number == 3
    assert chunks[0].question_number == "Q3"
    assert chunks[0].marks == 8
    assert chunks[0].chunk_order == 1
    assert chunks[-1].page_number == 4
    assert chunks[-1].question_number == "Q4"
    assert chunks[-1].marks == 10
    assert [c.chunk_order for c in chunks] == list(range(1, len(chunks) + 1))
