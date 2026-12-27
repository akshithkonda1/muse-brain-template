#!/usr/bin/env python3
"""scan.py — the one scan command for Muse Brain (a plain-Markdown second brain).

Template version: no personal data, no repo home assumed.

Walks notes/, extracts tags (#tag) and [[wiki-links]], and regenerates
MAP.md (index by tag, link-graph summary, stats) and dashboard.html
(note tree by tag, counts, recent notes).

Stdlib only. Run from ~/workspace/brain/:

    python3 scan.py

Outputs are overwritten each run. MAP.md is generated — never edit by hand.
"""

import html
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

BRAIN = Path(__file__).resolve().parent
NOTES_DIR = BRAIN / "notes"
MAP_PATH = BRAIN / "MAP.md"
DASH_PATH = BRAIN / "dashboard.html"

CANONICAL_TAGS = [
    "brain", "notes", "projects", "journal",
    "people", "places", "ideas", "goals", "money",
    # Muse surfaces (docs/muse-features.md): the brain models what
    # Muse can build, track, share, and automate — not just facts.
    "spaces", "feed", "connections", "automation",
    "devices", "chats", "skills", "connectors",
]

# Muse's surfaces, as brain areas. A note joins a surface by its
# frontmatter `surface:` / `type:` first, then by tag. See
# docs/muse-features.md for what each surface is and what a note
# about it should capture. Order = display order.
MUSE_SURFACES = [
    ("memory", "Memory & topics", "Durable facts, preferences, boundaries"),
    ("people", "People & groups", "Relationship pages, ranked by closeness"),
    ("goals", "Goals & tracking", "Outcomes, subgoals, tracked commitments"),
    ("spaces", "Spaces & library", "Built pages, apps, documents — live state"),
    ("feed", "Feed & ideas", "The brief, taste, acted-on ideas"),
    ("connections", "Connections & sharing", "Muse Network, sharing rules"),
    ("chats", "Chats & channels", "Main chat, side chats, messaging channels"),
    ("skills", "Skills & connectors", "Playbooks and services Muse can reach"),
    ("automation", "Automations & proactivity", "Crons, hooks, proactive editions"),
    ("devices", "Devices & surfaces", "Paired devices, apps, widgets, voice"),
]
SURFACE_BY_TAG = {
    "people": "people", "goals": "goals", "spaces": "spaces",
    "feed": "feed", "ideas": "feed", "connections": "connections",
    "chats": "chats", "skills": "skills", "connectors": "skills",
    "automation": "automation", "devices": "devices",
    "brain": "memory", "notes": "memory", "journal": "memory",
    "projects": "spaces", "money": "goals", "places": "memory",
}
SURFACE_BY_TYPE = {
    "goal": "goals", "tracked-item": "goals", "space": "spaces",
    "artifact": "spaces", "feed-brief": "feed", "idea": "feed",
    "person": "people", "group": "people", "connection": "connections",
    "side-chat": "chats", "chat": "chats", "connector": "skills",
    "skill": "skills", "automation": "automation", "cron": "automation",
    "hook": "automation", "device": "devices", "memory-fact": "memory",
    "topic": "memory", "project": "spaces",
}

TAG_RE = re.compile(r"#([A-Za-z][A-Za-z0-9_-]*)")
LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]]*)?(?:\|[^\]]*)?\]\]")
TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def parse_frontmatter(text):
    """Optional `--- key: value ---` header: type/surface/status/...

    Plain `key: value` lines only (no YAML library, no nesting) —
    enough for a note to declare what kind of Muse object it is.
    Returns {} when absent. See templates/ for the shapes.
    """
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, _, value = line.partition(":")
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return meta


def surface_for(meta, tags):
    """Which Muse surface a note belongs to (frontmatter wins)."""
    meta = meta or {}
    for key in ("surface", "type"):
        value = str(meta.get(key, "")).strip().lower()
        if value in SURFACE_BY_TYPE:
            return SURFACE_BY_TYPE[value]
        if value in {s[0] for s in MUSE_SURFACES}:
            return value
    for tag in tags or []:
        if tag in SURFACE_BY_TAG:
            return SURFACE_BY_TAG[tag]
    return "memory"


def normalize_target(raw: str) -> str:
    """Normalize a [[link]] target to a notes/ filename stem."""
    target = raw.strip().lower().replace(" ", "-")
    return target


def scan_notes():
    """Read every note; return list of dicts with title/tags/links/mtime."""
    notes = []
    for path in sorted(NOTES_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title_match = TITLE_RE.search(text)
        title = title_match.group(1) if title_match else path.stem
        tags = sorted(set(TAG_RE.findall(text)))
        raw_links = LINK_RE.findall(text)
        links = sorted(set(normalize_target(t) for t in raw_links))
        meta = parse_frontmatter(text)
        notes.append({
            "stem": path.stem,
            "file": path.name,
            "title": title,
            "tags": tags,
            "links": links,
            "mtime": path.stat().st_mtime,
            "meta": meta,
            "surface": surface_for(meta, tags),
        })
    return notes


def build_graph(notes):
    """Incoming links per stem; broken links; orphans."""
    stems = {n["stem"] for n in notes}
    incoming = defaultdict(list)
    broken = []
    for note in notes:
        for target in note["links"]:
            if target in stems:
                incoming[target].append(note["stem"])
            else:
                broken.append((note["stem"], target))
    orphans = [
        n["stem"] for n in notes
        if not n["links"] and not incoming.get(n["stem"])
    ]
    return incoming, sorted(set(broken)), sorted(orphans)


def render_map(notes, tag_counts, incoming, broken, orphans, now):
    """Render MAP.md."""
    total_links = sum(len(n["links"]) for n in notes)
    lines = []
    lines.append("# MAP — index of the brain")
    lines.append("")
    lines.append(f"_Generated by `scan.py` on {now}. Do not edit by hand — "
                 "re-run `python3 scan.py`._")
    lines.append("")
    lines.append("## Stats")
    lines.append("")
    lines.append(f"- Notes: **{len(notes)}**")
    lines.append(f"- Links: **{total_links}** "
                 f"({sum(len(v) for v in incoming.values())} resolved, "
                 f"{len(broken)} broken)")
    lines.append(f"- Orphans (no links in or out): **{len(orphans)}**")
    lines.append("")
    lines.append("| Tag | Notes |")
    lines.append("| --- | ---: |")
    for tag in CANONICAL_TAGS:
        lines.append(f"| #{tag} | {tag_counts.get(tag, 0)} |")
    other_tags = sorted(
        t for t in tag_counts if t not in CANONICAL_TAGS
    )
    for tag in other_tags:
        lines.append(f"| #{tag} (non-canonical) | {tag_counts[tag]} |")
    lines.append("")
    lines.append("## Index by tag")
    lines.append("")
    by_tag = defaultdict(list)
    for note in notes:
        for tag in note["tags"]:
            by_tag[tag].append(note)
    for tag in CANONICAL_TAGS + other_tags:
        tagged = by_tag.get(tag, [])
        if not tagged:
            continue
        lines.append(f"### #{tag} ({len(tagged)})")
        lines.append("")
        for note in tagged:
            lines.append(f"- [{note['title']}](notes/{note['file']})")
        lines.append("")
    lines.append("## Link graph")
    lines.append("")
    lines.append("Most-linked notes (linked from the most other notes):")
    lines.append("")
    ranked = sorted(
        notes, key=lambda n: len(incoming.get(n["stem"], [])), reverse=True
    )
    for note in ranked[:10]:
        count = len(incoming.get(note["stem"], []))
        if count == 0:
            break
        lines.append(f"- [{note['title']}](notes/{note['file']}) — "
                     f"{count} incoming, {len(note['links'])} outgoing")
    lines.append("")
    if orphans:
        lines.append("### Orphans")
        lines.append("")
        for stem in orphans:
            note = next(n for n in notes if n["stem"] == stem)
            lines.append(f"- [{note['title']}](notes/{note['file']})")
        lines.append("")
    if broken:
        lines.append("### Broken links")
        lines.append("")
        for source, target in broken:
            lines.append(f"- `{source}` links to `[[{target}]]` — "
                         "no such note")
        lines.append("")
    lines.append("## All notes")
    lines.append("")
    for note in notes:
        tags = " ".join(f"#{t}" for t in note["tags"])
        lines.append(f"- [{note['title']}](notes/{note['file']}) {tags}")
    lines.append("")
    return "\n".join(lines)


def build_search_data(notes):
    """BM25 index data for the dashboard: idf, per-doc term counts, avgdl.

    Reuses ml/search.py when importable so the browser ranking matches
    the Python tool exactly; falls back to a small local computation.
    """
    docs = []
    for folder in ("notes", "wiki"):
        d = BRAIN / folder
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.md")):
            if path.name == "README.md":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            title_m = TITLE_RE.search(text)
            _tags = sorted(set(TAG_RE.findall(text)))
            _meta = parse_frontmatter(text)
            docs.append({
                "stem": path.stem,
                "file": str(path.relative_to(BRAIN)),
                "title": title_m.group(1) if title_m else path.stem,
                "tags": _tags,
                "links": sorted({normalize_target(t) for t in LINK_RE.findall(text)}),
                "text": text,
                "mtime": path.stat().st_mtime,
                "meta": _meta,
                "surface": surface_for(_meta, _tags),
            })
    try:
        sys.path.insert(0, str(BRAIN))
        from ml.search import Index, tokenize as ml_tokenize

        class _Doc(dict):
            pass

        ml_docs = []
        for d in docs:
            md = _Doc(d)
            md["tokens"] = ml_tokenize(d["text"])
            ml_docs.append(md)
        idx = Index(ml_docs)
        terms = {}
        for d in ml_docs:
            terms[d["stem"]] = {t: c for t, c in d["counts"].items()
                                if t in idx.idf}
        return {
            "docs": docs,
            "idf": {t: round(v, 4) for t, v in idx.idf.items()},
            "terms": terms,
            "avgdl": round(idx.avgdl, 2),
            "clusters": idx.clusters(),
            "suggest": [{"a": s["a"]["stem"], "b": s["b"]["stem"],
                         "cosine": s["cosine"],
                         "shared_tags": s["shared_tags"]}
                        for s in idx.suggest_links()],
            "duplicates": idx.duplicates(),
            "tensions": idx.conflicts(),
            "insights": _insights(ml_docs, idx),
        }
    except Exception:
        # Fallback: plain term counts + idf, no clusters.
        import math as _math
        df = Counter()
        per_doc = {}
        for d in docs:
            toks = [w for w in re.findall(r"[a-z0-9']+",
                                          clean_text(d["text"]).lower())
                    if len(w) > 1]
            counts = Counter(toks)
            per_doc[d["stem"]] = dict(counts)
            for t in counts:
                df[t] += 1
        n = len(docs) or 1
        idf = {t: round(_math.log((n - c + 0.5) / (c + 0.5) + 1), 4)
               for t, c in df.items()}
        avgdl = sum(sum(c.values()) for c in per_doc.values()) / n
        return {"docs": docs, "idf": idf, "terms": per_doc,
                "avgdl": round(avgdl, 2), "clusters": [], "suggest": [],
                "duplicates": [], "tensions": [], "insights": None}


def _insights(docs, idx):
    """ml/insights.py report, or None — insights never block a scan."""
    try:
        from ml.insights import insights_report
        incoming = defaultdict(list)
        stems = {d["stem"] for d in docs}
        for d in docs:
            for target in d.get("links", []):
                if target in stems:
                    incoming[target].append(d["stem"])
        return insights_report(docs, idx, incoming)
    except Exception:
        return None


def clean_text(text: str) -> str:
    """Strip code fences / markdown markup; expand [[links]] to words."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = LINK_RE.sub(lambda m: " " + m.group(1).replace("-", " ") + " ", text)
    text = re.sub(r"[#*`>\[\]()|_]", " ", text)
    return text


def layout_positions(notes, incoming, clusters=None):
    """Deterministic, cluster-aware force layout for the graph view.

    Cluster centres sit on a ring; nodes seed around their own
    cluster's centre, then ~120 iterations of repulsion + link
    springs + a pull toward the cluster centre settle them. Seeded,
    so the same brain always draws the same map. Without clusters
    it falls back to grouping by first tag. Returns
    {stem: [x, y]} in an 800x520 viewBox.
    See docs/design-system.md for the visual rules this serves.
    """
    import random as _random

    rng = _random.Random(7)
    stems = [n["stem"] for n in notes]
    if not stems:
        return {}
    # stem -> cluster index (clusters arrive largest-first, so the
    # index is also the colour rank in docs/design-system.md).
    # Only clusters with 2+ members get their own territory — with
    # 24 clusters in a small brain, singletons would otherwise crowd
    # the ring until every hull overlaps every other. Singletons are
    # parked on the periphery, grouped by first tag.
    cluster_of = {}
    cluster_list = clusters or []
    major = [c for c in cluster_list if len(c.get("members", [])) >= 2]
    for ci, c in enumerate(cluster_list):
        if c not in major:
            continue
        for m in c.get("members", []):
            cluster_of[m] = ci
    if not cluster_list:
        groups = {}
        for n in notes:
            key = (n["tags"] or ["notes"])[0]
            groups.setdefault(key, []).append(n["stem"])
        for gi, key in enumerate(groups):
            for stem in groups[key]:
                cluster_of[stem] = gi
    # Peripheral groups for notes in no major cluster, keyed by tag.
    peripheral = {}
    for n in notes:
        if n["stem"] not in cluster_of:
            key = (n["tags"] or ["notes"])[0]
            peripheral.setdefault(key, []).append(n["stem"])
    group_order = [ci for ci in sorted({cluster_of[s] for s in cluster_of})]
    for gi, key in enumerate(sorted(peripheral)):
        for stem in peripheral[key]:
            cluster_of[stem] = 1000 + gi
    n_clusters = len(group_order) + len(peripheral)
    # Centre for a group: major clusters on the ring, peripheral
    # groups on a wider, fainter orbit.
    def _centre(ci):
        idx = group_order.index(ci) if ci in group_order else 0
        total = max(n_clusters, 1)
        base = (idx / total) * 2 * math.pi
        return (400 + 165 * math.cos(base), 260 + 135 * math.sin(base))
    pos = {}
    for i, stem in enumerate(stems):
        ci = cluster_of.get(stem, 0)
        if ci >= 1000:
            # Peripheral: further out, on the tag group's own arc.
            gi = ci - 1000
            base = ((len(group_order) + gi) / max(n_clusters, 1)) * 2 * math.pi
            cx, cy = 400 + 205 * math.cos(base), 260 + 165 * math.sin(base)
        else:
            cx, cy = _centre(ci)
        a = rng.uniform(0, 2 * math.pi)
        r = 28 + rng.uniform(0, 52)
        pos[stem] = [cx + r * math.cos(a), cy + r * 0.8 * math.sin(a)]
    edges = []
    for n in notes:
        for t in n["links"]:
            if t in pos and t != n["stem"]:
                edges.append((n["stem"], t))
    for _ in range(120):
        forces = {s: [0.0, 0.0] for s in stems}
        for i, a in enumerate(stems):
            for b in stems[i + 1:]:
                dx = pos[a][0] - pos[b][0]
                dy = pos[a][1] - pos[b][1]
                dist = max(20.0, math.hypot(dx, dy))
                f = 900.0 / (dist * dist)
                fx, fy = f * dx / dist, f * dy / dist
                forces[a][0] += fx
                forces[a][1] += fy
                forces[b][0] -= fx
                forces[b][1] -= fy
        for a, b in edges:
            dx = pos[b][0] - pos[a][0]
            dy = pos[b][1] - pos[a][1]
            dist = max(1.0, math.hypot(dx, dy))
            f = (dist - 90) * 0.02
            fx, fy = f * dx / dist, f * dy / dist
            forces[a][0] += fx
            forces[a][1] += fy
            forces[b][0] -= fx
            forces[b][1] -= fy
        for s in stems:
            ci = cluster_of.get(s, 0)
            if ci >= 1000:
                gi = ci - 1000
                base = ((len(group_order) + gi) / max(n_clusters, 1)) * 2 * math.pi
                ccx, ccy = 400 + 205 * math.cos(base), 260 + 165 * math.sin(base)
            else:
                ccx, ccy = _centre(ci)
            # Pull toward the cluster centre, plus a gentle centre pull.
            fx = (ccx - pos[s][0]) * 0.03 + (400 - pos[s][0]) * 0.005 + forces[s][0]
            fy = (ccy - pos[s][1]) * 0.03 + (260 - pos[s][1]) * 0.005 + forces[s][1]
            pos[s][0] = min(770, max(30, pos[s][0] + fx))
            pos[s][1] = min(490, max(30, pos[s][1] + fy))
    # De-overlap pass: node radius is 8 + min(8, degree), so two hubs
    # need ~36px between centres. The link springs pull hubs together;
    # push any overlapping pair apart (half the overlap each), up to
    # 25 passes, deterministic order.
    deg = {n["stem"]: len(n["links"]) + len(incoming.get(n["stem"], [])) for n in notes}
    for _ in range(25):
        moved = False
        for i, a in enumerate(stems):
            for b in stems[i + 1:]:
                need = 8 + min(8, deg.get(a, 0)) + 8 + min(8, deg.get(b, 0)) + 6
                dx = pos[b][0] - pos[a][0]
                dy = pos[b][1] - pos[a][1]
                d = math.hypot(dx, dy) or 0.01
                if d < need:
                    push = (need - d) / 2
                    ux, uy = dx / d, dy / d
                    pos[a][0] = min(770, max(30, pos[a][0] - ux * push))
                    pos[a][1] = min(490, max(30, pos[a][1] - uy * push))
                    pos[b][0] = min(770, max(30, pos[b][0] + ux * push))
                    pos[b][1] = min(490, max(30, pos[b][1] + uy * push))
                    moved = True
        if not moved:
            break
    return {s: [round(x, 1), round(y, 1)] for s, (x, y) in pos.items()}



AREA_LABELS = {
    "people": "People", "projects": "Projects", "money": "Money",
    "goals": "Goals", "places": "Places", "ideas": "Ideas",
    "journal": "Journal", "brain": "Brain & method", "notes": "Notes",
    "spaces": "Spaces & library", "feed": "Feed & ideas",
    "connections": "Connections & sharing",
    "automation": "Automations & proactivity",
    "devices": "Devices & surfaces", "chats": "Chats & channels",
    "skills": "Skills & connectors", "connectors": "Skills & connectors",
}


def load_profile():
    """The signed-in profile for this brain (brain-profile.json).

    Private brain: Akshith. Public template: a clearly-marked Demo
    profile. No secrets in this file — just a display name and a
    demo flag. Missing file = generic fallback, never a crash.
    """
    try:
        import json as _json
        prof = _json.loads((BRAIN / "brain-profile.json").read_text(encoding="utf-8"))
        return {"owner": prof.get("owner", "You"),
                "display_name": prof.get("display_name", prof.get("owner", "You")),
                "demo": bool(prof.get("demo", False))}
    except Exception:
        return {"owner": "You", "display_name": "You", "demo": False}


def _excerpt(text):
    """One-line summary of a note: first substantive paragraph.

    Notes wrap paragraphs across physical lines, so join lines until
    the first blank line — the first line alone is usually a clipped
    half-sentence.
    """
    para = []
    started = False
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            if started:
                break
            continue
        if line.startswith("#") or line.startswith("Tags:"):
            continue
        if line.startswith(">"):
            continue
        started = True
        para.append(line)
    if not para:
        return ""
    line = re.sub(r"\[\[([^\]|#]+)(?:#[^\]]*)?(?:\|[^\]]*)?\]\]",
                  r"\1", " ".join(para))
    line = re.sub(r"[*_`]", "", line)
    return (line[:217] + "\u2026") if len(line) > 220 else line


def _sources(text):
    """Source trail for a note: `Source:` lines + `(per ...)` lines."""
    found = []
    for line in text.split("\n"):
        m = re.match(r"\s*(?:[-*]\s+)?(?:\*\*)?Source:(?:\*\*)?\s+(.+?)\s*$", line)
        if m:
            found.append(m.group(1).strip())
    for m in re.finditer(r"\(per\s+[^)]+\)", text):
        found.append(m.group(0))
    for m in re.finditer(r"\(Source:\s*[^)]+\)", text):
        found.append(m.group(0))
    # De-duplicate, keep order, cap at 3 — the trail, not the text.
    # Sources can wrap across lines in the note; flatten the whitespace
    # so a trail never breaks mid-line in the UI or the map.
    out = []
    for s in found:
        s = " ".join(str(s).split())
        if s not in out:
            out.append(s)
    return out[:3]


def build_knows(docs, incoming, clusters, insights=None):
    """The "What Muse knows" payload: topics + areas + coverage.

    One entry per note/wiki page: title, excerpt, source trail,
    tags/area, degree, cluster, links. Areas group topics by tag.
    Everything here is derived from the real files on disk — no
    invented facts. Used by the dashboard, /api/knows, the Windows
    snapshot, and MEMORY-MAP.md's "What Muse knows" section.
    """
    cluster_of = {}
    for ci, c in enumerate(clusters or []):
        for m in c.get("members", []):
            cluster_of[m] = {"index": ci, "label": c.get("label", "")}
    insights = insights or {}
    quality = insights.get("quality") or {}
    bridge_of = {b["stem"]: b["betweenness"]
                 for b in insights.get("bridges") or []}
    suggested = insights.get("suggested_tags") or {}
    entities_of = defaultdict(list)
    for e in insights.get("entities") or []:
        for stem in e.get("notes", []):
            entities_of[stem].append(e["name"])
    topics = []
    for d in docs:
        stem = d["stem"]
        tags = d.get("tags", [])
        area_tag = tags[0] if tags else "notes"
        topics.append({
            "stem": stem,
            "title": d["title"],
            "tags": tags,
            "area": AREA_LABELS.get(area_tag, area_tag.title()),
            "area_tag": area_tag,
            "excerpt": _excerpt(d.get("text", "")),
            "sources": _sources(d.get("text", "")),
            "source_needed": "[source needed]" in d.get("text", ""),
            "degree": len(d.get("links", [])) + len(incoming.get(stem, [])),
            "links": d.get("links", []),
            "incoming": sorted(incoming.get(stem, [])),
            "cluster": cluster_of.get(stem),
            "surface": surface_for(
                d.get("meta") or parse_frontmatter(d.get("text", "")),
                tags),
            "type": (d.get("meta")
                     or parse_frontmatter(d.get("text", ""))).get(
                         "type", ""),
            "status": (d.get("meta")
                       or parse_frontmatter(d.get("text", ""))).get(
                           "status", ""),
            "quality": (quality.get(stem) or {}).get("quality"),
            "stale": bool((quality.get(stem) or {}).get("stale")),
            "flags": (quality.get(stem) or {}).get("flags", []),
            "bridge": bridge_of.get(stem, 0),
            "entities": entities_of.get(stem, [])[:5],
            "suggested_tags": [x["tag"] for x in suggested.get(stem, [])],
        })
    topics.sort(key=lambda t: -t["degree"])
    areas = []
    for tag in sorted({t["area_tag"] for t in topics}):
        members = [t for t in topics if t["area_tag"] == tag]
        _q = [t["quality"] for t in members if t["quality"] is not None]
        areas.append({
            "tag": tag,
            "label": AREA_LABELS.get(tag, tag.title()),
            "count": len(members),
            "with_source": sum(1 for t in members if t["sources"]),
            "avg_quality": round(sum(_q) / len(_q)) if _q else None,
            "topics": [t["stem"] for t in members[:8]],
        })
    areas.sort(key=lambda a: -a["count"])
    # Muse surfaces: every surface Muse has, with how much of it
    # this brain actually models (0 is honest — a gap, not a guess).
    surfaces = []
    for key, label, blurb in MUSE_SURFACES:
        members = [t for t in topics if t["surface"] == key]
        surfaces.append({
            "key": key, "label": label, "blurb": blurb,
            "count": len(members),
            "with_source": sum(1 for t in members if t["sources"]),
            "topics": [t["stem"] for t in members[:8]],
        })
    _all_q = [t["quality"] for t in topics if t["quality"] is not None]
    return {
        "topics": topics,
        "areas": areas,
        "surfaces": surfaces,
        "coverage": {
            "total": len(topics),
            "with_source": sum(1 for t in topics if t["sources"]),
            "source_needed": sum(1 for t in topics if t["source_needed"]),
            "linked": sum(1 for t in topics if t["degree"] > 0),
            "quiet": sum(1 for t in topics if t["degree"] == 0),
            "source_coverage_pct": round(
                100 * sum(1 for t in topics if t["sources"])
                / len(topics)) if topics else 0,
            "avg_quality": round(sum(_all_q) / len(_all_q))
            if _all_q else None,
            "stale": sum(1 for t in topics if t["stale"]),
            "surfaces_modelled": sum(1 for x in surfaces if x["count"]),
            "surfaces_total": len(surfaces),
        },
    }


def render_dashboard(notes, tag_counts, incoming, broken, orphans, now):
    """Render the polished dashboard.html from app/dashboard-template.html.

    Embeds the whole searchable brain as JSON: note texts, the BM25
    index, clusters, suggestions, orphans, stale flags, and precomputed
    graph positions. Fully offline — no external assets. Falls back
    to the simple generated dashboard if the template is missing.
    """
    template_path = BRAIN / "app" / "dashboard-template.html"
    if not template_path.exists():
        return _render_dashboard_simple(
            notes, tag_counts, incoming, broken, orphans, now)
    data = build_search_data(notes)
    docs = data["docs"]
    now_ts = datetime.now(timezone.utc).timestamp()
    stale = sorted(
        d["stem"] for d in docs
        if (now_ts - d["mtime"]) > 90 * 86400
    )
    brain_json = {
        "generated": now,
        "notes": [{
            "stem": d["stem"],
            "file": d["file"],
            "title": d["title"],
            "tags": d["tags"],
            "links": d["links"],
            "text": d["text"],
            "surface": d.get("surface", "memory"),
            "terms": data["terms"].get(d["stem"], {}),
            "docLen": sum(data["terms"].get(d["stem"], {}).values()) or 1,
        } for d in docs],
        "incoming": {k: sorted(v) for k, v in incoming.items()},
        "clusters": data["clusters"],
        "suggest": data["suggest"],
        "duplicates": data["duplicates"],
        "tensions": data["tensions"],
        "orphans": sorted(orphans),
        "stale": stale,
        "stats": {
            "notes": len(notes),
            "links": sum(len(n["links"]) for n in notes),
            "broken": len(broken),
        },
        "tagCounts": dict(tag_counts),
        "idf": data["idf"],
        "avgdl": data["avgdl"],
        "stop": ("a an the and or of to in on for with is are was were be by "
                 "at as it its this that these those from into over under "
                 "after before not no nor but if then than so such can could "
                 "will would should he she they we you i his her their our "
                 "your my me him them us what which who whom when where why "
                 "how all any both each few more most other some such only "
                 "own same too very just also").split(),
        "positions": layout_positions(docs, incoming, data["clusters"]),
        # Design system (docs/design-system.md): cluster colours are
        # assigned by cluster rank, largest first; node colour is its
        # cluster colour. Hubs are the most-connected notes.
        "clusterColors": ["#7C5CFF", "#14B8A6", "#F59E0B", "#F43F5E",
                          "#0EA5E9", "#10B981", "#F97316", "#6366F1"],
        "clusterIndex": {m: ci for ci, c in enumerate(data["clusters"])
                         for m in c.get("members", [])},
        "profile": load_profile(),
        "knows": build_knows(docs, incoming, data["clusters"],
                             data.get("insights")),
        "insights": data.get("insights"),
        "hubs": sorted(
            ({"stem": d["stem"], "title": d["title"],
              "degree": len(d["links"]) + len(incoming.get(d["stem"], []))}
             for d in docs),
            key=lambda h: -h["degree"])[:8],
        "palette": {
            "accent": "#6C4CF1", "accentDark": "#9B7FF5",
            "bgLight": "#F6F5F1", "bgDark": "#0C0B10",
            "surfaceLight": "#FFFFFF", "surfaceDark": "#16151D",
            "inkLight": "#17141F", "inkDark": "#F4F2FA",
            "mutedLight": "#6F6A7E", "mutedDark": "#A19CB6",
            "warn": "#B45309", "bad": "#C22744",
        },
    }
    payload = json.dumps(brain_json, ensure_ascii=False).replace("</", "<\\/")
    html_text = template_path.read_text(encoding="utf-8")
    html_text = html_text.replace("/*__BRAIN_JSON__*/null", payload)
    return html_text


def _render_dashboard_simple(notes, tag_counts, incoming, broken, orphans, now):
    """Fallback dashboard (no template): stats + tag bars, no JS app."""
    total_links = sum(len(n["links"]) for n in notes)
    max_tag = max(tag_counts.values()) if tag_counts else 1
    recent = sorted(notes, key=lambda n: n["mtime"], reverse=True)[:8]

    def esc(s):
        return html.escape(str(s))

    parts = []
    parts.append("<!DOCTYPE html>")
    parts.append("<html lang=\"en\"><head><meta charset=\"utf-8\">")
    parts.append("<title>Muse Brain — Dashboard</title></head><body>")
    parts.append("<h1>Muse Brain — Dashboard</h1>")
    parts.append(f"<p>Generated by scan.py on {esc(now)}.</p>")
    parts.append(f"<p>{len(notes)} notes, {total_links} links, "
                 f"{len(broken)} broken, {len(orphans)} orphans.</p>")
    parts.append("<h2>Notes by tag</h2>")
    for tag in CANONICAL_TAGS:
        count = tag_counts.get(tag, 0)
        width = int(count / max_tag * 100) if max_tag else 0
        parts.append(f"<div>#{esc(tag)}: {count}</div>")
    parts.append("<h2>Recent notes</h2><ul>")
    for note in recent:
        when = datetime.fromtimestamp(
            note["mtime"], tz=timezone.utc).strftime("%Y-%m-%d")
        parts.append(f"<li>{esc(note['title'])} — {when}</li>")
    parts.append("</ul></body></html>")
    return "\n".join(parts)


def main() -> int:
    if not NOTES_DIR.is_dir():
        print(f"notes/ not found under {BRAIN}", file=sys.stderr)
        return 1
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    notes = scan_notes()
    tag_counts = Counter()
    for note in notes:
        tag_counts.update(note["tags"])
    incoming, broken, orphans = build_graph(notes)

    MAP_PATH.write_text(
        render_map(notes, tag_counts, incoming, broken, orphans, now),
        encoding="utf-8",
    )
    DASH_PATH.write_text(
        render_dashboard(notes, tag_counts, incoming, broken, orphans, now),
        encoding="utf-8",
    )

    total_links = sum(len(n["links"]) for n in notes)
    print(f"Scanned {len(notes)} notes, {total_links} links.")
    print("Tags: " + ", ".join(
        f"#{t}={tag_counts.get(t, 0)}" for t in CANONICAL_TAGS
    ))
    non_canonical = sorted(t for t in tag_counts if t not in CANONICAL_TAGS)
    if non_canonical:
        print("Non-canonical tags found: " +
              ", ".join(f"#{t}" for t in non_canonical))
    print(f"Broken links: {len(broken)}; orphans: {len(orphans)}.")
    if broken:
        for source, target in broken:
            print(f"  BROKEN: {source} -> [[{target}]]")
    if orphans:
        for stem in orphans:
            print(f"  ORPHAN: {stem}")
    print(f"Wrote {MAP_PATH.name} and {DASH_PATH.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
