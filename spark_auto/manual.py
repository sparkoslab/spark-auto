"""Your repair manual, searchable. Reads .pdf, .md and .txt files from the car's folder, page by page, and finds the pages that fit a question.

Plain keyword search (BM25): no model, no database, nothing to download. PDFs need the pypdf package, which start.sh installs.
A big manual takes a few minutes the first time. It is read in the background and kept in my_data/, so the next start is quick.
"""
import json
import math
import re
import threading
from collections import Counter
from pathlib import Path

TEXT, MAX_CHUNK, VERSION = (".md", ".markdown", ".txt"), 1300, 2
WORD = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
STOP = set("a an and are as at be been but by can could do does for from get had has have how i if in into is it its just me my need of off on or should so than that the their then there these this to up was we what when where which while will with would you your car truck vehicle please tell".split())
SAME = {"brakes": "brake", "pads": "pad", "bolts": "bolt", "nuts": "nut", "plugs": "plug", "hoses": "hose", "filters": "filter", "belts": "belt", "tires": "tire", "wheels": "wheel", "torques": "torque", "tighten": "torque", "tightening": "torque", "tight": "torque",
        "replacing": "replace", "replacement": "replace", "removal": "remove", "removing": "remove", "installation": "install", "installing": "install", "changing": "replace", "change": "replace", "coils": "coil", "sensors": "sensor", "valves": "valve"}
TIGHT = re.compile(r"\d\s*(?:ft|foot|in|inch)[\s.\-·*]*(?:lbs?|pounds?)\b|\d\s*n[\s.·*\-]?m\b|\d\s*kgf", re.I)


def tokens(text):
    out = []
    for w in WORD.findall(text.lower()):
        for x in [w] + (re.split(r"[.\-/]", w) if re.search(r"[a-z].*[\-/]|[\-/].*[a-z]", w) else []):
            if x and x not in STOP:
                out.append(SAME.get(x, x))
    return out


def split(text):
    """A page cut into pieces at blank lines. A heading stays with what follows it."""
    bits = []
    for p in (p.strip() for p in re.split(r"\n\s*\n", text)):
        while len(p) > MAX_CHUNK * 1.5:
            cut = max(p.rfind("\n", MAX_CHUNK // 2, MAX_CHUNK), p.rfind(". ", MAX_CHUNK // 2, MAX_CHUNK) + 1)
            cut = cut if cut > 0 else MAX_CHUNK
            bits.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            bits.append(p)
    out, now = [], ""
    for b in bits:
        fresh = b.startswith("#") and now and not re.fullmatch(r"#[^\n]*", now)      # a new heading starts a new piece
        if now and (fresh or len(now) + len(b) > MAX_CHUNK) and not re.fullmatch(r"#[^\n]*", now):
            out.append(now)
            now = b
        else:
            now = now + "\n\n" + b if now else b
    return out + [now] if now else out


def pdf_reader(path):
    from pypdf import PdfReader
    r = PdfReader(str(path))
    if r.is_encrypted:
        r.decrypt("")
    return r


class Manual:
    def __init__(self, folder, cache):
        self.folder, self.cache, self.lock = Path(folder), Path(cache), threading.Lock()
        self.files, self.chunks, self.sign, self.busy, self.df, self.avg = {}, [], None, None, Counter(), 1

    def listing(self):
        ok = TEXT + (".pdf",)
        return sorted(p for p in self.folder.rglob("*") if p.is_file() and p.suffix.lower() in ok and not any(x.startswith(".") for x in p.relative_to(self.folder).parts)
                      and p.name.lower() not in ("readme.md", "license.txt", "license.md")) if self.folder.is_dir() else []

    def signature(self):
        try:
            import pypdf  # noqa: F401
            pdf = 1
        except ImportError:
            pdf = 0
        return [VERSION, pdf] + [[str(p.relative_to(self.folder)), p.stat().st_mtime_ns, p.stat().st_size] for p in self.listing()]

    def refresh(self, wait=False):
        """Reads the folder again if anything in it changed. Runs in the background. wait: True for as long as it takes, or a number of seconds."""
        sign = self.signature()
        with self.lock:
            if sign == self.sign or (self.busy and self.busy["sign"] == sign):
                job = None
            else:
                self.busy = job = dict(sign=sign, file="", page=0, pages=0)
        if job:
            t = threading.Thread(target=self._read, args=(job,), daemon=True)
            t.start()
            if wait:
                t.join(None if wait is True else wait)

    def _read(self, job):
        try:
            kept = json.loads(self.cache.read_text(encoding="utf-8"))
            if kept["sign"] == job["sign"]:
                return self._take(job, kept["files"], [tuple(c) for c in kept["chunks"]])
        except (OSError, ValueError, KeyError):
            pass
        files, chunks = {}, []
        for path in self.listing():
            name = str(path.relative_to(self.folder)).replace("\\", "/")
            job.update(file=name, page=0, pages=0)
            info = files[name] = dict(pages=0, pieces=0, problem="")
            try:
                if path.suffix.lower() == ".pdf":
                    r = pdf_reader(path)
                    job["pages"] = len(r.pages)
                    for n, page in enumerate(r.pages, 1):
                        if self.busy is not job:           # the folder changed again: a newer read has taken over
                            return
                        job["page"] = n
                        try:
                            text = page.extract_text() or ""
                        except Exception:                  # one broken page shouldn't cost the whole manual
                            text = ""
                        got = split(text.replace("\x00", ""))
                        chunks += [(name, n, c) for c in got]
                        info["pieces"] += len(got)
                    info["pages"] = len(r.pages)
                    if info["pages"] and not info["pieces"]:
                        info["problem"] = "These pages are pictures with no text in them (a scan). Run the PDF through a text-recognition (OCR) tool first."
                else:
                    got = split(path.read_text(encoding="utf-8", errors="replace"))
                    chunks += [(name, 0, c) for c in got]
                    info["pieces"] = len(got)
                    info["problem"] = "" if got else "This file is empty."
            except ImportError:
                info["problem"] = "PDF reading needs one extra package: pip install pypdf, then start again."
            except Exception as e:
                info["problem"] = "Couldn't read this file: %s" % (str(e)[:120] or type(e).__name__)
        try:
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            self.cache.write_text(json.dumps(dict(sign=job["sign"], files=files, chunks=chunks), ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass                                           # no cache only means the next start reads it again
        self._take(job, files, chunks)

    def _take(self, job, files, chunks):
        rows = [(f, n, t, Counter(tokens(t))) for f, n, t in chunks]
        df = Counter(w for *_, c in rows for w in c)
        with self.lock:
            if self.busy is not job:
                return
            self.files, self.chunks, self.df, self.sign, self.busy = files, rows, df, job["sign"], None
            self.avg = sum(sum(c.values()) for *_, c in rows) / len(rows) if rows else 1

    def search(self, q, n=4, torque=False):
        want, N = set(tokens(q)), len(self.chunks)
        if not want or not N:
            return []
        idf = {w: math.log(1 + (N - self.df[w] + .5) / (self.df[w] + .5)) for w in want if self.df[w]}
        out = []
        for f, page, text, c in self.chunks:
            size = sum(c.values())
            s = sum(idf[w] * c[w] * 2.4 / (c[w] + 1.4 * (.3 + .7 * size / self.avg)) for w in idf if w in c)
            if not s:
                continue
            head = set(tokens(text.split("\n", 1)[0]))
            s += .6 * sum(idf[w] for w in idf if w in head)
            s *= 1.5 if torque and TIGHT.search(text) else 1
            out.append((s, f, page, text))
        out.sort(key=lambda r: -r[0])
        return [dict(file=f, page=p, text=t, score=round(s, 2)) for s, f, p, t in out[:n] if s >= out[0][0] * .35]

    def summary(self):
        b = self.busy
        return dict(files=[dict(name=k, **v) for k, v in self.files.items()], pieces=len(self.chunks), reading=dict(file=b["file"], page=b["page"], pages=b["pages"]) if b else None)


def cite(hit):
    return hit["file"].split("/")[-1] + (", page %d" % hit["page"] if hit["page"] else "")
