import os
import time

from spark_auto.chat.rag import DocIndex, split_text, tokenize


def test_tokenize_keeps_codes_and_units():
    words = tokenize("What is the torque for the P0441 purge valve? 25 ft-lb, 5W-30.")
    assert "p0441" in words and "ft-lb" in words and "5w-30" in words and "the" not in words


def test_split_keeps_a_heading_with_its_text_and_breaks_long_text():
    chunks = split_text("# Title\n\n" + "\n\n".join(["word " * 60] * 8), target=900)
    assert len(chunks) > 1 and chunks[0].startswith("# Title\n\nword")
    assert all(len(c) < 2000 for c in chunks)
    assert max(len(c) for c in split_text("x" * 7000, target=900)) <= 1800


def test_search_finds_the_right_passage(settings):
    index = DocIndex(settings.docs_dir)
    top = index.search("oil drain plug torque")[0]
    assert top["file"] == "notes.md" and "25 ft-lb" in top["text"]
    assert "purge valve" in index.search("P0441 purge valve stuck open")[0]["text"].lower()
    assert index.search("zebra hologram") == []
    assert index.search("") == []


def test_folder_is_reread_when_files_change(settings):
    index = DocIndex(settings.docs_dir)
    assert index.search("wiper blade length") == []
    new = settings.docs_dir / "wipers.txt"
    new.write_text("Wiper blade length: 22 inch driver side, 20 inch passenger side.")
    hit = index.search("wiper blade length")
    assert hit and hit[0]["file"] == "wipers.txt"
    new.write_text("Wiper blades were replaced with 24 inch beam blades.")
    os.utime(new, ns=(time.time_ns() + 5_000_000_000,) * 2)
    assert "24 inch" in index.search("wiper blade")[0]["text"]
    new.rename(settings.docs_dir / "wipers.bak")              # not a document type any more
    assert index.search("wiper blade") == []


def test_readme_hidden_files_and_other_types_are_skipped(settings):
    (settings.docs_dir / "README.md").write_text("purge purge purge")
    (settings.docs_dir / ".hidden.txt").write_text("purge purge purge")
    (settings.docs_dir / "photo.jpg").write_bytes(b"\xff\xd8 purge")
    (settings.docs_dir / "sub").mkdir()
    (settings.docs_dir / "sub" / "brakes.txt").write_text("Brake fluid: flush every 3 years.")
    summary = DocIndex(settings.docs_dir).summary()
    assert sorted(summary["files"]) == ["notes.md", os.path.join("sub", "brakes.txt")]


def test_missing_folder_is_just_empty(tmp_path):
    index = DocIndex(tmp_path / "nowhere")
    assert index.search("anything") == [] and index.summary()["chunks"] == 0
