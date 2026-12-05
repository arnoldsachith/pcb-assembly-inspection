import json
import subprocess
import sys
from pathlib import Path

from vtf.core.scoring import score
from vtf.plugins.pcb_assembly.checker import decode_marking
from vtf.core.factory import build_board


def generate(seed, level, out, style=None, twins=True):
    return build_board("pcb_assembly", seed, level, out, style, twins)


def test_markings_decode():
    assert decode_marking("103") == 10000
    assert decode_marking("01C") == 10000          # EIA-96: 100 x 100
    assert decode_marking("68C") == 49900


def test_board_generates_and_self_scores(tmp_path):
    tasks, info = generate(3, 3, tmp_path)
    assert tasks, info
    for t in tasks:
        assert score(t.schema, json.dumps(t.answer), t.answer)["correct"]


def test_determinism(tmp_path):
    a, _ = generate(5, 4, tmp_path / "a")
    b, _ = generate(5, 4, tmp_path / "b")
    assert a[0].hashes == b[0].hashes


def test_scorer_separates_format_from_content():
    ref = {"defects": [{"ref": "D1", "type": "reversed_polarity"}], "verdict": "FAIL"}
    assert not score("defect_list", "The diode looks reversed.", ref)["format_ok"]
    r = score("defect_list", '{"defects": [], "verdict": "PASS"}', ref)
    assert r["format_ok"] and not r["correct"]


def test_selftest_catches_everything(tmp_path):
    r = subprocess.run([sys.executable, "-m", "vtf", "selftest", "--n", "8"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_twins_are_built_and_self_score(tmp_path):
    tasks, _ = generate(1, 5, tmp_path)                       # level 5, seed 1 is a clean board: twin A must ADD a fault
    kinds = {t.meta.get("twin", {}).get("kind") for t in tasks}
    assert {"A", "B", "C"} <= kinds
    a_q1 = next(t for t in tasks if t.task_id.endswith("_twA_defect_list"))
    assert a_q1.answer["verdict"] == "FAIL" and len(a_q1.answer["defects"]) == 1
    c = next(t for t in tasks if t.meta.get("twin", {}).get("kind") == "C")
    assert c.answer["marking"] == "CANNOT_DETERMINE"
    for t in tasks:
        assert score(t.schema, json.dumps(t.answer), t.answer)["correct"]


def test_practice_with_fake_gemini(tmp_path, monkeypatch):
    """Station 5 end to end with a fake Gemini server: the real request is built, the reply parsed and scored."""
    monkeypatch.delenv("VTF_OFFLINE", raising=False)   # these tests talk to a fake API, so allow "network"
    import vtf.core.models as M
    from vtf.cli import main
    generate(1, 1, tmp_path)
    from vtf.core.records import read_tasks, write_tasks
    tasks = []
    for s in (1, 2):
        t, _ = generate(s, 1, tmp_path, twins=False); tasks += t
    write_tasks(tasks, tmp_path)
    import base64
    keys = {(t.question, base64.b64encode((tmp_path / t.images[-1]).read_bytes()).decode()): t.answer for t in tasks}
    calls = []

    class Fake:
        status_code = 200
        def __init__(self, body): self.body = body
        def json(self):
            parts = self.body["contents"][0]["parts"]
            ans = keys[(parts[0]["text"], parts[-1]["inline_data"]["data"])] if len(calls) % 2 else {"wrong": True}
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(ans)}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 1300, "candidatesTokenCount": 40}, "modelVersion": "fake"}

    def fake_post(url, json=None, headers=None, timeout=None):
        assert "generativelanguage.googleapis.com" in url and headers["x-goog-api-key"] == "test-key"
        assert json["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"
        calls.append(url); return Fake(json)

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(M.requests, "post", fake_post)
    try:
        main(["practice", "--out", str(tmp_path), "--level", "1", "--boards", "2"])
    except SystemExit:
        pass
    rep = (tmp_path / "practice" / "level1_report.md").read_text()
    assert len(calls) == 8 and "Questions answered: 8 of 8; right: 4" in rep and "HARD ENOUGH" in rep   # 50% is not more than half


def test_leakcheck_sends_no_pictures(tmp_path, monkeypatch):
    """Station 6 with a fake Gemini: no image may be sent, and an exact answer is flagged as a leak."""
    monkeypatch.delenv("VTF_OFFLINE", raising=False)   # these tests talk to a fake API, so allow "network"
    import vtf.core.models as M
    from vtf.cli import main
    from vtf.core.records import write_tasks
    tasks, _ = generate(3, 2, tmp_path, twins=False)
    write_tasks(tasks, tmp_path)
    leak_q = tasks[2]                                            # this one will be "guessed" right

    class Fake:
        status_code = 200
        def __init__(self, body): self.body = body
        def json(self):
            parts = self.body["contents"][0]["parts"]
            assert len(parts) == 1 and "inline_data" not in parts[0]          # text only: no picture sent
            ans = leak_q.answer if parts[0]["text"] == leak_q.question else {"x": "I cannot see an image."}
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(ans)}]}}],
                    "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 20}}

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(M.requests, "post", lambda url, json=None, headers=None, timeout=None: Fake(json))
    try:
        main(["leakcheck", "--out", str(tmp_path)])
    except SystemExit:
        pass
    rep = (tmp_path / "leakcheck" / "report.md").read_text()
    assert "LEAKS FOUND - 1 of 4" in rep and leak_q.task_id in rep


def test_gemini_batch_submit_and_fetch(tmp_path, monkeypatch):
    """Batch evaluation end to end against a fake Google: pictures uploaded once, job id saved, answers land in the cache."""
    monkeypatch.delenv("VTF_OFFLINE", raising=False)   # these tests talk to a fake API, so allow "network"
    import vtf.core.gemini_batch as GB
    from vtf.cli import main
    from vtf.core.records import write_tasks
    tasks, _ = generate(4, 3, tmp_path)
    write_tasks(tasks, tmp_path)
    store, state = {}, {"n": 0, "polls": 0}
    answer_by_text = {}
    for t in tasks:
        answer_by_text.setdefault((t.question, tuple(t.images)), t.answer)

    class R:
        def __init__(self, code=200, js=None, headers=None, content=b""):
            self.status_code, self._js, self.headers, self.content = code, js, headers or {}, content
            self.text = json.dumps(js) if js is not None else ""
        def json(self): return self._js

    def post(url, json=None, data=None, headers=None, timeout=None):
        if url.endswith("/upload/v1beta/files"):
            state["n"] += 1
            return R(headers={"x-goog-upload-url": f"https://up/{state['n']}"})
        if url.startswith("https://up/"):
            name = f"files/f{url.rsplit('/', 1)[1]}"
            store[name] = data
            return R(js={"file": {"name": name, "uri": f"https://generativelanguage.googleapis.com/v1beta/{name}"}})
        if url.endswith(":batchGenerateContent"):
            assert json["batch"]["input_config"]["file_name"] in store
            state["input"] = json["batch"]["input_config"]["file_name"]
            return R(js={"name": "batches/777"})
        raise AssertionError(url)

    uri_to_img = {}

    def get(url, params=None, headers=None, timeout=None):
        if url.endswith("/v1beta/batches/777"):
            state["polls"] += 1
            st = "BATCH_STATE_RUNNING" if state["polls"] == 1 else "BATCH_STATE_SUCCEEDED"
            return R(js={"name": "batches/777", "metadata": {"state": st, "inputConfig": {"fileName": state["input"]},
                                                            "output": {"responsesFile": "files/results"}}})
        if url.endswith("files/results:download"):
            out_lines = []
            for line in store[state["input"]].decode().splitlines():
                req = json.loads(line)
                parts = req["request"]["contents"][0]["parts"]
                assert all("file_data" in p for p in parts[1:]) and not any("inline_data" in p for p in parts)
                imgs = tuple(uri_to_img[p["file_data"]["file_uri"]] for p in parts[1:])
                ans = answer_by_text[(parts[0]["text"], imgs)]
                out_lines.append(json.dumps({"key": req["key"], "response": {
                    "candidates": [{"content": {"parts": [{"text": json.dumps(ans)}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 1300, "candidatesTokenCount": 60}}}))
            return R(content="\n".join(out_lines).encode())
        raise AssertionError(url)

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(GB.requests, "post", post)
    monkeypatch.setattr(GB.requests, "get", get)
    for argv in (["evaluate-submit", "--out", str(tmp_path), "--model", "gemini/gemini-3.5-flash-lite"],):
        try: main(argv)
        except SystemExit: pass
    st = json.loads((tmp_path / "evaluation" / "batch_state.json").read_text())
    for rel, up in st["uploads"].items():
        uri_to_img[up["uri"]] = rel
    n_pics = len({p for t in tasks for p in t.images})
    assert len(st["uploads"]) == n_pics and st["jobs"]["gemini/gemini-3.5-flash-lite"]["job"] == "batches/777"
    for _ in range(2):                                                   # first: running, second: done
        try: main(["evaluate-fetch", "--out", str(tmp_path), "--model", "gemini/gemini-3.5-flash-lite"])
        except SystemExit: pass
    st = json.loads((tmp_path / "evaluation" / "batch_state.json").read_text())
    job = st["jobs"]["gemini/gemini-3.5-flash-lite"]
    assert job["state"] == "fetched" and job["answers_ok"] == len(tasks)
    try: main(["report", "--out", str(tmp_path)])
    except SystemExit: pass
    rep = (tmp_path / "report.md").read_text()
    assert "gemini-3.5-flash-lite" in rep


def test_domain_pack_contract():
    """A domain is one folder: domain.json + plugin.py with the five station functions."""
    from vtf.core.domain import REQUIRED, list_domains, load_domain
    assert "pcb_assembly" in list_domains()
    D = load_domain("pcb_assembly")
    for f in REQUIRED:
        assert callable(getattr(D.module, f))
    assert set(D.config["questions"]) == {"defect_list", "polarity_marks", "resistor_marking", "empty_footprints"}


def test_core_never_imports_a_domain():
    """The stations stay fixed: no core file and no CLI code imports a domain pack directly."""
    root = Path(__file__).resolve().parent.parent / "vtf"
    for f in list((root / "core").glob("*.py")) + [root / "cli.py"]:
        assert "plugins.pcb_assembly" not in f.read_text(), f
