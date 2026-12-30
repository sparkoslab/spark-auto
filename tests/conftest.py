import json
import struct
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from spark_auto import assistant, server  # noqa: E402


def box_glb(path, objects, scale=1.0):
    """A tiny .glb: one box per (name, center, size)."""
    corners = [(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
    faces = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]
    blob = b"".join(struct.pack("<3f", *c) for c in corners) + struct.pack("<36H", *faces)
    doc = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=list(range(len(objects))))],
               nodes=[dict({"name": n} if n else {}, mesh=0, translation=[v * scale for v in c], scale=[v * scale for v in s]) for n, c, s in objects],
               meshes=[dict(primitives=[dict(attributes=dict(POSITION=0), indices=1)])], buffers=[dict(byteLength=len(blob))],
               bufferViews=[dict(buffer=0, byteOffset=0, byteLength=96), dict(buffer=0, byteOffset=96, byteLength=72)],
               accessors=[dict(bufferView=0, componentType=5126, count=8, type="VEC3", min=[-.5] * 3, max=[.5] * 3), dict(bufferView=1, componentType=5123, count=36, type="SCALAR")])
    head = json.dumps(doc).encode()
    head += b" " * (-len(head) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(blob)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def pdf(path, pages):
    """A tiny PDF with one line list per page."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % (4 + 2 * i) for i in range(len(pages))), len(pages)), "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        text = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join("(%s) Tj T*" % t.replace("(", "\\(").replace(")", "\\)") for t in lines) + " ET"
        objs += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * i), "<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text)]
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (n, o)).encode()
    x = len(out)
    path.write_bytes(out + ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + "".join("%010d 00000 n \n" % a for a in at) + "trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)).encode())


@pytest.fixture
def run(tmp_path):
    """Starts a private copy on a free port. No model server is ever looked for unless a test passes one."""
    made = []

    def start(brain=None, folder=ROOT / "vehicles", **kw):
        if folder == ROOT / "vehicles":
            kw.setdefault("car", "demo-pickup")            # your own cars may be in there too
        s = server.make_server(folder=folder, data=tmp_path / "data", brain=brain or assistant.Brain("off"), **kw)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        made.append(s)
        s.url = "http://localhost:%d" % s.server_port
        return s
    yield start
    for s in made:
        s.scanner.stop()
        s.shutdown()
        s.server_close()
