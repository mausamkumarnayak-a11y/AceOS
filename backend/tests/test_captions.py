"""Tests for .srt / .vtt caption extraction and upload (free alternative to YouTube fetching)."""

import pytest

from app.services.extractors.base import ExtractionError
from app.services.extractors.caption_extractor import extract_captions
from tests.test_ingestion_api import _make_test_client

SRT_SAMPLE = """1
00:00:01,000 --> 00:00:04,000
Welcome to the lecture on <i>hash tables</i>.

2
00:00:04,500 --> 00:00:09,000
A hash table maps keys to buckets.
Collisions are handled by chaining.

3
00:00:25,000 --> 00:00:30,000
Open addressing is the other approach.
"""

VTT_SAMPLE = """WEBVTT
Kind: captions
Language: en

NOTE this block is a comment and must be ignored

STYLE
::cue { color: red }

00:01.000 --> 00:04.000 align:start position:0%
Binary search trees keep keys <c.colorE5E5E5>in order</c>.

00:03.500 --> 00:06.000
Binary search trees keep keys in order.

01:00:05.000 --> 01:00:08.000
AVL trees rebalance with rotations &amp; heights.
"""


def test_srt_extraction_strips_numbers_timings_and_markup(tmp_path):
    path = tmp_path / "lecture.srt"
    path.write_text(SRT_SAMPLE, encoding="utf-8")

    result = extract_captions(path, ".srt")
    text = result.segments[0].text

    assert "hash tables" in text and "<i>" not in text
    assert "-->" not in text
    assert "Collisions are handled by chaining." in text
    assert text.startswith("[00:01]")
    # Third cue is >=20s after the first marker, so it starts a new marked line.
    assert "[00:25] Open addressing" in text
    assert result.meta_label == "Captions (SRT), 3 cues"


def test_vtt_extraction_dedupes_repeats_and_skips_notes_and_style(tmp_path):
    path = tmp_path / "talk.vtt"
    path.write_text(VTT_SAMPLE, encoding="utf-8")

    result = extract_captions(path, ".vtt")
    text = result.segments[0].text

    assert text.count("Binary search trees keep keys in order.") == 1
    assert "WEBVTT" not in text and "NOTE" not in text and "::cue" not in text
    assert "AVL trees rebalance with rotations & heights." in text
    # Hour-long timestamps become total minutes.
    assert "[60:05]" in text


def test_empty_or_invalid_caption_files_are_rejected(tmp_path):
    empty = tmp_path / "empty.srt"
    empty.write_text("   \n", encoding="utf-8")
    with pytest.raises(ExtractionError, match="empty"):
        extract_captions(empty, ".srt")

    not_captions = tmp_path / "notes.vtt"
    not_captions.write_text("just some plain text with no cues", encoding="utf-8")
    with pytest.raises(ExtractionError, match="No caption text"):
        extract_captions(not_captions, ".vtt")


def test_caption_upload_end_to_end_and_binary_rejection(tmp_path):
    client, engine, _upload_dir, _ = _make_test_client(tmp_path)
    headers = {"X-Device-Id": "device-captions"}

    with client:
        session_id = client.post(
            "/api/sessions", headers=headers, json={"subject": "Data Structures"}
        ).json()["id"]

        ok = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[
                ("files", ("lecture.srt", SRT_SAMPLE.encode("utf-8"), "application/x-subrip")),
                ("files", ("talk.vtt", VTT_SAMPLE.encode("utf-8"), "text/vtt")),
            ],
        )
        assert ok.status_code == 201
        uploaded = ok.json()["uploaded"]
        assert len(uploaded) == 2
        assert all(doc["chunk_count"] >= 1 for doc in uploaded)
        assert all(doc["kind"] == "note" for doc in uploaded)

        chunks = client.get(
            f"/api/documents/{uploaded[0]['id']}/chunks", headers=headers
        ).json()["chunks"]
        assert any("hash tables" in c["content"] for c in chunks)

        bad = client.post(
            f"/api/sessions/{session_id}/upload",
            headers=headers,
            files=[("files", ("fake.srt", b"\x00\x01\x02binary", "application/octet-stream"))],
        )
        assert bad.status_code >= 400
    engine.dispose()
