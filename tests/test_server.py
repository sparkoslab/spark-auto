import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import socket
from conftest import box_glb, pdf
from spark_auto import assistant

socket.getfqdn = lambda name="": name                       # Python's web server asks the network for this computer's name first, 35 seconds on GitHub's Macs


def call(s, path, body=None, host=None, headers=()):
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=20)
    h = {"Host": host or "localhost:%d" % s.server_port, **dict(headers)}
    if body is not None:
        h["Content-Type"] = "application/json"
    c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    data = r.read()
    return r.status, json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data


def ask(s, q, **kw):
    _, raw = call(s, "/api/chat", dict(question=q, **kw))
    ev = [json.loads(x[6:]) for x in raw.decode().split("\n\n") if x]
    return ev[0]["attachments"], "".join(e["text"] for e in ev if e["type"] == "text"), ev[-1]


def demo_scan(s):
    call(s, "/api/scan/start", dict(demo=True))
    for _ in range(100):
        st = call(s, "/api/scan")[1]
        if st["state"] == "live":
            return st
        time.sleep(.05)
    raise AssertionError(st)


class Fake(ThreadingHTTPServer):
    """A pretend model server with an OpenAI-style address."""
    def __init__(self, words, models=("nomic-embed-text", "tiny-chat")):
        fake = self
        self.seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(dict(data=[dict(id=m) for m in models])).encode())

            def do_POST(self):
                fake.seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for w in words:
                    self.wfile.write(b"data: " + json.dumps(dict(choices=[dict(delta=dict(content=w))])).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")
        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, daemon=True).start()
        self.brain = assistant.Brain("http://127.0.0.1:%d/v1" % self.server_port)


def test_pages_and_files(run):
    s = run()
    code, start = call(s, "/api/start")
    assert code == 200 and len(start["car"]["parts"]) > 200 and start["car"]["url"]
    assert call(s, start["car"]["url"])[1][:4] == b"glTF" and b"Spark Auto" in call(s, "/")[1]
    for bad in ("/static/../server.py", "/static/%2e%2e/server.py", "/model/../../server.py", "/static/", "/nope"):
        assert call(s, bad)[0] in (400, 404)


def test_demo_scan_to_answer(run):
    s = run()
    assert "No scan yet" in ask(s, "What's wrong with my car?")[1]
    st = demo_scan(s)
    assert st["scan"]["codes"]["stored"] == ["P0441"] and st["scan"]["freeze"]["code"] == "P0441" and st["ready"]["level"] == "bad"
    mine = call(s, "/api/my-codes")[1]
    assert mine["demo"] and mine["codes"][0]["code"] == "P0441" and mine["codes"][0]["urgency"] == "safe" and mine["codes"][0]["parts"][0] == "purge_valve"
    att, text, done = ask(s, "What's wrong, and can I drive it?")
    assert "P0441" in text and "Yes." in text and done["engine"] == "guide" and att["jobs"][0]["id"] == "purge-valve"
    assert not (s.garage.data / "demo-pickup" / "last_scan.json").exists()      # a demo is never kept as a real scan


@pytest.mark.parametrize("q,want", [("Can I drive with P0301?", "Not far"), ("how tight is the spark plug", "13 ft-lb"), ("won't start", "battery"), ("How do I change the oil?", "Drain it"), ("PO441", "P0441"), ("P1234", "maker"), ("tell me a joke", "couldn't match"),
                                    ("smells like gas", "fire risk"), ("where is the obd port", "Under the dash"), ("canister bracket bolts torque", "14 ft-lb")])
def test_guide_without_a_model(run, q, want):
    text = ask(run(), q)[1]
    assert want.lower() in text.lower(), text


def test_model_gets_the_right_pages_and_bad_numbers_are_flagged(run):
    fake = Fake(["<thi", "nk>secret plan</think>", "The bolt is **71 in-lb**. ", "The bracket is 55 ft-lb."])
    s = run(fake.brain)
    att, text, done = ask(s, "How tight is the purge valve bolt?", history=[dict(role="user", text="hi"), dict(role="spark", text="hello")])
    assert text == "The bolt is **71 in-lb**. The bracket is 55 ft-lb." and done["engine"] == "spark" and done["model"] == "tiny-chat"
    assert "55 ft-lb" in done["note"] and "71" not in done["note"]
    sent = fake.seen[0]["messages"]
    assert "Purge valve bolt: 71 in-lb" in sent[0]["content"] and "demo_service_notes.md" in sent[0]["content"] and [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    fake.shutdown()
    fake.server_close()
    _, text, done = ask(s, "How tight is the purge valve bolt?")      # it went away: the guide takes over and says so
    assert "71 in-lb" in text and done["engine"] == "guide" and "didn't answer" in done["note"]


def test_your_own_car(run, tmp_path):
    pytest.importorskip("pypdf")
    root = tmp_path / "vehicles"
    (root / "my-car").mkdir(parents=True)
    box_glb(root / "my-car" / "any name.glb", [("alternator", (0, 1, 1), (.3, .3, .3)), ("hood", (0, 1, 1.5), (1, .1, 1))])
    pdf(root / "my-car" / "manual.pdf", [["Front page"], ["Alternator removal", "1. Disconnect the battery negative cable.", "2. Remove the drive belt.", "Alternator mounting bolt torque: 41 ft-lb"]])
    fake = Fake(["Tighten it to 41 ft-lb (manual.pdf, page 2)."])
    s = run(fake.brain, folder=root)
    call(s, "/api/garage")
    for _ in range(100):
        g = call(s, "/api/garage")[1]
        if not g["cars"][0]["manual"]["reading"]:
            break
        time.sleep(.05)
    assert g["current"] == "my-car" and g["cars"][0]["parts"] == 2 and g["cars"][0]["manual"]["files"][0]["pages"] == 2
    att, text, done = ask(s, "How tight is the alternator bolt?")
    assert "41 ft-lb" in text and not done["note"] and att["pages"] == ["manual.pdf, page 2"] and att["parts"][0]["id"] == "alternator"
    assert "Alternator mounting bolt torque: 41 ft-lb" in fake.seen[0]["messages"][0]["content"]
    s.brain.off = True
    _, text, done = ask(s, "How tight is the alternator bolt?")
    assert "41 ft-lb" in text and "manual.pdf, page 2" in text and done["engine"] == "guide"
    fake.shutdown()
    fake.server_close()


def test_log(run):
    s = run()
    assert call(s, "/api/log", dict(date="2026-01-02", type="repair", title="New purge valve", codes="PO441", miles="82,500"))[0] == 200
    e = call(s, "/api/log")[1]["entries"][0]
    assert e["codes"] == ["P0441"] and e["miles"] == 82500
    assert call(s, "/api/log", dict(date="nope", type="repair", title="x")) == (400, dict(error="Pick a date."))


def test_strangers_are_kept_out(run):
    s = run()
    assert call(s, "/api/start", host="evil.example")[0] == 403      # another website pointing its name at this computer
    assert call(s, "/api/log", dict(title="x"), headers=[("Origin", "https://evil.example")])[0] == 403
    lan = run(lan=True)
    assert call(lan, "/api/start", host="mypc.local")[0] == 403 and call(lan, "/api/start?key=" + lan.key, host="mypc.local")[0] == 200
    assert call(lan, "/api/start", host="mypc.local", headers=[("Cookie", "auto_key=" + lan.key)])[0] == 200


def test_an_impossible_port_is_one_sentence():
    from spark_auto import server
    with pytest.raises(SystemExit, match="no port 99999.*--port"):
        server.main(["--port", "99999"])


def test_first_start_without_internet_is_one_line(tmp_path):
    """start.sh with a pip that fails loudly still starts, and says one plain thing about it."""
    import os
    import shutil
    import subprocess
    from conftest import ROOT
    shutil.copy(ROOT / "start.sh", tmp_path)
    py = tmp_path / ".venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text('#!/bin/sh\ncase "$*" in *pip*) echo pip noise; echo pip noise >&2; exit 1;; *pypdf*) exit 1;; *) echo "started $*";; esac\n')
    py.chmod(0o755)
    r = subprocess.run(["sh", str(tmp_path / "start.sh"), "--port", "1"], capture_output=True, text=True, env=os.environ)
    assert r.stdout.splitlines() == ["Couldn't add pypdf. PDF manuals won't be read this time; text files will.", "started server.py --port 1"] and not r.stderr


def test_strange_requests_get_a_short_answer(run, capsys):
    s = run(lan=True)
    for path, code in (("/%00", 404), ("/static/%00", 404), ("/static/" + "a" * 5000, 404)):
        assert call(s, path)[0] == code, path[:12]
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=20)
    for body in (b"{", b"[1]", b"[" * 100000, b'{"a":' * 50000, b'{"title": "\\ud800"}'):
        c.request("POST", "/api/log", body, {"Content-Type": "application/json"})
        r = c.getresponse()
        assert (r.status, json.loads(r.read())) == (400, dict(error="Bad request."))
    c.close()
    assert "Traceback" not in capsys.readouterr().err


def test_a_bug_shows_up_as_an_error_on_the_page(run, monkeypatch, capsys):
    s = run()
    monkeypatch.setattr(s.garage, "list", lambda: 1 / 0)
    assert call(s, "/api/garage") == (500, dict(error="Something went wrong inside Spark Auto (ZeroDivisionError)."))
    assert "Traceback" not in capsys.readouterr().err
