"""Integration tests for Phase 2B session, upload, URL, chunk retrieval, and security endpoints."""

from io import BytesIO
from pathlib import Path
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

from app.config import Settings, get_settings
from app.db import Base, create_db_engine, get_db, init_db
from app.main import create_app
from app.models import Document, DocumentChunk
from tests.test_extractors import build_valid_pdf_bytes
from sqlalchemy.orm import sessionmaker


def _make_test_client(tmp_path: Path, max_upload_size_mb: int = 25):
    db_file = tmp_path / "integration.db"
    upload_dir = tmp_path / "uploads"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    test_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        upload_dir=str(upload_dir),
        max_upload_size_mb=max_upload_size_mb,
        ocr_enabled=False,
    )

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    return TestClient(app), engine, upload_dir, TestingSessionLocal


def test_session_ownership_and_device_validation(tmp_path):
    client, engine, _upload_dir, _ = _make_test_client(tmp_path)
    with client:
        # Missing X-Device-Id rejected
        no_hdr = client.post("/api/sessions", json={"subject": "Data Structures"})
        assert no_hdr.status_code == 400

        # Create session with device A
        create_res = client.post(
            "/api/sessions",
            headers={"X-Device-Id": "device-a"},
            json={
                "subject": "Data Structures",
                "examDate": "2026-12-30",
                "daysToExam": 12,
                "studyHoursPerDay": 4,
                "selectedOutputs": ["cited_report", "study_plan"],
            },
        )
        assert create_res.status_code == 201
        session_id = create_res.json()["id"]

        # Owner can fetch session
        ok_res = client.get(
            f"/api/sessions/{session_id}",
            headers={"X-Device-Id": "device-a"},
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["subject"] == "Data Structures"

        # Different device receives 403
        forbidden_res = client.get(
            f"/api/sessions/{session_id}",
            headers={"X-Device-Id": "device-b"},
        )
        assert forbidden_res.status_code == 403
    engine.dispose()


def test_multiformat_upload_retrieval_and_metadata_preservation(tmp_path):
    client, engine, upload_dir, SessionLocal = _make_test_client(tmp_path)
    headers = {"X-Device-Id": "device-1"}

    with client:
        sess_res = client.post(
            "/api/sessions",
            headers=headers,
            json={"subject": "Data Structures"},
        )
        session_id = sess_res.json()["id"]

        # Build valid PDF, DOCX, PPTX, TXT, PNG
        pdf_bytes = build_valid_pdf_bytes(
            [
                "Unit 1: Arrays and Linked Lists.",
                "Q3. Explain AVL rotations with a suitable example (8 marks).",
            ]
        )

        docx_buf = BytesIO()
        d = DocxDocument()
        d.add_paragraph("Graphs BFS and DFS comparison notes.")
        d.save(docx_buf)

        pptx_buf = BytesIO()
        prs = Presentation()
        s1 = prs.slides.add_slide(prs.slide_layouts[1])
        s1.shapes.title.text = "Sorting Algorithms"
        s1.placeholders[1].text = "Quicksort average complexity is O(n log n)."
        prs.save(pptx_buf)

        img_buf = BytesIO()
        Image.new("RGB", (64, 64), color=(240, 217, 207)).save(img_buf, format="PNG")

        upload_res = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[
                ("files", ("Paper_2022.pdf", pdf_bytes, "application/pdf")),
                (
                    "files",
                    (
                        "Graph_Notes.docx",
                        docx_buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ),
                ),
                (
                    "files",
                    (
                        "Sorting_Slides.pptx",
                        pptx_buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    ),
                ),
                ("files", ("hashing.txt", b"Hash collision chaining uses linked lists.", "text/plain")),
                ("files", ("tree_diagram.png", img_buf.getvalue(), "image/png")),
            ],
        )
        assert upload_res.status_code == 201
        uploaded = upload_res.json()["uploaded"]
        assert len(uploaded) == 5

        pdf_doc = uploaded[0]
        assert pdf_doc["paper_year"] == 2022
        assert pdf_doc["page_count"] == 2
        assert pdf_doc["chunk_count"] >= 2
        # Never expose internal filesystem path
        assert "storage_ref" not in pdf_doc

        # Retrieve chunks via /api/documents/{id}/chunks
        chunks_res = client.get(
            f"/api/documents/{pdf_doc['id']}/chunks",
            headers=headers,
        )
        assert chunks_res.status_code == 200
        chunks = chunks_res.json()["chunks"]
        assert chunks[0]["page_number"] == 1
        assert chunks[1]["page_number"] == 2
        assert chunks[1]["question_number"] == "Q3"
        assert chunks[1]["marks"] == 8
        assert chunks[1]["chunk_code"] == "P2022-p2-c1"

        # Retrieve via /api/sources/{id} (frontend api.getSource contract)
        src_res = client.get(f"/api/sources/{pdf_doc['id']}", headers=headers)
        assert src_res.status_code == 200
        assert src_res.json()["document"]["id"] == pdf_doc["id"]

        # Retrieve all sources for session
        list_res = client.get(f"/api/sessions/{session_id}/sources", headers=headers)
        assert list_res.status_code == 200
        assert list_res.json()["total"] == 5

        # Cross-device access to document metadata/chunks is blocked
        forbidden_doc = client.get(
            f"/api/documents/{pdf_doc['id']}",
            headers={"X-Device-Id": "other-device"},
        )
        assert forbidden_doc.status_code == 403

        # Delete source cleans up DB + stored file
        del_res = client.delete(
            f"/api/sessions/{session_id}/sources/{pdf_doc['id']}",
            headers=headers,
        )
        assert del_res.status_code == 204
        with SessionLocal() as db:
            assert db.get(Document, pdf_doc["id"]) is None
            assert db.query(DocumentChunk).filter(DocumentChunk.document_id == pdf_doc["id"]).count() == 0

    engine.dispose()


def test_validation_rejects_unsafe_files_oversize_and_cleans_up_failures(tmp_path):
    client, engine, upload_dir, SessionLocal = _make_test_client(tmp_path, max_upload_size_mb=1)
    headers = {"X-Device-Id": "device-sec"}

    with client:
        sess_res = client.post("/api/sessions", headers=headers, json={"subject": "OS"})
        session_id = sess_res.json()["id"]

        # Disallowed executable extension
        exe_res = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("payload.exe", b"MZ\x90\x00", "application/octet-stream"))],
        )
        assert exe_res.status_code == 400

        # Path traversal filename rejected
        trav_res = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("../../evil.txt", b"hello", "text/plain"))],
        )
        assert trav_res.status_code == 400

        # Oversize file (>1 MB) rejected with 413
        big_bytes = b"a" * (1024 * 1024 + 100)
        big_res = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("huge.txt", big_bytes, "text/plain"))],
        )
        assert big_res.status_code == 413

        # Corrupted PDF fails extraction AND removes stored file from disk
        bad_pdf_res = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("broken.pdf", b"%PDF-1.4\nbroken", "application/pdf"))],
        )
        assert bad_pdf_res.status_code == 422

        # Verify no orphan files remain in session upload directory
        session_upload_dir = upload_dir / session_id
        remaining_files = list(session_upload_dir.glob("*")) if session_upload_dir.exists() else []
        assert remaining_files == []

        with SessionLocal() as db:
            assert db.query(Document).filter(Document.session_id == session_id).count() == 0

        # Duplicate file detection (409)
        ok_txt = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("notes.txt", b"Deadlock prevention uses ordering.", "text/plain"))],
        )
        assert ok_txt.status_code == 201
        dup_txt = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("notes_copy.txt", b"Deadlock prevention uses ordering.", "text/plain"))],
        )
        assert dup_txt.status_code == 409

    engine.dispose()


def test_url_ingestion_route_and_ssrf_blocking(tmp_path, monkeypatch):
    client, engine, _upload_dir, _ = _make_test_client(tmp_path)
    headers = {"X-Device-Id": "device-url"}

    with client:
        sess_res = client.post("/api/sessions", headers=headers, json={"subject": "Algorithms"})
        session_id = sess_res.json()["id"]

        # Unsafe URLs blocked cleanly
        bad_url = client.post(
            f"/api/sessions/{session_id}/urls",
            headers=headers,
            json={"url": "http://127.0.0.1:8000/health"},
        )
        assert bad_url.status_code == 400

        file_url = client.post(
            f"/api/sessions/{session_id}/urls",
            headers=headers,
            json={"url": "file:///C:/Windows/System32/drivers/etc/hosts"},
        )
        assert file_url.status_code == 400

        # Mock URL extractor for valid webpage persistence test
        from app.services.extractors.base import ExtractedSegment, ExtractionResult

        monkeypatch.setattr(
            "app.services.ingestion.extract_url",
            lambda _url, _cfg, http_client=None: ExtractionResult(
                segments=[
                    ExtractedSegment(
                        text="Dijkstra's algorithm finds shortest paths in weighted graphs.",
                        page_number=1,
                        unit_label="Web page",
                    )
                ],
                page_count=1,
                meta_label="Website link",
                title="Dijkstra's algorithm - Wikipedia",
            ),
        )

        ok_url = client.post(
            f"/api/sessions/{session_id}/urls",
            headers=headers,
            json={"url": "https://en.wikipedia.org/wiki/Dijkstra%27s_algorithm"},
        )
        assert ok_url.status_code == 201
        doc = ok_url.json()
        assert doc["kind"] == "web"
        assert doc["title"] == "Dijkstra's algorithm - Wikipedia"
        assert doc["chunk_count"] >= 1

        chunks = client.get(f"/api/documents/{doc['id']}/chunks", headers=headers).json()["chunks"]
        assert "Dijkstra's algorithm finds shortest paths" in chunks[0]["content"]

    engine.dispose()
