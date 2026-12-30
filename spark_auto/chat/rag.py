"""The drop folder: put your vehicle's documents in it and the chat can quote them.

Plain keyword search (BM25) written in standard Python: no embedding model, no
vector database, nothing to download. Reads .txt and .md always, and .pdf when
pypdf is installed.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

TEXT_TYPES = {".txt", ".md", ".markdown"}
_WORD = re.compile(r"[a-z0-9][a-z0-9\-/\.]*[a-z0-9]|[a-z0-9]")
_STOP = set("a an and are as at be by for from has have how i in is it its my of on or that the this to was what when where which with you your do does can".split())


def tokenize(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP]


@dataclass
class Chunk:
    file: str
    number: int
    text: str


def split_text(text: str, target: int = 900) -> list[str]:
    """Paragraphs packed into chunks of about `target` characters. A heading stays with what follows it."""
    pieces = []
    for p in (p.strip() for p in re.split(r"\n\s*\n", text)):
        while len(p) > target * 2:  # one huge paragraph (a pasted page, say)
            cut = p.rfind(" ", target, target * 2)
            cut = cut if cut > 0 else target * 2
            pieces.append(p[:cut])
            p = p[cut:].strip()
        if p:
            pieces.append(p)
    chunks, current = [], ""
    for p in pieces:
        lone_heading = current.startswith("#") and "\n" not in current
        if current and len(current) + len(p) + 2 > target and not lone_heading:
            chunks.append(current)
            current = p
        else:
            current = f"{current}\n\n{p}" if current else p
    if current:
        chunks.append(current)
    return chunks


def read_document(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return ""
        return "\n\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8", errors="replace")


class DocIndex:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.chunks: list[Chunk] = []
        self.files: dict[str, int] = {}
        self.skipped: list[str] = []
        self._signature = None
        self._tokens: list[list[str]] = []
        self._df: dict[str, int] = {}
        self._avg_len = 0.0

    def _listing(self) -> list[Path]:
        if not self.folder.is_dir():
            return []
        return sorted(p for p in self.folder.rglob("*") if p.is_file() and not p.name.startswith(".")
                      and p.suffix.lower() in TEXT_TYPES | {".pdf"} and p.name.lower() != "readme.md")

    def refresh(self, force: bool = False) -> bool:
        """Re-read the folder if any file was added, removed or changed. Returns True when it re-read."""
        paths = self._listing()
        signature = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths)
        if signature == self._signature and not force:
            return False
        self.chunks, self.files, self.skipped = [], {}, []
        for path in paths:
            name = str(path.relative_to(self.folder))
            text = read_document(path)
            if not text.strip():
                self.skipped.append(name)
                continue
            pieces = split_text(text)
            self.files[name] = len(pieces)
            self.chunks.extend(Chunk(name, n + 1, piece) for n, piece in enumerate(pieces))
        self._tokens = [tokenize(c.text) for c in self.chunks]
        self._df = {}
        for tokens in self._tokens:
            for word in set(tokens):
                self._df[word] = self._df.get(word, 0) + 1
        self._avg_len = sum(map(len, self._tokens)) / len(self._tokens) if self._tokens else 0.0
        self._signature = signature
        return True

    def search(self, query: str, k: int = 4) -> list[dict]:
        self.refresh()
        words = tokenize(query)
        if not words or not self.chunks:
            return []
        n, k1, b = len(self.chunks), 1.5, 0.75
        scored = []
        for chunk, tokens in zip(self.chunks, self._tokens):
            score = 0.0
            for word in set(words):
                tf = tokens.count(word)
                if not tf:
                    continue
                idf = math.log(1 + (n - self._df[word] + 0.5) / (self._df[word] + 0.5))
                score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(tokens) / self._avg_len))
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda pair: -pair[0])
        return [{"file": c.file, "chunk": c.number, "score": round(s, 3), "text": c.text} for s, c in scored[:k]]

    def summary(self) -> dict:
        self.refresh()
        return {"folder": str(self.folder), "files": self.files, "chunks": len(self.chunks), "skipped": self.skipped}
