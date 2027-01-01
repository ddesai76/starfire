#!/usr/bin/env python3

# regress.py:     STARFIRE REGRESSION SUITE (LINUX AND WINDOWS, SOURCE OR BINARY)
# AUTHOR:         DANIEL DESAI
# UPDATED:        2027-01-01
# VERSION:        5.3.3 (GARNET)
#

"""
Starts Starfire in a scratch folder and drives it through its HTTP API. Must stay at 0 failed,
from source and on the built binary. Its modules are its own (below), not the examples in modules/.
Standard library only.

    python tests/regress.py starfire.py            # from garnet/, from source (copies starfire.py, static/ and the root's signet.py)
    python tests/regress.py dist/starfire[.exe]    # from garnet/, a built binary
    python tests/regress.py starfire.py -k gain    # only cases whose name contains "gain"
"""

import json
import math
import re
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

CAMP, CARD = "SC-900", "TC-001"
TIMEOUT_S = 6                                        # STARFIRE_MODULE_TIMEOUT for this run
K1 = 1.234
WAVE = [math.sin(2 * math.pi * k / 100) for k in range(100)]

MODULES = {
    "emit.py": """# signet: out float::value, out series::time::quaternion::q
from signet import signals, Series, Quaternion
print("emit: héllo")
signals.value = 21.0
signals.q = Series([Quaternion(1, 0, 0, 0), Quaternion(0.5, 0.5, 0.5, 0.5)], "time", start=0.0, step=0.1)
""",
    "double.sg": """# signet: in float::x, out float::y
output(y, x * 2)
""",
    # An optional input: unconnected, it gets its default
    "scale.py": """# signet: in float::x, in float::g = 3.0, out float::y
from signet import signals
signals.y = signals.x * signals.g
""",
    # A child process that stamps a heartbeat file until the whole tree is killed
    "sleeper.py": """import os, subprocess, sys, time
beat = os.environ["STARFIRE_PREFIX"] + "-beat.txt"
child = "import sys, time\\nwhile True:\\n    open(sys.argv[1], 'w').write(str(time.time()))\\n    time.sleep(0.2)\\n"
subprocess.Popen([sys.executable, "-c", child, beat])
print("started", flush=True)
time.sleep(600)
""",
    # A chain for the wiring cases: a scalar and a series into a gain
    "src.sg": """# signet: out float::k1
output(float::k1, 1.234)
""",
    "wave.py": """# signet: out series::time::float::wave
import math
from signet import signals, Series
signals.wave = Series([math.sin(2 * math.pi * k / 100) for k in range(100)], "time", start=0.0, step=0.01)
""",
    "gain.py": """# signet: in float::k1, in series::time::float::s1, out series::time::float::s2
from signet import signals, Series
signals.s2 = Series([signals.k1 * a for a in signals.s1.values], signals.s1.domain, x=signals.s1.x)
""",
    # Garnet: a text input, for 10:status!
    "verdict.py": """# signet: in text::v, out text::w
from signet import signals
signals.w = signals.v
""",
    # An extension, found by its manifest and never listed as a module; another for an interface Starfire doesn't know
    "probe.py": """import os, sys
open(os.path.join(os.getcwd(), "probe-ran.txt"), "w").write("|".join(sys.argv[1:]))
""",
    "probe.starfire.json": '{"extension": 1, "name": "Probe", "run": "probe.py", "opens": "campaign"}\n',
    "later.starfire.json": '{"extension": 2, "name": "Later", "run": "probe.py", "opens": "none"}\n',
    "notes.txt": "not a module\n",
    # Garnet plots: a series and a note to draw
    "sine.py": """# signet: in float::k, out series::time::float::y, out text::note
from signet import signals, Series
signals.y = Series([k * signals.k for k in range(5)], "time", start=0.0, step=0.5)
signals.note = "gain k"
""",
    # 5.0.5: a Hliuth module, built with hlc where it is installed
    "twice.hl": """>> signet: in> float::x, float::y out>
msg y = x * 2
""",
    "tool.py": "print('a helper, not a module')\n",
    "wiring.sg": "# a wiring script, kept out of the module list by .starfireignore\nrun(emit)\n",
    ".starfireignore": "# not modules\nwiring.sg\n",
}

results = []


class Skip(Exception):
    pass


def case(fn):
    results.append(fn)
    return fn


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Starfire:
    """One running copy, in folder cwd."""

    def __init__(self, cmd, cwd, port=None, env=None):
        self.cmd, self.cwd, self.port = cmd, cwd, port or free_port()
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")} | (env or {})
        env["STARFIRE_MODULE_TIMEOUT"] = str(TIMEOUT_S)
        self.env = env
        self.log = open(os.path.join(cwd, "server.log"), "w+", encoding="utf-8")
        self.proc = subprocess.Popen(cmd + ["--no-browser", "--port", str(self.port)], cwd=cwd, env=env,
                                     stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(120):
            try:
                self.get("/info")
                return
            except OSError:
                if self.proc.poll() is not None:
                    break
                time.sleep(0.5)
        raise RuntimeError(f"Starfire didn't start:\n{self.read_log()}")

    def read_log(self):
        self.log.seek(0)
        return self.log.read()

    def req(self, path, payload=None, raw=False):
        r = urllib.request.Request(f"http://localhost:{self.port}{path}")
        if payload is not None:
            r.data = json.dumps(payload).encode()
            r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r, timeout=300) as res:
                body = res.read()
                return res.status, body if raw else (json.loads(body) if res.headers.get_content_type() == "application/json" else body)
        except urllib.error.HTTPError as e:
            body = e.read()
            try:
                return e.code, json.loads(body)
            except ValueError:
                return e.code, body

    def get(self, path, raw=False):
        return self.req(path, raw=raw)[1]

    def post(self, path, payload, raw=False):
        return self.req(path, payload, raw)[1]

    def run(self, module, point, signals="", live=(), card=CARD, wait=True, points=None):
        r = self.post("/run_module", {"module": module, "card": card, "point": str(point), "campaign": CAMP,
                                      "signals": signals, "live": list(live), "points": points or []})
        if r.get("status") != "running" or not wait:
            return r
        return self.finish(point, card)

    def finish(self, point, card=CARD, limit=300):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            r = self.get(f"/run_status?card={card}&point={point}")
            if r.get("status") not in ("running", "none"):
                return r.get("result", r)
            time.sleep(0.25)
        return {"status": "stuck"}

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()


def expect(cond, why):
    if not cond:
        raise AssertionError(why)


def sig(sf, name):
    v = sf.get(f"/signal_value?file={name}")
    expect("error" not in v, f"{name}: {v.get('error')}")
    return v


def live_of(r, point, card=CARD):
    return [{"card": card, "point": str(point), "file": f} for f in r.get("files", []) if f.endswith(".sig")]


# ---- Cases. Each takes the running Starfire. ----

@case
def pages(sf):
    for page in ("/", "/test", "/system", "/static/starfire_garnet.css"):
        st, body = sf.req(page, raw=True)
        expect(st == 200 and len(body) > 100, f"GET {page}: {st}")
    st, body = sf.req("/test", raw=True)
    expect(b"applyTheme" in body and b"isn't running" in body, "theme and server-gone script missing from /test")


@case
def info(sf):
    i = sf.get("/info")
    same = lambda a, b: os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    expect(same(i["folder"], sf.cwd), f"working folder {i['folder']}")
    expect(same(i["modules"], sf.mods), f"modules folder {i['modules']}, want {sf.mods}")


@case
def module_list(sf):
    lm = sf.get("/list_modules")
    names = set(lm["modules"])
    expect({"emit.py", "double.sg", "sleeper.py", "src.sg", "wave.py", "gain.py"} <= names, f"listed: {sorted(names)}")
    expect("notes.txt" not in names, "a plain file is listed")
    expect("wiring.sg" not in names, ".starfireignore not applied")
    expect(not any(n.startswith("starfire") for n in names), "Starfire lists itself")
    expect(lm.get("windows") == (os.name == "nt"), "wrong OS reported")


@case
def signal_between_points(sf):
    r = sf.run("emit.py", 10)
    expect(r.get("status") == "complete", f"emit.py: {r.get('status')} {r.get('error', '')}")
    expect("emit: héllo" in r.get("output", ""), "module output not read as UTF-8")
    sf.emit = live_of(r, 10)
    r = sf.run("double.sg", 20, "connect(10:emit.value!, double.x)", sf.emit)
    expect(r.get("status") == "complete", f"double.sg: {r.get('status')} {r.get('error', '')}")
    expect(sig(sf, f"{CAMP}-{CARD}-20-double.y.sig").get("text") in ("42", "42.0"), "42 not passed")


@case
def quaternion_view(sf):
    if not getattr(sf, "emit", None):
        raise Skip("needs signal_between_points")
    v = sig(sf, f"{CAMP}-{CARD}-10-emit.q.sig")
    expect("svg" in v and v.get("head", [""])[-1].endswith("+0.5i+0.5j+0.5k"), f"quaternion series: {v.get('head')}")


@case
def hliuth_module(sf):
    m = sf.post("/port_map", {"points": [{"seq": 40, "module": "twice.hl"}]})
    ports = m["points"][0]["ports"]
    expect(ports and "x" in ports["in"] and "y" in ports["out"], f"twice.hl's >> signet: line not read: {m}")
    r = sf.run("twice.hl", 40, "connect(21.0, twice.x)")
    if not shutil.which("hlc"):
        expect(r.get("error") == "twice.hl needs Hliuth hlc 0.1.3 or later on PATH (not found)", f"no word of the missing hlc: {r}")
        return
    expect(r.get("status") == "complete", f"twice.hl: {r.get('status')} {r.get('error', '')}")
    expect(sig(sf, f"{CAMP}-{CARD}-40-twice.y.sig").get("text") == "42.0", "42.0 not passed")


@case
def input_default(sf):
    if not getattr(sf, "emit", None):
        raise Skip("needs signal_between_points")
    r = sf.run("scale.py", 30, "connect(10:emit.value!, scale.x)", sf.emit)
    expect(r.get("status") == "complete", f"scale.py: {r.get('status')} {r.get('error', '')}")
    expect(sig(sf, f"{CAMP}-{CARD}-30-scale.y.sig").get("text") in ("63", "63.0"), "optional input didn't get its default")


@case
def ports_not_found(sf):
    m = sf.post("/port_map", {"points": [{"seq": 10, "module": "nosuch.py"}, {"seq": 20, "module": "emit.py"}]})
    rows = {r["seq"]: r for r in m["points"]}
    expect(rows["10"]["ports"] is None and rows["20"]["ports"], f"ports: {rows}")
    expect(m.get("modules_dir"), "no modules_dir for the not-found message")



@case
def bus_fields_link(sf):
    """A bus's fields are links: their outputs go live after a run, and the point waits for them."""
    pts = [{"seq": 10, "module": "emit.py"}, {"seq": 20, "module": "scale.py", "signals": "connect(multiplex(10:emit.value!), scale.x)"}]
    m = sf.post("/port_map", {"points": pts})
    link = [l for l in m["links"] if l["src"] == "10" and l["dst"] == "20"]
    expect(link and link[0]["out"] == "value" and link[0].get("field") == "emit.value" and not link[0]["bad"], f"links: {m['links']}")
    expect(m["deps"].get("20") == ["10"], f"deps: {m['deps']}")

# ---- Garnet (5.0.0) ----

@case
def status_signal(sf):
    pts = {"10": {"quality": "pass"}, "20": {"module": "verdict.py"}}
    r = sf.run("verdict.py", 20, "connect(10:status!, verdict.v)", points=pts)
    expect(r.get("status") == "complete", f"verdict.py: {r.get('status')} {r.get('error', '')}")
    expect(sig(sf, f"{CAMP}-{CARD}-20-verdict.w.sig").get("text") == '"PASS"', "10:status! didn't pass PASS")
    expect(os.path.isfile(os.path.join(sf.cwd, f"{CAMP}-{CARD}-10-status.sig")), "no status Signal written")
    r = sf.run("verdict.py", 20, "connect(10:status!, verdict.v)", points={"10": {}, "20": {"module": "verdict.py"}})
    expect(r.get("status") == "failed" and "point 10 has no quality yet" in r.get("error", ""), f"no quality: {r}")


@case
def system_operator_points(sf):
    card = {"id": CARD, "points": [{"seq": 10, "quality": "PASS"}, {"seq": 15, "signals": "connect(12.0, 20:v)"},
                                   {"seq": 20, "module": "verdict.py", "signals": "connect(10:status!, verdict.v)"}]}
    g = sf.post("/system_graph", {"card": card, "campaign": CAMP, "live": []})
    ops = sorted(b["label"] for b in g["boxes"] if b["kind"] == "operator")
    expect(ops == ["10:operator", "15:operator"] and len(g["lines"]) == 2 and not g["errors"], f"operator points: {ops} {g['errors']}")


@case
def system_files(sf):
    card = {"id": CARD, "points": [{"seq": 10, "module": "emit.py"}, {"seq": 20, "module": "double.sg", "signals": "connect(10:emit.value!, double.x)"}]}
    st, sx = sf.req("/export/sfx", {"card": card, "campaign": CAMP, "live": []})
    expect(st == 200 and sx.get("format") == "0.0.1" and sx["modules"]["emit"]["file"] == "emit.py"
           and len(sx["modules"]["emit"]["sha256"]) == 64 and "boxes" in sx.get("starfire", {}), f".sfx: {st} {sx}")
    st, g = sf.req("/system_view", sx)
    expect(st == 200 and "<svg" in g.get("svg", "") and not g["errors"], f".sfx opens: {st} {g.get('errors')}")
    g = sf.post("/system_graph", {"card": dict(card, points=card["points"] + [{"seq": 30, "signals": "connect(TC-077-10:gone.x!, double.x)"}]),
                                  "campaign": CAMP, "live": [{"card": CARD, "point": "10", "file": f"{CAMP}-{CARD}-10-emit.value.sig"}]})
    shown = [l["source"] for l in g["lines"]] + [b["label"] for b in g["boxes"]] + g["errors"] + [p["port"] for b in g["boxes"] for p in b["outputs"]]
    expect(not any(".sig" in t for t in shown) and any(t.endswith("!") for t in shown), f"the System view shows Signals with !: {shown}")
    bare = {k: v for k, v in sx.items() if k != "starfire"}           # a Signet .sgx: drawn from its connections
    st, g = sf.req("/system_view", bare)
    expect(st == 200 and {b["label"] for b in g["boxes"]} >= {"emit", "double"}, f".sgx opens: {st} {g}")
    old = sf.post("/system_graph", {"card": card, "campaign": CAMP, "live": []})
    st, g = sf.req("/system_view", {k: v for k, v in old.items() if k not in ("svg", "signals")})
    expect(st == 200 and "<svg" in g.get("svg", ""), f"an old .sys still opens: {st}")
    st, g = sf.req("/system_view", {"format": "?"})
    expect(st == 400, "a stray file opened")


@case
def signals_box_words(sf):
    w = set(sf.get("/signet_words")["words"])
    expect({"connect", "proper", "exp", "status", "sync"} <= w and "while" not in w, f"words: {len(w)}")


@case
def run_manifest(sf):
    if not getattr(sf, "emit", None):
        raise Skip("needs signal_between_points")
    with open(os.path.join(sf.cwd, f"{CAMP}-{CARD}-20-double.run.json"), encoding="utf-8") as f:
        m = json.load(f)
    expect(m["module"]["file"] == "double.sg" and len(m["module"]["sha256"]) == 64 and "x" in m["inputs"]
           and list(m["outputs"]) == [f"{CAMP}-{CARD}-20-double.y.sig"] and m["status"] == "complete", f"run manifest: {m}")


@case
def badges(sf):
    with open(os.path.join(sf.cwd, f"{CAMP}-{CARD}-10-badge.json"), "w", encoding="utf-8") as f:
        f.write('{"text": "Verified", "color": "green"}')
    with open(os.path.join(sf.cwd, f"{CAMP}-{CARD}-10-ledger.badge.json"), "w", encoding="utf-8") as f:
        f.write('{"text": "a very long badge text", "color": "chartreuse"}')
    b = sf.get(f"/badges?campaign={CAMP}&card={CARD}")["badges"]
    expect(b.get("10") == [{"text": "Verified", "color": "green"}, {"text": "a very long ", "color": "blue"}], f"badges: {b}")


@case
def extensions(sf):
    ex = sf.get("/extensions")["extensions"]
    expect([e["name"] for e in ex] == ["Probe"] and ex[0]["opens"] == "campaign", f"extensions: {ex}")
    expect("probe.py" not in sf.get("/list_modules")["modules"], "an extension is listed as a module")
    st, r = sf.req("/launch_extension", {"id": "probe", "campaign": CAMP})
    expect(st == 200 and r.get("launched") == "Probe", f"launch: {st} {r}")
    ran = os.path.join(sf.cwd, "probe-ran.txt")
    for _ in range(40):
        if os.path.isfile(ran):
            break
        time.sleep(0.25)
    same = lambda a, b: os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    expect(os.path.isfile(ran) and same(open(ran, encoding="utf-8").read(), sf.cwd), "the extension didn't get the campaign folder")
    st, r = sf.req("/launch_extension", {"id": "later"})
    expect(st == 400, "an extension of an unknown interface launched")


@case
def break_module(sf):
    sf.run("sleeper.py", 400, wait=False)
    for _ in range(80):
        if "started" in sf.get(f"/run_status?card={CARD}&point=400").get("output", ""):
            break
        time.sleep(0.25)
    t0 = time.monotonic()
    b = sf.post("/break_module", {"card": CARD, "point": "400"})
    r = sf.finish(400)
    expect(b.get("success") and r.get("status") == "broken", f"BREAK: {r.get('status')}")
    expect(time.monotonic() - t0 < 10, f"BREAK took {time.monotonic() - t0:.1f} s")
    expect(_heartbeat_stopped(os.path.join(sf.cwd, f"{CAMP}-{CARD}-400-beat.txt")), "BREAK left the child running")


@case
def timeout(sf):
    r = sf.run("sleeper.py", 410)
    expect(r.get("status") == "failed" and f"timed out after {TIMEOUT_S} s" in r.get("error", ""), f"timeout: {r}")
    expect(_heartbeat_stopped(os.path.join(sf.cwd, f"{CAMP}-{CARD}-410-beat.txt")), "timeout left the child running")


def _heartbeat_stopped(path):
    time.sleep(1.5)
    a = os.path.getmtime(path) if os.path.exists(path) else 0
    time.sleep(1.5)
    return a == (os.path.getmtime(path) if os.path.exists(path) else 0)


@case
def card_files(sf):
    card = {"id": "TC-050", "title": "Regress — ünïcode", "points": [{"seq": 10, "action": "Line 1\nLine 2\nLine 3"}]}
    expect(sf.post("/save", card).get("saved"), "card not saved")
    st, body = sf.req("/load?file=TC-050.test", raw=True)
    back = json.loads(body)
    expect(back["title"] == card["title"] and back["points"][0]["action"] == card["points"][0]["action"], "card round trip")
    st, body = sf.req("/export/test/docx", card, raw=True)
    expect(st == 200 and "ünïcode" in zipfile.ZipFile(_bytes_file(sf, body)).read("word/document.xml").decode(), ".docx")
    st, body = sf.req("/export/csv", card, raw=True)
    expect(st == 200 and "Line 2" in body.decode("utf-8"), ".csv")
    st, body = sf.req("/export/print", card, raw=True)
    expect(st == 200 and b"<html" in body.lower(), "print")


def _bytes_file(sf, body):
    p = os.path.join(sf.cwd, "out.docx")
    with open(p, "wb") as f:
        f.write(body)
    return p


@case
def campaign_files(sf):
    camp = {"id": "SC-050", "title": "Regress", "tests": [{"seq": 1, "test_id": "TC-050", "title": ""}]}
    expect(sf.post("/save_campaign", camp).get("saved"), "campaign not saved")
    back = json.loads(sf.req("/load?file=SC-050.camp", raw=True)[1])
    expect(back["id"] == "SC-050" and back["tests"][0]["test_id"] == "TC-050", "campaign round trip")
    st, body = sf.req("/export/campaign/docx", camp, raw=True)
    expect(st == 200 and body[:2] == b"PK", "campaign .docx")


WIRING = """# Scalar gain
run(src)

# One cycle of a sine
run(wave)

# The gain: scale the wave
connect(src.k1!, gain.k1)
connect(wave.wave!, gain.s1)
run(gain)
"""


@case
def wiring_import(sf):
    camp = {"id": "SC-060", "title": "Wiring", "modules": [], "tests": [], "live": []}
    r = sf.post("/import_wiring", {"script": WIRING, "campaign": camp})
    expect("error" not in r, f"import: {r.get('error')}")
    expect(r["points"] == [[10, "src.sg"], [11, "wave.py"], [20, "gain.py"]], f"points {r['points']}")
    c = r["campaign"]
    expect([(m["module"], m["scope"], m["pinned"]) for m in c["modules"]] ==
           [("src.sg", f"{r['id']}-10", True), ("wave.py", f"{r['id']}-11", True), ("gain.py", f"{r['id']}-20", True)],
           f"modules {c['modules']}")
    expect([t["test_id"] for t in c["tests"]] == [r["id"]], f"tests {c['tests']}")
    expect(sorted(x["file"] for x in c["live"]) == [f"SC-060-{r['id']}-10-src.k1.sig", f"SC-060-{r['id']}-11-wave.wave.sig"],
           f"live {c['live']}")
    card = json.loads(sf.req(f"/load?file={r['id']}.test", raw=True)[1])
    expect(card["points"][2]["action"] == "The gain", f"action {card['points'][2]['action']!r}")
    for p in card["points"]:
        res = sf.post("/run_module", {"module": p["module"], "card": r["id"], "point": str(p["seq"]), "campaign": "SC-060",
                                      "signals": p["signals"], "live": c["live"], "points": card["points"]})
        res = sf.finish(p["seq"], r["id"]) if res.get("status") == "running" else res
        expect(res.get("status") == "complete", f"point {p['seq']}: {res.get('error', '')}")
    expect(all(p["autorun"] is True for p in card["points"]), "IMPORT .SG didn't set AUTORUN on every point")
    v = sig(sf, f"SC-060-{r['id']}-20-gain.s2.sig")
    expect(abs(float(v["head"][1].split(": ")[1]) - K1 * WAVE[1]) < 1e-5, f"s2 {v['head']}")
    sf.wired = card


@case
def wiring_export(sf):
    if not getattr(sf, "wired", None):
        raise Skip("needs wiring_import")
    card = dict(sf.wired)
    card["points"] = [dict(p) for p in card["points"]]
    card["points"][2]["signals"] = card["points"][2]["signals"].replace("src.k1!", "10:src.k1!")
    st, body = sf.req("/export/wiring", card, raw=True)
    text = body.decode("utf-8")
    expect(st == 200 and "connect(src.k1!, gain.k1)" in text and text.rstrip().endswith("run(gain)"), text)
    again = sf.post("/import_wiring", {"script": text, "campaign": {"id": "SC-061"}})
    expect(again.get("points") == [[10, "src.sg"], [11, "wave.py"], [20, "gain.py"]], f"round trip {again}")
    card["points"][1]["module"] = "src.sg"                # a module on two points: each runs as its own copy
    st, body = sf.req("/export/wiring", card, raw=True)
    text = body.decode("utf-8")
    expect(st == 200 and "run(src__10)" in text and "run(src__11)" in text and "run(src)" not in text, f"duplicate module: {st} {text}")
    expect(all(os.path.isfile(os.path.join(sf.mods, f)) for f in ("src__10.sg", "src__11.sg")), "the copies")


@case
def wiring_errors(sf):
    for script, want in (("connect(a.x!, b.y)\nconnect(b.y!, a.x)\nrun(a)\nrun(b)", "feed each other"),
                         ("run(nosuch)", "nosuch: expected one module file"),
                         ("x = 1", "only connect(), run()")):
        st, r = sf.req("/import_wiring", {"script": script, "campaign": {}})
        expect(st == 400 and want in r.get("error", ""), f"{script!r}: {st} {r}")


@case
def busy_port(sf):
    same = subprocess.run(sf.cmd + ["--no-browser", "--port", str(sf.port)], cwd=sf.cwd, env=sf.env,
                          capture_output=True, text=True, timeout=60)
    expect(same.returncode == 0 and "already running in this folder" in same.stdout, f"same folder: {same.returncode} {same.stdout}")
    other = os.path.join(os.path.dirname(sf.cwd), "other")
    os.makedirs(other, exist_ok=True)
    p = subprocess.Popen(sf.cmd + ["--no-browser", "--port", str(sf.port)], cwd=other, env=sf.env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        folder = None
        for _ in range(60):          # the copy in the other folder should be on the next port
            try:
                with urllib.request.urlopen(f"http://localhost:{sf.port + 1}/info", timeout=2) as r:
                    folder = json.load(r)["folder"]
                break
            except OSError:
                time.sleep(0.5)
        expect(folder and os.path.normcase(os.path.realpath(folder)) == os.path.normcase(os.path.realpath(other)),
               f"other folder: port {sf.port + 1} serves {folder}")
    finally:
        p.terminate()
        p.wait(10)


@case
def import_sg_cli(sf):
    folder = os.path.join(os.path.dirname(sf.cwd), "cli")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "gain.sg"), "w", encoding="utf-8") as f:
        f.write(WIRING)
    r = subprocess.run(sf.cmd + ["--import-sg", "gain.sg", "--camp", "SC-070.camp"], cwd=folder, env=sf.env,
                       capture_output=True, text=True, timeout=120)
    expect(r.returncode == 0 and "wrote TC-001.test" in r.stdout, f"--import-sg: {r.returncode} {r.stdout} {r.stderr}")
    with open(os.path.join(folder, "SC-070.camp"), encoding="utf-8") as f:
        camp = json.load(f)
    expect(camp["id"] == "SC-070" and len(camp["live"]) == 2 and len(camp["modules"]) == 3, f"campaign {camp}")
    with open(os.path.join(folder, "TC-001.test"), encoding="utf-8") as f:
        expect(all(p["autorun"] is True for p in json.load(f)["points"]), "--import-sg didn't set AUTORUN on every point")


@case
def modules_beside_binary(sf):
    if not sf.frozen:
        raise Skip("binary only")
    proj = os.path.join(os.path.dirname(sf.cwd), "project")
    os.makedirs(os.path.join(proj, "dist"), exist_ok=True)
    exe = os.path.join(proj, os.path.basename(sf.cmd[0]))
    shutil.copy(sf.cmd[0], exe)
    shutil.copy(os.path.join(sf.mods, "emit.py"), os.path.join(proj, "dist"))
    two = Starfire([exe], proj)
    try:
        i = two.get("/info")
        expect(os.path.normcase(os.path.realpath(i["modules"])) == os.path.normcase(os.path.realpath(os.path.join(proj, "dist"))),
               f"binary beside dist/ reads {i['modules']}")
        expect(two.get("/list_modules")["modules"] == ["emit.py"], "modules beside the binary")
    finally:
        two.stop()


# ---- Garnet (5.0.0) ----
PLOTCARD = "TC-090"


def _plot_card(extra=""):
    return {"id": PLOTCARD, "points": [
        {"seq": 10, "module": "sine.py", "signals": "connect(2.0, sine.k)\nplot(sine.y!, [title='Gain', label='y'])\nplot(sine.note!, [title='Gain'])"},
        {"seq": 20, "module": "wave.py", "signals": "plot(20:wave.wave!)" + extra}]}


@case
def plot_points(sf):
    cp = sf.post("/card_plots", {"card": _plot_card()})
    pts = [(p["seq"], p["name"], p["title"], [l["line"] for l in p["lines"]]) for p in cp["points"]]
    expect(pts == [("30", "plot-1", "Gain", [2, 3]), ("40", "plot-2", PLOTCARD, [1])], f"plot points {pts}")
    one = sf.post("/card_plots", {"card": {"id": PLOTCARD, "points": _plot_card()["points"][:1]}})["points"]
    expect([(p["seq"], p["name"]) for p in one] == [("20", "plot")], f"one page: {one}")
    seq = sf.post("/card_plots", {"card": {"id": PLOTCARD, "points": [{"seq": 10, "signals": "run(20)\nplot(20:x!)"}]}})
    expect(seq["errors"] == ["point 10: plot can't be in a sequence"], f"sequence: {seq}")


@case
def plot_page_own_card(sf):
    card = _plot_card()
    before = sf.post("/plot_page", {"card": card, "campaign": CAMP, "live": [], "point": "30"})
    expect(not before["ready"] and before["waiting"] == ["sine.y!", "sine.note!"], f"before the run: {before}")
    pts = {str(p["seq"]): {"module": p["module"], "signals": p["signals"], "modules": ["sine.py", "wave.py"]} for p in card["points"]}
    r = sf.run("sine.py", 10, card["points"][0]["signals"], card=PLOTCARD, points=pts)
    expect(r.get("status") == "complete", f"a box plotting its own outputs runs: {r.get('status')} {r.get('error', '')}")
    pg = sf.post("/plot_page", {"card": card, "campaign": CAMP, "live": [], "point": "30", "values": True})
    vals = list(pg.get("values", {}).values())
    expect(pg["ready"] and not pg["waiting"] and len(vals) == 2 and {"gain k"} <= {v["value"] for v in vals if v["type"] == "text"},
           f"found by name, not ticked live: {pg}")
    time.sleep(1.1)
    sf.run("sine.py", 10, card["points"][0]["signals"], card=PLOTCARD, points=pts)
    again = sf.post("/plot_page", {"card": card, "campaign": CAMP, "live": [], "point": "30"})
    expect(again["stamp"] != pg["stamp"], "the stamp didn't change on a new run")
    st, html = sf.req("/export/plot", {"card": card, "campaign": CAMP, "live": [], "point": "30", "theme": "NVIS"}, raw=True)
    expect(st == 200 and b"drawPage(document.getElementById" in html and b"gain k" in html and b"<script src=" not in html,
           "the exported page isn't self-contained")
    g = sf.post("/system_graph", {"card": card, "campaign": CAMP, "live": []})
    pb = [b for b in g["boxes"] if b["kind"] == "plot"]
    expect([b["label"] for b in pb] == ["30:plot-1", "40:plot-2"] and [p["port"] for p in pb[0]["inputs"]] == ["sine.y!", "sine.note!"],
           f"System view plot nodes: {pb}")
    live = live_of(r, 10, PLOTCARD)            # own Signals ticked live as well: found once, not twice
    lp = sf.post("/plot_page", {"card": card, "campaign": CAMP, "live": live, "point": "30"})
    expect(lp["ready"] and not lp["waiting"], f"own Signals ticked live: {lp}")
    g = sf.post("/system_graph", {"card": card, "campaign": CAMP, "live": live})
    miss = [b["label"] for b in g["boxes"] if b["kind"] == "missing"]
    expect(miss == ["20:wave.wave!"], f"own Signals ticked live show as missing in the System view: {miss}")


@case
def static_offline(sf):
    st, js = sf.req("/static/plot.js", raw=True)
    expect(st == 200 and b"function plotFigure" in js, "plot.js isn't Signet's renderer")
    for f, kind in (("/static/plot.js", "text/javascript"), ("/static/plotly.min.js", "text/javascript"),
                    ("/static/fonts/b612-mono-latin-400-normal.woff2", "font/woff2")):
        r = urllib.request.urlopen(f"http://localhost:{sf.port}{f}", timeout=60)
        expect(r.headers.get_content_type() == kind, f"{f} served as {r.headers.get_content_type()}")
    for page in ("/", "/test", "/system", "/plot", "/static/starfire_garnet.css"):
        body = sf.req(page, raw=True)[1].decode("utf-8", "replace")
        expect(not re.search(r"(src|href)=[\"']https?://|url\([\"']?https?://|@import", body), f"{page} loads from the network")
    expect(sf.req("/static/../starfire.py", raw=True)[0] == 404, "static served a file outside static/")


@case
def autorun_points(sf):
    pts = [{"seq": 10, "module": "src.sg", "signals": ""},
           {"seq": 20, "module": "double.sg", "signals": "connect(10:src.k1!, double.x)"},
           {"seq": 30, "module": "verdict.py", "signals": "connect(20:status!, verdict.v)"}]
    deps = sf.post("/port_map", {"points": pts}).get("deps", {})
    expect(deps.get("20") == ["10"] and deps.get("30") == ["20"], f"AUTORUN dependencies: {deps}")
    seq = {"10": {"module": "emit.py", "signals": "", "modules": ["emit.py"], "autorun": True},
           "15": {"module": "", "signals": "echo(autorun)\nrun(10)\nfinish", "autorun": True}}
    r = sf.post("/run_module", {"module": "emit.py", "card": "TC-091", "point": "15", "campaign": CAMP,
                                "signals": seq["15"]["signals"], "live": [], "points": seq, "modules": ["emit.py"]})
    expect(r.get("status") == "running", f"sequence: {r}")
    out = sf.finish("15", "TC-091", limit=30)
    expect("autorun = true" in json.dumps(out), f"autorun in a sequence is its point's AUTORUN: {json.dumps(out)[:900]}")
    sf.post("/break_module", {"card": "TC-091", "point": "15"})


@case
def excluded_modules(sf):
    files = {f["name"]: f["excluded"] for f in sf.get("/module_files")["files"]}
    expect(files.get("wiring.sg") is True and files.get("tool.py") is False, f"module files: {files}")
    sf.post("/exclude_module", {"name": "tool.py", "excluded": True})
    expect("tool.py" not in sf.get("/list_modules")["modules"], "exclude didn't take tool.py out")
    sf.post("/exclude_module", {"name": "tool.py", "excluded": False})
    expect("tool.py" in sf.get("/list_modules")["modules"], "include didn't bring it back")
    with open(os.path.join(sf.mods, ".starfireignore"), encoding="utf-8") as f:
        expect("wiring.sg" in f.read(), "a hand-written line was lost")


@case
def sfx_sources_and_verify(sf):
    card = {"id": "TC-092", "points": [{"seq": 10, "module": "scale.py", "signals": "connect(2.0, scale.x)"}]}
    sx = sf.post("/export/sfx", {"card": card, "campaign": CAMP, "live": [], "sources": True})
    expect("scale" in sx.get("sources", {}) and "signals.y" in sx["sources"]["scale"], f"sources: {list(sx)}")
    expect("sources" not in sf.post("/export/sfx", {"card": card, "campaign": CAMP, "live": []}), "sources without the tick")
    r = sf.run("scale.py", 10, "connect(2.0, scale.x)", card="TC-092")
    expect(r.get("status") == "complete", f"scale.py: {r.get('status')}")
    st, html = sf.req("/export/report/print", {"card": card, "campaign": CAMP}, raw=True)
    html = html.decode()
    v = sf.post("/verify_report", {"html": html})
    expect(v["sha256"] == "matches" and v["manifests"] >= 1 and v["validate"] == "not checked", f"verify: {v}")
    v = sf.post("/verify_report", {"html": html.replace("Test points", "Test p0ints", 1)})
    expect(v["sha256"] == "changed", f"an edited report: {v}")


@case
def campaign_rows_without_seq(sf):
    # A hand-written campaign may leave out its tests' seq: each row takes its place in the list
    camp = {"id": "SC-950", "title": "No seq", "tests": [{"test_id": "TC-951"}, {"test_id": "TC-952"}],
            "ancillary_tests": [{"test_id": "TC-953"}]}
    for path in ("/save_campaign", "/vcrm", "/export/campaign/print", "/export/campaign/docx"):
        code, body = sf.req(path, camp, raw=True)
        expect(code == 200, f"{path} on rows without seq: {code} {str(body)[:120]}")
    with open(os.path.join(sf.cwd, "SC-950.camp"), encoding="utf-8") as f:
        saved = json.load(f)
    expect([t["seq"] for t in saved["tests"]] == [1, 2] and saved["ancillary_tests"][0]["seq"] == 1,
           f"seq as saved: {saved['tests']}")


@case
def garnet_flag(sf):
    proj = tempfile.mkdtemp(prefix="garnet-")
    two = Starfire(sf.cmd + ["--garnet"], proj)
    try:
        expect(b"<html data-garnet>" in two.req("/", raw=True)[1], "--garnet doesn't mark the pages")
    finally:
        two.stop()
    expect(b"data-garnet" not in sf.req("/", raw=True)[1], "garnet without --garnet")
    expect(b"--garnet" not in subprocess.run(sf.cmd + ["--help"], capture_output=True).stdout, "--garnet in --help")


# ---- Subsystems (5.1.9): some points of a built System, drawn with its runs ----

def _sub(sf, card, pts):
    return sf.req("/system_graph", {"card": card, "campaign": CAMP, "live": [], "points": pts})


@case
def subsystem_chain(sf):
    card = {"id": CARD, "points": [{"seq": 10, "module": "emit.py"},
                                   {"seq": 20, "module": "double.sg", "signals": "connect(10:emit.value!, double.x)"},
                                   {"seq": 30, "module": "scale.py", "signals": "connect(20:double.y!, scale.x)"}]}
    st, g = _sub(sf, card, ["30", "10", "20"])
    expect(st == 200 and g["system"] == "SB-001" and g["points"] == ["10", "20", "30"] and g["parent"] == "SY-001" and len(g["lines"]) == 2
           and "<svg" in g["svg"], f"10, 20, 30: {st} {g.get('error') or (g['system'], len(g['lines']))}")
    st, g = _sub(sf, card, ["20", "30"])
    expect(st == 200 and {b["label"].split(":")[0] for b in g["boxes"]} == {"20", "30"} and len(g["lines"]) == 1, f"20, 30 keeps only its own lines: {g}")
    st, g = _sub(sf, card, ["10", "30"])
    expect(st == 400 and g["error"] == "point 30 isn't connected to point 10 through Signals between the subsystem's points",
           f"10 and 30 without 20: {st} {g}")
    st, g = _sub(sf, card, ["20"])
    expect(st == 400 and "two or more" in g["error"], f"one point: {st} {g}")


@case
def subsystem_fan_in_and_bus(sf):
    card = {"id": CARD, "points": [{"seq": 10, "module": "emit.py"}, {"seq": 20, "module": "emit.py"},
                                   {"seq": 30, "module": "scale.py", "signals": "connect(10:emit.value!, scale.x)\nconnect(20:emit.value!, scale.g)"}]}
    st, g = _sub(sf, card, ["10", "20", "30"])
    expect(st == 200 and len(g["lines"]) == 2, f"a fan-in is a subsystem: {st} {g.get('error')}")
    st, g = _sub(sf, card, ["10", "20"])
    expect(st == 400 and "point 20 isn't connected" in g["error"], f"10 and 20 meet only at 30: {st} {g}")
    bus = {"id": CARD, "points": [{"seq": 10, "module": "emit.py"}, {"seq": 20, "module": "scale.py", "signals": "connect(multiplex(10:emit.value!), scale.x)"}]}
    st, g = _sub(sf, bus, ["10", "20"])
    expect(st == 200 and any(b["kind"] == "bus" for b in g["boxes"]) and len(g["lines"]) == 2, f"through a bus: {st} {g.get('error') or g['lines']}")


@case
def subsystem_icon_saved(sf):
    card = {"id": "TC-051", "points": [{"seq": 10, "subsystem": True}, {"seq": 20}]}
    expect(sf.post("/save", card).get("saved"), "card not saved")
    back = json.loads(sf.req("/load?file=TC-051.test", raw=True)[1])
    expect([p["subsystem"] for p in back["points"]] == [True, False], f"subsystem icons: {back['points']}")
    page = sf.req("/test", raw=True)[1].decode()
    expect('data-act="subsystem"' in page and 'id="buildSubsystemBtn"' in page, "no subsystem icon or BUILD SUBSYSTEM")
    expect("openSubsystemTab" in sf.req("/", raw=True)[1].decode(), "the campaign page can't open SB- tabs")
    expect('(g.points ? ` [${g.points.join(", ")}]` : "")' in sf.req("/system", raw=True)[1].decode(), "SB- header isn't SB-001 | TC-001 [10, 20, 30]")



@case
def subsystem_sfx(sf):
    card = {"id": CARD, "points": [{"seq": 10, "module": "emit.py"},
                                   {"seq": 20, "module": "double.sg", "signals": "connect(10:emit.value!, double.x)"},
                                   {"seq": 30, "module": "scale.py", "signals": "connect(20:double.y!, scale.x)"}]}
    st, sx = sf.req("/export/sfx", {"card": card, "campaign": CAMP, "live": [], "points": ["30", "20"]})
    sub = sx.get("starfire", {}).get("subsystem", {})
    expect(st == 200 and sorted(sx["modules"]) == ["double", "scale"] and sub.get("id") == "SB-001" and sub.get("points") == [20, 30]
           and sub.get("open_inputs") == ["double.x"], f"SB .sfx: {st} {sx.get('error') or (sorted(sx['modules']), sub)}")
    st, g = sf.req("/system_view", sx)
    expect(st == 200 and g["system"] == "SB-001" and g["points"] == ["20", "30"] and "<svg" in g.get("svg", ""), f"SB .sfx reopens: {st} {g.get('system')}")
    st, sx = sf.req("/export/sfx", {"card": card, "campaign": CAMP, "live": [], "points": ["10", "30"]})
    expect(st == 400 and "isn't connected" in sx.get("error", ""), f"an unconnected SB .sfx: {st} {sx}")
    page = sf.req("/system", raw=True)[1].decode()
    expect("subPoints.length ? {points: subPoints}" in page, "SB- tab doesn't export its points")


# ---- Garnet 5.3: Flag, Calculator, Jira and the + button are gone; files from 5.2 still open ----

@case
def garnet53_old_files(sf):
    camp = {"id": "SC-053", "title": "Old", "jira_epic_key": "PROJ-1", "tests": [{"seq": 1, "test_id": "TC-053", "title": ""}]}
    expect(sf.post("/save_campaign", camp).get("saved"), "a .camp with jira_epic_key isn't saved")
    back = json.loads(sf.req("/load?file=SC-053.camp", raw=True)[1])
    expect(back["id"] == "SC-053" and "jira_epic_key" not in back, f"jira_epic_key kept: {sorted(back)}")
    card = {"id": "TC-053", "old_key": 1, "points": [{"seq": 10, "flagged": True, "files": ["a.txt", "a.sig"]}]}
    expect(sf.post("/save", card).get("saved"), "a .test with flagged isn't saved")
    back = json.loads(sf.req("/load?file=TC-053.test", raw=True)[1])
    expect("flagged" not in back["points"][0] and back["points"][0]["files"] == ["a.txt", "a.sig"] and "old_key" not in back,
           f"old card: {back}")


@case
def garnet53_removed(sf):
    page = sf.req("/test", raw=True)[1].decode()
    for gone in ('data-act="flag"', 'data-act="calc"', 'data-act="jira"', 'data-act="addfile"', "JIRA_AVAILABLE", "__JIRA"):
        expect(gone not in page, f"{gone} still on the card page")
    expect('data-act="capture"' in page and "previewOpenIndex === i ?" in page, "CAPTURE isn't in the camera panel")
    expect('.filter(fn => fn.endsWith(".sig"))' in page, "non-Signal file chips still shown")
    expect("jira" not in sf.req("/", raw=True)[1].decode().lower(), "Jira on the campaign page")
    for path in ("/calc", "/create_jira_ticket", "/add_card_file"):
        st, _ = sf.req(path, {})
        expect(st == 404, f"{path} answers {st}")
    info = json.loads(sf.req("/info", raw=True)[1])
    expect(re.fullmatch(r"\d+\.\d+\.\d+|\?", info.get("version", "")) is not None, f"/info version: {info}")

# ---- Hliuth (5.1.0): Starfire finds an installed hlc (0.1.3 or later); tests/fixtures/hlc stands in for it ----
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
WINDOWS = os.name == "nt"


def _hlc_app(sf, name, beside=False):
    """A second copy of Starfire in its own folder, with twice.hl (and the stand-in hlc, if beside) in its modules folder."""
    app = os.path.join(os.path.dirname(sf.cwd), name)
    mods = os.path.join(app, "dist")
    os.makedirs(mods)
    if sf.frozen:
        shutil.copy(sf.cmd[0], app)
        cmd = [os.path.join(app, os.path.basename(sf.cmd[0]))]
    else:
        src = os.path.dirname(sf.cmd[1])
        shutil.copytree(os.path.join(src, "static"), os.path.join(app, "static"))
        for f in ("starfire.py", "signet.py"):
            shutil.copy(os.path.join(src, f), app)
        cmd = [sys.executable, os.path.join(app, "starfire.py")]
    with open(os.path.join(mods, "twice.hl"), "w", encoding="utf-8", newline="\n") as f:
        f.write(MODULES["twice.hl"])
    if beside:
        for f in ("hlc", "hlc.cmd"):
            shutil.copy(os.path.join(FIXTURES, f), mods)
    cwd = os.path.join(app, "cwd")
    os.makedirs(cwd)
    return cmd, cwd


def _hlc_run(cmd, cwd, env, extra=()):
    two = Starfire(cmd + list(extra), cwd, env=env)
    try:
        return two.run("twice.hl", 40, "connect(21.0, twice.x)")
    finally:
        two.stop()


def _built(r):
    # The check passed and Signet built twice.hl. The stand-in's program says nothing, so only POSIX runs it to the end.
    expect("needs Hliuth hlc" not in r.get("error", ""), f"hlc refused: {r}")
    if not WINDOWS:
        expect(r.get("status") == "complete", f"twice.hl with the stand-in hlc: {r.get('status')} {r.get('error', '')}")


@case
def hlc_on_path(sf):
    cmd, cwd = _hlc_app(sf, "hlc-path")
    path = FIXTURES + os.pathsep + os.environ.get("PATH", "")
    _built(_hlc_run(cmd, cwd, {"PATH": path, "STUB_HLC_VERSION": "0.1.3"}))


@case
def hlc_too_old(sf):
    cmd, cwd = _hlc_app(sf, "hlc-old")
    r = _hlc_run(cmd, cwd, {"PATH": FIXTURES + os.pathsep + os.environ.get("PATH", ""), "STUB_HLC_VERSION": "0.1.2"})
    expect(r.get("status") == "failed" and r.get("error") == "twice.hl needs Hliuth hlc 0.1.3 or later on PATH (found 0.1.2)",
           f"an old hlc: {r}")


@case
def hlc_setting(sf):
    if shutil.which("hlc"):
        raise Skip("an hlc is on PATH")
    hlc = os.path.join(FIXTURES, "hlc.cmd" if WINDOWS else "hlc")
    cmd, cwd = _hlc_app(sf, "hlc-flag")
    _built(_hlc_run(cmd, cwd, {}, ["--hlc", hlc]))
    cmd, cwd = _hlc_app(sf, "hlc-env")
    _built(_hlc_run(cmd, cwd, {"STARFIRE_HLC": hlc}))


@case
def hlc_beside_modules(sf):
    if shutil.which("hlc"):
        raise Skip("an hlc is on PATH")
    cmd, cwd = _hlc_app(sf, "hlc-beside", beside=True)
    _built(_hlc_run(cmd, cwd, {}))


@case
def hlc_real(sf):
    if not shutil.which("hlc"):
        raise Skip("no hlc on PATH")
    hello = os.path.join(sf.mods, "hello.hl")
    shutil.copy(os.path.join(FIXTURES, "hello.hl"), hello)
    try:
        r = sf.run("hello.hl", 41, "connect(41.0, hello.x)")
        expect(r.get("status") == "complete", f"hello.hl: {r.get('status')} {r.get('error', '')}")
        expect(sig(sf, f"{CAMP}-{CARD}-41-hello.y.sig").get("text") == "42.0", "hello.hl: 42.0 not passed")
    finally:
        os.remove(hello)


@case
def hliuth_cyan(sf):
    css = sf.req("/static/starfire_garnet.css", raw=True)[1].decode()
    root = css[css.index(":root"):css.index("}", css.index(":root"))]
    expect("--hl:#35D6E6" in root.replace(" ", ""), "Hliuth isn't cyan in Dark")
    expect(".mod-hl { color: var(--hl); }" in css and '.pin-btn[data-kind="hl"]' in css, "Hliuth's colour isn't used")
    for page in ("/", "/test"):
        expect('".hl": "hl"' in sf.req(page, raw=True)[1].decode(), f"{page} doesn't mark .hl as Hliuth")


@case
def tetra_theme(sf):
    css = sf.req("/static/starfire_garnet.css", raw=True)[1].decode()
    block = css[css.index('html[data-ink="tetra"]:not([data-theme]) {'):]
    block = block[:block.index("}")].replace(" ", "")
    for c in ("--bg:#060B16", "--ebl:#FFB000", "--gb:#02B7AA", "--bl:#20A1D8", "--magenta:#FF00FF"):
        expect(c in block, f"Tetra lacks {c}")
    expect('["tetra", "Tetra"]' in sf.req("/", raw=True)[1].decode(), "THEME doesn't cycle to Tetra")
    for page in ("/", "/test", "/system", "/plot"):
        expect('if (v === "tetra") r.ink = v;' in sf.req(page, raw=True)[1].decode(), f"{page} doesn't apply Tetra")



@case
def signet_at_repo_root(sf):
    # 5.3.3: starfire.py in garnet/ runs in place and finds signet.py at the repo root
    root = os.path.dirname(os.path.dirname(sf.target))
    if sf.frozen or os.path.isfile(os.path.join(os.path.dirname(sf.target), "signet.py")) \
            or not os.path.isfile(os.path.join(root, "signet.py")):
        raise Skip("from source in the repo only")
    cwd = os.path.join(os.path.dirname(sf.cwd), "in-place")
    os.makedirs(cwd)
    two = Starfire([sys.executable, sf.target], cwd)
    try:
        expect(b"const SIGNET_AVAILABLE = true" in two.req("/test", raw=True)[1], "starfire.py in garnet/ didn't find the root's signet.py")
    finally:
        two.stop()

@case
def signet_version_named(sf):
    # The bundled signet.py, SIGNET.md and the README name one Signet (5.1.0 and 5.1.1 named one they didn't bundle)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the repo root
    read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()
    ver = re.search(r'^VERSION = "([^"]+)"', read("signet.py"), re.M).group(1)
    expect(f"({ver})" in read("SIGNET.md").splitlines()[2], f"SIGNET.md isn't Signet {ver}'s README")
    readme = read("README.md")
    new = readme.split("## What's new", 2)[1].split("\n## ", 1)[0]           # this release's section, not the history
    row = re.search(r"^\| `signet.py` \|.*$", readme, re.M).group(0)
    named = re.findall(r"Signet [^|\n]*?\(?(\d[\w.]+)\)?,? built in", new + "\n" + row)
    expect(named and all(v == ver for v in named), f"README names Signet {sorted(set(named))} built in; signet.py is {ver}")


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    args = sys.argv[1:]
    only = args[args.index("-k") + 1] if "-k" in args else ""
    target = os.path.abspath(args[0])
    work = tempfile.mkdtemp(prefix="starfire-regress-")
    frozen = not target.endswith(".py")
    if frozen:
        prog = os.path.join(work, "app")        # the binary in a project folder, modules beside it
        os.makedirs(prog)
        shutil.copy(target, prog)
        mods, cmd = prog, [os.path.join(prog, os.path.basename(target))]
    else:
        src, prog = os.path.dirname(target), os.path.join(work, "app")
        shutil.copytree(os.path.join(src, "static"), os.path.join(prog, "static"))
        shutil.copy(os.path.join(src, "starfire.py"), prog)
        beside = os.path.join(src, "signet.py")   # else the repo root's, as starfire.py finds it
        shutil.copy(beside if os.path.isfile(beside) else os.path.join(src, os.pardir, "signet.py"), prog)
        mods, cmd = os.path.join(prog, "dist"), [sys.executable, os.path.join(prog, "starfire.py")]
        os.makedirs(mods)
    for name, text in MODULES.items():
        with open(os.path.join(mods, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    cwd = os.path.join(work, "cwd")
    os.makedirs(cwd)
    print(f"target {target}\nwork   {work}", flush=True)
    sf = Starfire(cmd, cwd)
    sf.mods, sf.frozen, sf.target = mods, frozen, os.path.abspath(target)
    passed = failed = skipped = 0
    try:
        for fn in results:
            if only and only not in fn.__name__:
                continue
            t0 = time.monotonic()
            try:
                fn(sf)
                passed += 1
                print(f"PASS {fn.__name__} ({time.monotonic() - t0:.1f} s)", flush=True)
            except Skip as e:
                skipped += 1
                print(f"SKIP {fn.__name__}: {e}", flush=True)
            except Exception as e:
                failed += 1
                print(f"FAIL {fn.__name__}: {type(e).__name__}: {e}", flush=True)
    finally:
        sf.stop()
        if failed:
            with open(os.path.join(cwd, "server.log"), encoding="utf-8") as f:
                print("---- server log (last 60 lines) ----\n" + "".join(f.readlines()[-60:]))
    print(f"\n{passed} passed, {failed} failed, {skipped} skipped")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
