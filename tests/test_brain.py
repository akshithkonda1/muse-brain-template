"""Tests for Muse Brain — stdlib-only smoke tests for a fresh download.

These are the "does a stranger's download actually work?" checks.
They run against the repo they live in (private brain or public
template), so they assert shapes, not specific counts: at least one
note, zero broken links, ML that runs stdlib-only, a memory map that
generates and matches the file set.

Run:  pytest            (CI runs this on every push to main)
   or python3 -m pytest
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_scan_finds_notes_with_no_broken_links():
    import scan

    notes = scan.scan_notes()
    assert len(notes) >= 1
    _, broken, _orphans = scan.build_graph(notes)
    assert broken == []


def test_ml_search_runs_stdlib_only():
    from ml.search import Index, load_corpus

    docs = load_corpus()
    assert len(docs) >= 1
    idx = Index(docs)
    # A query made of words that exist in the corpus must rank something.
    common = docs[0]["tokens"][0] if docs[0]["tokens"] else "brain"
    results = idx.search(common)
    assert len(results) >= 1
    assert idx.clusters()  # at least one cluster, even for 3 notes


def test_dup_check_clean():
    proc = subprocess.run(
        [sys.executable, "scripts/dup-check.py"],
        cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout


def test_memory_map_generates_and_matches(tmp_path):
    work = tmp_path / "brain-copy"
    shutil.copytree(ROOT, work,
                    ignore=shutil.ignore_patterns(".git", "__pycache__",
                                                  ".cache", "dist"))
    proc = subprocess.run(
        [sys.executable, "scripts/memory-map.py"],
        cwd=work, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    mmap = work / "MEMORY-MAP.md"
    assert mmap.exists()
    text = mmap.read_text(encoding="utf-8")
    assert "0 broken" in text
    # Every note file on disk appears in the map.
    for note in (work / "notes").glob("*.md"):
        assert note.stem in text


def test_package_builds_clean_zip(tmp_path):
    proc = subprocess.run(
        [sys.executable, "scripts/package.py"],
        cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    zips = list((ROOT / "dist").glob("*.zip"))
    assert zips, "package.py wrote no zip"
    import zipfile

    names = zipfile.ZipFile(zips[0]).namelist()
    assert "MUSE.md" in names and "scan.py" in names
    assert not any(n.startswith(".git/") or n == "SCRUB-REPORT.md"
                   or ".cache" in n or n.endswith((".npz", ".pkl"))
                   for n in names)


def test_dashboard_is_offline_polished_app():
    """dashboard.html is the real UI: embedded data, no external assets."""
    import json as _json

    proc = subprocess.run(
        [sys.executable, "scan.py"],
        cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    html = (ROOT / "dashboard.html").read_text(encoding="utf-8")
    assert "/*__BRAIN_JSON__*/" not in html  # placeholder replaced by data
    assert "const BRAIN =" in html
    assert 'src="http' not in html and "href=\"http" not in html
    for marker in ('id="graph"', 'id="q"', 'id="reader"',
                   'id="tagChips"', 'id="clusterList"', 'data-theme'):
        assert marker in html, marker
    start = html.index("const BRAIN = ") + len("const BRAIN = ")
    data, _ = _json.JSONDecoder().raw_decode(html[start:])
    assert len(data["notes"]) >= 1
    assert len(data["positions"]) == len(data["notes"])
    assert data["clusters"] is not None and data["idf"]


def test_app_api_serves_search_and_notes():
    """The stdlib app server answers /api/search, /api/notes, 404s."""
    import socket
    import time
    import urllib.request

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "app/app.py", "--port", str(port), "--no-browser"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 10
        while True:
            try:
                with urllib.request.urlopen(base + "/", timeout=2) as r:
                    assert r.status == 200
                    break
            except Exception:
                if time.time() > deadline:
                    raise AssertionError("app server did not start:\n"
                                         + (proc.stdout.read() or ""))
                time.sleep(0.3)
        import json as _json
        with urllib.request.urlopen(base + "/api/search?q=brain") as r:
            body = _json.load(r)
        assert body["results"], "search returned nothing"
        stem = body["results"][0]["stem"]
        with urllib.request.urlopen(base + f"/api/notes/{stem}") as r:
            note = _json.load(r)
        assert note["stem"] == stem and len(note["text"]) > 0
        try:
            urllib.request.urlopen(base + "/api/notes/no-such-note")
            raise AssertionError("expected 404 for unknown note")
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        proc.terminate()
        proc.wait(timeout=5)


# --- Login + "what Muse knows" (added Nov 10) ------------------------

HONEST_NOTICE = "no public Muse / Meta sign-in endpoint"


def _dashboard_data():
    import json as _json

    subprocess.run([sys.executable, "scan.py"], cwd=ROOT,
                   capture_output=True, text=True, check=True)
    html = (ROOT / "dashboard.html").read_text(encoding="utf-8")
    start = html.index("const BRAIN = ") + len("const BRAIN = ")
    data, _ = _json.JSONDecoder().raw_decode(html[start:])
    return html, data


def test_knows_payload_in_dashboard():
    """scan.py embeds the knows payload: one topic per note, with sources."""
    _html, data = _dashboard_data()
    knows = data["knows"]
    assert len(knows["topics"]) == len(data["notes"]) >= 1
    assert knows["coverage"]["total"] == len(data["notes"])
    assert knows["areas"], "no areas grouped"
    for topic in knows["topics"]:
        assert topic["excerpt"], topic["stem"]
        assert isinstance(topic["sources"], list)
        assert topic["area_tag"] in {a["tag"] for a in knows["areas"]}


def test_login_gate_markers_in_dashboard():
    """Login gate + knows view are in the generated dashboard."""
    html, _data = _dashboard_data()
    for marker in ("loginGate", "knowsView", "setupLogin",
                   "Sign in with Muse", "What Muse knows",
                   "Everything stays on this device"):
        assert marker in html, marker
    assert HONEST_NOTICE in html


def test_app_api_serves_knows_and_profile():
    """The stdlib app server answers /api/knows and /api/profile."""
    import json as _json
    import socket
    import time
    import urllib.request

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "app/app.py", "--port", str(port), "--no-browser"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 10
        while True:
            try:
                with urllib.request.urlopen(base + "/", timeout=2) as r:
                    assert r.status == 200
                    break
            except Exception:
                if time.time() > deadline:
                    raise AssertionError("app server did not start")
                time.sleep(0.3)
        with urllib.request.urlopen(base + "/api/knows") as r:
            knows = _json.load(r)
        assert len(knows["topics"]) >= 1
        assert knows["coverage"]["total"] == len(knows["topics"])
        with urllib.request.urlopen(base + "/api/profile") as r:
            profile = _json.load(r)
        assert profile["owner"] and isinstance(profile["demo"], bool)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_memory_map_has_knows_section():
    """MEMORY-MAP.md carries the 'What Muse knows' section."""
    text = (ROOT / "MEMORY-MAP.md").read_text(encoding="utf-8")
    assert "What Muse knows" in text
    assert "source trail" in text


def test_profile_file_valid():
    """brain-profile.json is a small, password-free profile."""
    import json as _json

    profile = _json.loads((ROOT / "brain-profile.json").read_text())
    assert profile["owner"] and profile["display_name"]
    assert isinstance(profile["demo"], bool)
    assert "password" not in profile and "secret" not in profile


def test_native_frontends_have_login_and_knows():
    """Swift + React Native Windows carry the same login/knows work."""
    auth = (ROOT / "macos/MuseBrain/AuthView.swift").read_text()
    assert "Sign in with Muse" in auth and HONEST_NOTICE in auth
    store = (ROOT / "macos/MuseBrain/BrainStore.swift").read_text()
    assert "knowsTopics" in store and "knowsAreas" in store
    content = (ROOT / "macos/MuseBrain/ContentView.swift").read_text()
    assert "What Muse knows" in content and "Sign out" in content
    pbx = (ROOT / "macos/MuseBrain.xcodeproj/project.pbxproj").read_text()
    assert "AuthView.swift" in pbx
    login = (ROOT / "windows-app/src/Login.tsx").read_text()
    assert "Sign in with Muse" in login and HONEST_NOTICE in login
    knows = (ROOT / "windows-app/src/KnowsView.tsx").read_text()
    assert "What Muse knows" in knows or "WHAT MUSE KNOWS" in knows
    app = (ROOT / "windows-app/src/App.tsx").read_text()
    assert "LoginScreen" in app and "KnowsView" in app and "Sign out" in app
    brain_ts = (ROOT / "windows-app/src/brain.ts").read_text()
    assert "ProfileData" in brain_ts and "KnowsData" in brain_ts


def test_no_passwords_or_secrets_in_repo():
    """No credential values anywhere: the login stores no passwords."""
    import re

    secret_re = re.compile(
        r"(?i)(api[_-]?key|passwd|client[_-]?secret)\s*[:=]\s*['\"][^'\"]+['\"]")
    bad = []
    for path in ROOT.rglob("*"):
        if ".git" in path.parts or "__pycache__" in path.parts \
                or path.suffix in {".pem", ".key"}:
            if path.is_file() and path.suffix in {".pem", ".key"}:
                bad.append(str(path))
            continue
        if path.is_file() and path.suffix in {
                ".py", ".ts", ".tsx", ".swift", ".json", ".md", ".html"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            if secret_re.search(text):
                bad.append(str(path))
    assert not bad, bad


# --- Muse features + insights + artifact export (Dec 27, 2026) ----

def test_muse_surfaces_modelled_in_knows():
    """Knows groups by Muse surface; zero-note surfaces stay visible."""
    _html, data = _dashboard_data()
    knows = data["knows"]
    keys = [s["key"] for s in knows["surfaces"]]
    assert keys == ["memory", "people", "goals", "spaces", "feed",
                    "connections", "chats", "skills", "automation",
                    "devices"]
    assert sum(s["count"] for s in knows["surfaces"]) == len(knows["topics"])
    assert knows["coverage"]["surfaces_total"] == 10
    for topic in knows["topics"]:
        assert topic["surface"] in keys
        assert topic["quality"] is None or 0 <= topic["quality"] <= 100


def test_frontmatter_surface_wins_over_tags():
    import scan

    meta = scan.parse_frontmatter(
        "---\ntype: goal\nsurface: goals\nstatus: active\n---\n# T\n")
    assert meta == {"type": "goal", "surface": "goals",
                    "status": "active"}
    assert scan.surface_for(meta, ["people"]) == "goals"
    assert scan.surface_for({}, ["spaces"]) == "spaces"
    assert scan.surface_for({}, []) == "memory"
    assert scan.parse_frontmatter("# No frontmatter\n") == {}


def test_ml_insights_report():
    """Entities, quality, bridges, suggested tags, change diffing."""
    from ml.insights import (bridges, build_snapshot, diff_snapshots,
                             entities_across, extract_entities,
                             insights_report, quality_scores)
    from ml.search import Index, load_corpus
    from collections import defaultdict

    docs = load_corpus()
    idx = Index(docs)
    incoming = defaultdict(list)
    stems = {d["stem"] for d in docs}
    for d in docs:
        for t in d["links"]:
            if t in stems:
                incoming[t].append(d["stem"])
    report = insights_report(docs, idx, incoming)
    assert report["summary"]["notes"] == len(docs)
    assert 0 <= report["summary"]["source_coverage_pct"] <= 100
    assert set(report["quality"]) == stems
    for b in report["bridges"]:
        assert 0 < b["betweenness"] <= 1
    assert extract_entities("Met Jordan Lee in Springfield. NOT this.")
    assert "NOT" not in extract_entities("NOT a name. Jordan Lee was.")
    snap = build_snapshot(docs)
    assert diff_snapshots(snap, snap)["changed"] == []
    changed = dict(snap)
    first = sorted(snap)[0]
    changed[first] = {**snap[first], "sha256": "0" * 64}
    assert diff_snapshots(snap, changed)["changed"] == [first]
    assert entities_across(docs) is not None
    assert quality_scores(docs, incoming)
    assert bridges(docs) is not None


def test_export_artifact_standalone(tmp_path):
    """Clone-and-export: one offline HTML artifact + manifest."""
    import json as _json

    proc = subprocess.run(
        [sys.executable, "scripts/export-artifact.py",
         "--out", str(tmp_path)],
        cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    artifact = tmp_path / "muse-brain-artifact.html"
    html = artifact.read_text(encoding="utf-8")
    assert "const BRAIN =" in html
    assert 'src="http' not in html and 'href="http' not in html
    assert "Muse surfaces" in html and "What Muse knows" in html
    assert "Export artifact" in html
    manifest = _json.loads(
        (tmp_path / "artifact-manifest.json").read_text())
    assert manifest["offline"] is True
    assert manifest["external_assets"] == []
    assert manifest["notes"] >= 1
    assert (tmp_path / "ARTIFACT-README.md").exists()


def test_muse_features_docs_templates_skill():
    """Surface docs, templates, and skill ship in both repos."""
    doc = (ROOT / "docs/muse-features.md").read_text()
    for marker in ("Spaces", "Goals", "Feed", "connections",
                   "automations", "export-artifact"):
        assert marker.lower() in doc.lower(), marker
    for name in ("goal", "space", "connection", "idea", "automation"):
        text = (ROOT / f"templates/{name}.md").read_text()
        assert "type:" in text and "surface:" in text, name
    skill = (ROOT / "skills/muse-features/SKILL.md").read_text()
    assert "muse-features" in skill
    claude = (ROOT / "MUSE.md").read_text()
    assert len(claude.splitlines()) <= 200
    assert "muse-features" in claude


def test_native_frontends_have_surfaces():
    """Swift + RNW carry Muse surfaces / quality, same as dashboard."""
    store = (ROOT / "macos/MuseBrain/BrainStore.swift").read_text()
    assert "knowsSurfaces" in store and "func quality" in store
    content = (ROOT / "macos/MuseBrain/ContentView.swift").read_text()
    assert "Muse surfaces" in content
    brain_ts = (ROOT / "windows-app/src/brain.ts").read_text()
    assert "InsightData" in brain_ts and "surfaces" in brain_ts
    knows = (ROOT / "windows-app/src/KnowsView.tsx").read_text()
    assert "MUSE SURFACE" in knows
