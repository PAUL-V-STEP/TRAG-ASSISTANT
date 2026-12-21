from __future__ import annotations

import hashlib

from assistant_api.indexing import (
    base_chunk_id,
    canonical_json,
    canonical_source_bytes,
    chunk_canonical_text,
    compute_index_version,
    index_components,
)
from assistant_api.kb import kb_version_for
from assistant_api.settings import load_settings


def paragraph(letter: str, length: int) -> str:
    return (letter * (length - 1)) + "."


def test_canonical_source_normalizes_only_newlines_and_nfc(tmp_path):
    raw = "é\r\nСтрока\tс табом\rСледующая".encode("utf-8")
    canonical = canonical_source_bytes(raw)
    assert canonical == "é\nСтрока\tс табом\nСледующая"
    path = tmp_path / "manual.txt"
    path.write_bytes(raw)
    assert kb_version_for(path) == hashlib.sha256(raw).hexdigest()[:12]
    path.write_bytes(raw.replace(b"\r\n", b"\n"))
    assert kb_version_for(path) != hashlib.sha256(raw).hexdigest()[:12]


def test_chunk_id_is_stable_and_offsets_point_to_canonical_source():
    source = paragraph("а", 180) + "\n\n" + paragraph("б", 350)
    chunks = chunk_canonical_text(
        source,
        source_path="docs/manual.txt",
        chunk_size=400,
        overlap=70,
    )
    assert len(chunks) == 2
    repeated = chunk_canonical_text(
        source,
        source_path="docs/manual.txt",
        chunk_size=400,
        overlap=70,
    )
    assert [chunk.chunk_id for chunk in chunks] == [
        chunk.chunk_id for chunk in repeated
    ]
    for chunk in chunks:
        assert chunk.text == source[chunk.char_start:chunk.char_end]
        assert chunk.text_sha256 == hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
        assert len(chunk.chunk_id) == 16


def test_chunk_id_does_not_change_only_because_offsets_shift():
    first = paragraph("а", 180)
    second = paragraph("б", 350)
    original = first + "\n\n" + second
    shifted_source = "Префикс. " + original
    original_chunks = chunk_canonical_text(
        original,
        source_path="manual.txt",
        chunk_size=400,
        overlap=70,
    )
    shifted_chunks = chunk_canonical_text(
        shifted_source,
        source_path="manual.txt",
        chunk_size=400,
        overlap=70,
    )
    assert original_chunks[-1].chunk_id == shifted_chunks[-1].chunk_id
    assert shifted_chunks[-1].char_start > original_chunks[-1].char_start


def test_chunk_id_changes_with_text_and_source_path():
    source = paragraph("а", 100)
    original = chunk_canonical_text(
        source,
        source_path="manual.txt",
        chunk_size=120,
        overlap=0,
    )[0]
    changed = chunk_canonical_text(
        source + " Изменение.",
        source_path="manual.txt",
        chunk_size=120,
        overlap=0,
    )[0]
    other_path = chunk_canonical_text(
        source,
        source_path="other.txt",
        chunk_size=120,
        overlap=0,
    )[0]
    assert original.chunk_id != changed.chunk_id
    assert original.chunk_id != other_path.chunk_id


def test_duplicate_normalized_chunks_get_ordered_suffixes():
    text = paragraph("ж", 100)
    first = text[:50] + " " + text[50:]
    second = text[:50] + " \t" + text[50:]
    source = first + "\n\n" + second
    chunks = chunk_canonical_text(
        source,
        source_path="manual.txt",
        chunk_size=120,
        overlap=0,
    )
    assert len(chunks) == 2
    assert chunks[0].chunk_id == base_chunk_id("manual.txt", first)
    assert chunks[1].chunk_id == chunks[0].chunk_id + "-2"
    assert chunks[0].text_sha256 != chunks[1].text_sha256


def test_index_version_changes_for_every_component():
    settings = load_settings()
    base = index_components(settings, "kb-one")
    base_version = compute_index_version(base)
    changes = {
        "kb_version": "kb-two",
        "provider": "other",
        "embedding_model_canonical": "other-embedding",
        "embedding_dimensions": 1024,
        "CHUNKER_VERSION": "1",
        "chunk_size": 600,
        "overlap": 50,
        "section_context_prefix": "",
        "REF_EXTRACT_VERSION": 2,
    }
    for key, value in changes.items():
        changed = {**base, key: value}
        assert compute_index_version(changed) != base_version, key


def test_index_version_uses_canonical_json_regardless_of_input_order():
    settings = load_settings()
    components = index_components(settings, "kb")
    reversed_components = dict(reversed(list(components.items())))
    assert compute_index_version(components) == compute_index_version(reversed_components)
    assert canonical_json({"текст": "é"}) == '{"текст":"é"}'
    assert len(compute_index_version(components)) == 12
