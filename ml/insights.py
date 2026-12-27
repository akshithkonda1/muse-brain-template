#!/usr/bin/env python3
"""ml/insights.py — deeper local-first ML for Muse Brain. Stdlib only.

Beyond ml/search.py (TF-IDF/BM25 ranking, related notes, link
suggestions, clusters, duplicates, tensions), this module adds:

  entities        Capitalized phrases / acronyms a note mentions,
                  counted across the brain (people, projects, places
                  the brain actually talks about — no NER model, no
                  cloud, just careful pattern matching).
  keyphrases      Each note's most distinctive terms and bigrams
                  (top TF-IDF weights), used for cluster labels and
                  suggested tags.
  quality         Per-note quality / staleness / source-coverage
                  scoring: does it name a source, is it linked, is
                  it fresh, is it substantive? A prompt for review,
                  never a verdict.
  bridges         Betweenness centrality (Brandes' algorithm) over
                  the [[wiki-link]] graph: the notes that connect
                  otherwise-separate parts of the brain. Hubs are
                  popular; bridges are load-bearing.
  suggested tags  Tags a note probably should carry, inferred from
                  its nearest neighbours' tags.
  changes         "What changed since last scan": a content-hash
                  snapshot in ml/.cache/ (gitignored) diffed against
                  the current corpus — added / removed / changed.

Everything runs on this machine, on files already in the repo.
No network calls, no API keys, no telemetry. Caches live in
ml/.cache/ and are never committed.

Usage (run from the repo root):
  python3 -m ml.insights --all
  python3 -m ml.insights --entities | --quality | --bridges
  python3 -m ml.insights --suggested-tags | --changes
  python3 -m ml.insights --save-snapshot   # record current state
  python3 -m ml.insights --all --json
"""
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "ml" / ".cache"
SNAPSHOT_PATH = CACHE_DIR / "scan-snapshot.json"
STALE_DAYS = 90

# Words that are capitalized only because they start a sentence, or
# are calendar / structural words — never entities.
_ENTITY_STOP = {
    "The", "This", "That", "These", "Those", "It", "Its", "In", "On",
    "At", "For", "With", "From", "After", "Before", "When", "Where",
    "What", "Who", "How", "Why", "If", "But", "And", "Or", "Not",
    "No", "Yes", "Tags", "Source", "Sources", "Note", "Notes",
    "Status", "Goal", "Key", "Open", "See", "Run", "January",
    "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December", "Monday",
    "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    "Sunday", "Muse", "Brain", "Example", "NOT", "NEVER",
    "MEMORY", "TODO", "README", "APPLIED", "LIVE", "EXAMPLE",
    "NOTE", "CURATE", "SEARCH", "REWRITE", "REVIEW", "OBSERVE",
}
_ENTITY_RE = re.compile(
    r"\b(?:[A-Z][a-z]+(?:\s+(?:of|the|and|de)\s+|\s+)"
    r"(?:[A-Z][a-z]+|[A-Z]{2,})(?:\s+[A-Z][a-z]+)*"
    r"|[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)+"
    r"|[A-Z]{2,}(?:\s+[A-Z]{2,})*)\b"
)


def extract_entities(text):
    """Capitalized phrases / acronyms mentioned in a note's text.

    Deliberately conservative: multi-word capitalized phrases and
    acronyms only, sentence-starter and calendar words filtered,
    code fences and [[link targets]] ignored. Returns a Counter.
    """
    body = re.sub(r"```.*?```", " ", text, flags=re.S)
    body = re.sub(r"`[^`]*`", " ", body)
    body = re.sub(r"\[\[[^\]]*\]\]", " ", body)
    body = re.sub(r"^#.*$", " ", body, flags=re.MULTILINE)
    found = Counter()
    for match in _ENTITY_RE.findall(body):
        name = " ".join(match.split())
        words = name.split()
        while words and words[0] in _ENTITY_STOP:
            words = words[1:]
        if not words:
            continue
        name = " ".join(words)
        if len(name) < 3 or name in _ENTITY_STOP:
            continue
        # A lone capitalized word mid-sentence is weak evidence;
        # acronyms (all caps) are strong. Multi-word is strongest.
        if len(words) == 1 and not name.isupper():
            continue
        found[name] += 1
    return found


def entities_across(docs, top=25):
    """Entities ranked by how many notes mention them, then mentions."""
    per_entity = {}
    for d in docs:
        for name, count in extract_entities(d.get("text", "")).items():
            entry = per_entity.setdefault(
                name, {"name": name, "mentions": 0, "notes": []})
            entry["mentions"] += count
            entry["notes"].append(d["stem"])
    ranked = sorted(
        per_entity.values(),
        key=lambda e: (-len(e["notes"]), -e["mentions"], e["name"]))
    return ranked[:top]


def keyphrases(doc, top=5):
    """A note's most distinctive terms (top TF-IDF) + frequent bigrams."""
    tfidf = doc.get("tfidf") or {}
    terms = [t for t, _ in sorted(tfidf.items(),
                                  key=lambda kv: -kv[1])[:top]]
    tokens = doc.get("tokens") or []
    bigrams = Counter(zip(tokens, tokens[1:]))
    phrases = [" ".join(p) for p, c in bigrams.most_common(top)
               if c >= 2]
    return {"terms": terms, "phrases": phrases}


def _has_source(text):
    if re.search(r"(?im)^\s*(?:[-*]\s+)?(?:\*\*)?Source:(?:\*\*)?\s+\S",
                 text):
        return True
    return bool(re.search(r"\(per\s+[^)]+\)|\(Source:\s*[^)]+\)", text))


def quality_scores(docs, incoming, now_ts=None):
    """Per-note quality 0-100 + staleness + source coverage.

    Components (transparent, so the score can be argued with):
      source named            35   (the brain's first rule)
      linked in or out        25   (orphans score 0 here)
      substantive (words)     20   (full at ~120 words)
      fresh (mtime)           20   (full < 30d, zero > 180d)
    A note marked [source needed] loses the source points even if
    it also names one — the flag means a claim is still unsourced.
    """
    now_ts = now_ts or time.time()
    out = {}
    for d in docs:
        stem = d["stem"]
        text = d.get("text", "")
        words = len(text.split())
        degree = len(d.get("links", [])) + len(incoming.get(stem, []))
        mtime = d.get("mtime") or 0
        age_days = max(0.0, (now_ts - mtime) / 86400) if mtime else None
        source_needed = "[source needed]" in text
        has_source = _has_source(text) and not source_needed
        score = 0.0
        score += 35 if has_source else 0
        score += 25 if degree > 0 else 0
        score += 20 * min(1.0, words / 120)
        if age_days is None:
            score += 10  # unknown age: neutral, not punished
        elif age_days <= 30:
            score += 20
        elif age_days >= 180:
            score += 0
        else:
            score += 20 * (1 - (age_days - 30) / 150)
        flags = []
        if source_needed:
            flags.append("source needed")
        elif not has_source:
            flags.append("no source")
        if degree == 0:
            flags.append("quiet")
        if age_days is not None and age_days > STALE_DAYS:
            flags.append("stale")
        if words < 40:
            flags.append("thin")
        out[stem] = {
            "stem": stem,
            "quality": round(score),
            "words": words,
            "degree": degree,
            "has_source": has_source,
            "source_needed": source_needed,
            "age_days": round(age_days) if age_days is not None else None,
            "stale": bool(age_days is not None and age_days > STALE_DAYS),
            "flags": flags,
        }
    return out


def bridges(docs, top=10):
    """Betweenness centrality over the undirected [[link]] graph.

    Brandes' algorithm, unweighted. A bridge note sits on many
    shortest paths between other notes: remove it and parts of the
    brain stop reaching each other. Normalized to 0..1.
    """
    stems = [d["stem"] for d in docs]
    stem_set = set(stems)
    adj = {s: set() for s in stems}
    for d in docs:
        for target in d.get("links", []):
            if target in stem_set and target != d["stem"]:
                adj[d["stem"]].add(target)
                adj[target].add(d["stem"])
    between = dict.fromkeys(stems, 0.0)
    for source in stems:
        stack = []
        pred = {s: [] for s in stems}
        sigma = dict.fromkeys(stems, 0.0)
        sigma[source] = 1.0
        dist = dict.fromkeys(stems, -1)
        dist[source] = 0
        queue = deque([source])
        while queue:
            v = queue.popleft()
            stack.append(v)
            for w in adj[v]:
                if dist[w] < 0:
                    queue.append(w)
                    dist[w] = dist[v] + 1
                if dist[w] == dist[v] + 1:
                    sigma[w] += sigma[v]
                    pred[w].append(v)
        delta = dict.fromkeys(stems, 0.0)
        while stack:
            w = stack.pop()
            for v in pred[w]:
                if sigma[w]:
                    delta[v] += (sigma[v] / sigma[w]) * (1 + delta[w])
            if w != source:
                between[w] += delta[w]
    n = len(stems)
    norm = ((n - 1) * (n - 2) / 2) if n > 2 else 1.0
    ranked = sorted(
        ({"stem": s, "betweenness": round(between[s] / 2 / norm, 4),
          "degree": len(adj[s])} for s in stems),
        key=lambda r: -r["betweenness"])
    return [r for r in ranked if r["betweenness"] > 0][:top]


def suggested_tags(docs, index, top_neighbours=5, threshold=0.15):
    """Tags inferred from a note's nearest neighbours.

    For each note, look at its most similar notes (TF-IDF cosine);
    a tag carried by at least two neighbours but not by the note
    itself is suggested, with the neighbour count as evidence.
    Suggestions only — the note's Tags: line stays human-owned.
    """
    out = {}
    for d in docs:
        neighbours = index.related(d["stem"], top=top_neighbours)
        tag_votes = Counter()
        for r in neighbours:
            if r["cosine"] < threshold:
                continue
            for tag in r["doc"].get("tags", []):
                if tag not in d.get("tags", []):
                    tag_votes[tag] += 1
        picks = [{"tag": tag, "neighbours": votes}
                 for tag, votes in tag_votes.most_common(3) if votes >= 2]
        if picks:
            out[d["stem"]] = picks
    return out


def build_snapshot(docs):
    """Content-hash snapshot of the corpus, for change diffing."""
    return {
        d["stem"]: {
            "sha256": hashlib.sha256(
                d.get("text", "").encode("utf-8")).hexdigest(),
            "title": d.get("title", d["stem"]),
            "tags": d.get("tags", []),
            "links": d.get("links", []),
        }
        for d in docs
    }


def diff_snapshots(old, new):
    """Added / removed / changed stems between two snapshots."""
    old = old or {}
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(
        s for s in set(new) & set(old)
        if new[s]["sha256"] != old[s]["sha256"])
    return {"added": added, "removed": removed, "changed": changed,
            "unchanged": len(set(new) & set(old)) - len(changed)}


def load_snapshot(path=SNAPSHOT_PATH):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def save_snapshot(docs, path=SNAPSHOT_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    snap = build_snapshot(docs)
    path.write_text(json.dumps(snap, indent=1, sort_keys=True),
                    encoding="utf-8")
    return snap


def insights_report(docs, index, incoming, now_ts=None):
    """Everything above, in one JSON-able dict (dashboard / map)."""
    quality = quality_scores(docs, incoming, now_ts=now_ts)
    scores = [q["quality"] for q in quality.values()]
    sourced = sum(1 for q in quality.values() if q["has_source"])
    return {
        "entities": entities_across(docs),
        "bridges": bridges(docs),
        "quality": quality,
        "suggested_tags": suggested_tags(docs, index),
        "summary": {
            "notes": len(docs),
            "avg_quality": round(sum(scores) / len(scores)) if scores else 0,
            "source_coverage_pct": round(100 * sourced / len(docs))
            if docs else 0,
            "stale": sum(1 for q in quality.values() if q["stale"]),
            "quiet": sum(1 for q in quality.values() if q["degree"] == 0),
            "source_needed": sum(
                1 for q in quality.values() if q["source_needed"]),
        },
    }


def main(argv=None) -> int:
    import argparse

    p = argparse.ArgumentParser(
        prog="ml.insights",
        description="Deeper local-first ML insights for Muse Brain.")
    p.add_argument("--entities", action="store_true")
    p.add_argument("--quality", action="store_true")
    p.add_argument("--bridges", action="store_true")
    p.add_argument("--suggested-tags", action="store_true")
    p.add_argument("--changes", action="store_true",
                   help="diff vs the last saved snapshot (read-only)")
    p.add_argument("--save-snapshot", action="store_true",
                   help="record the current corpus as the snapshot")
    p.add_argument("--all", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    sys.path.insert(0, str(ROOT))
    from ml.search import Index, load_corpus

    docs = load_corpus()
    if not docs:
        print("No notes found in notes/ or wiki/.", file=sys.stderr)
        return 1
    index = Index(docs)
    incoming = defaultdict(list)
    stems = {d["stem"] for d in docs}
    for d in docs:
        for target in d.get("links", []):
            if target in stems:
                incoming[target].append(d["stem"])

    result = {}
    if args.entities or args.all:
        result["entities"] = entities_across(docs)
    if args.quality or args.all:
        result["quality"] = quality_scores(docs, incoming)
    if args.bridges or args.all:
        result["bridges"] = bridges(docs)
    if args.suggested_tags or args.all:
        result["suggested_tags"] = suggested_tags(docs, index)
    if args.changes or args.all:
        old = load_snapshot()
        result["changes"] = (
            diff_snapshots(old, build_snapshot(docs)) if old is not None
            else {"note": "no snapshot yet — run --save-snapshot first"})
    if args.save_snapshot:
        save_snapshot(docs)
        result["snapshot"] = f"saved {len(docs)} notes to {SNAPSHOT_PATH}"

    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    if "entities" in result:
        print("Entities (most-mentioned across the brain):")
        for e in result["entities"][:15]:
            print(f"  {e['name']} — {e['mentions']} mentions in "
                  f"{len(e['notes'])} notes")
    if "quality" in result:
        ranked = sorted(result["quality"].values(),
                        key=lambda q: q["quality"])
        print("Lowest-quality notes (review prompts, not verdicts):")
        for q in ranked[:10]:
            print(f"  {q['quality']:3d} {q['stem']} "
                  f"({', '.join(q['flags']) or 'ok'})")
    if "bridges" in result:
        print("Bridges (betweenness — load-bearing notes):")
        for b in result["bridges"]:
            print(f"  {b['betweenness']:.3f} {b['stem']} "
                  f"({b['degree']} links)")
    if "suggested_tags" in result:
        print(f"Suggested tags for {len(result['suggested_tags'])} notes:")
        for stem, picks in list(result["suggested_tags"].items())[:15]:
            print(f"  {stem}: " + ", ".join(
                f"#{p['tag']} ({p['neighbours']} neighbours)"
                for p in picks))
    if "changes" in result:
        c = result["changes"]
        if "note" in c:
            print(f"Changes: {c['note']}")
        else:
            print(f"Changes since last snapshot: "
                  f"+{len(c['added'])} added, -{len(c['removed'])} "
                  f"removed, ~{len(c['changed'])} changed, "
                  f"{c['unchanged']} unchanged")
            for label in ("added", "removed", "changed"):
                if c[label]:
                    print(f"  {label}: {', '.join(c[label][:15])}")
    if "snapshot" in result:
        print(result["snapshot"])
    if not result:
        p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
