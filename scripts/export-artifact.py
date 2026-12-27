#!/usr/bin/env python3
"""scripts/export-artifact.py — export the brain as its own artifact.

Clone the repo, run this, get a standalone artifact:

    git clone <this repo> && cd <repo>
    python3 scripts/export-artifact.py
    open dist/muse-brain-artifact.html

The export is ONE self-contained HTML file: the premium memory
map, "What Muse knows", BM25 search, ML clusters / bridges /
quality, and the login gate — with all data embedded as JSON and
zero external assets (no CDN, no fonts, no network calls). It
works offline by double-clicking it, and it is the file you hand
to Muse when you want it turned into a Muse Space / artifact:
the manifest next to it explains both routes.

Stdlib only. Generated output lands in dist/ (gitignored) and is
never hand-edited — re-run this script after editing notes.

Options:
  --out DIR    output directory (default: dist/)
  --name NAME  artifact file stem (default: muse-brain-artifact)
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import scan as scan_mod  # noqa: E402


def build_artifact_html():
    """The dashboard, regenerated from the current notes on disk."""
    notes = scan_mod.scan_notes()
    from collections import Counter
    tag_counts = Counter()
    for note in notes:
        tag_counts.update(note["tags"])
    incoming, broken, orphans = scan_mod.build_graph(notes)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    html = scan_mod.render_dashboard(
        notes, tag_counts, incoming, broken, orphans, now)
    return html, notes, broken, orphans, now


def main() -> int:
    p = argparse.ArgumentParser(
        prog="export-artifact",
        description="Export Muse Brain as a standalone artifact.")
    p.add_argument("--out", type=Path, default=ROOT / "dist",
                   help="output directory (default: dist/)")
    p.add_argument("--name", default="muse-brain-artifact",
                   help="artifact file stem")
    args = p.parse_args()

    html, notes, broken, orphans, now = build_artifact_html()

    # The artifact promise: fully offline, no external assets.
    for marker in ('src="http', "src='http", 'href="http', "href='http",
                   "@import", "url(http"):
        if marker in html:
            print(f"Refusing to export: external asset marker "
                  f"{marker!r} found in generated HTML.",
                  file=sys.stderr)
            return 1
    if "/*__BRAIN_JSON__*/" in html:
        print("Refusing to export: brain data was not embedded.",
              file=sys.stderr)
        return 1

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    artifact = out / f"{args.name}.html"
    artifact.write_text(html, encoding="utf-8")

    profile = scan_mod.load_profile()
    manifest = {
        "name": "Muse Brain",
        "kind": "standalone-html-artifact",
        "generated": now,
        "owner": profile["display_name"],
        "demo": profile["demo"],
        "notes": len(notes),
        "broken_links": len(broken),
        "orphans": orphans,
        "offline": True,
        "external_assets": [],
        "contains": [
            "premium memory map (graph, clusters, hubs, bridges)",
            "What Muse knows (topics by Muse surface, source trails)",
            "BM25 search over every note",
            "ML insights (quality, staleness, source coverage, entities)",
            "local-first login gate (no account, nothing leaves device)",
        ],
        "open": f"Open {artifact.name} in any browser — no server, "
                "no network, no install.",
        "make_a_space": "Give this HTML file to Muse and ask it to "
                        "turn it into a Space (a hosted page/app in "
                        "your Library/sidebar), or keep it as a "
                        "downloadable artifact. The Markdown repo "
                        "stays the source of truth either way; "
                        "re-export after editing notes.",
        "regenerate": "python3 scripts/export-artifact.py",
    }
    manifest_path = out / "artifact-manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8")

    readme = f"""# Muse Brain — exported artifact

Generated {now} by `python3 scripts/export-artifact.py`.
{len(notes)} notes, {len(broken)} broken links. Fully offline.

## Open it

Open `{artifact.name}` in any browser. No server, no network, no
install, no account. Sign in locally (the passcode is optional and
never leaves the device), then explore the memory map and
"What Muse knows" — every topic carries its source trail.

## Turn it into a Muse Space

A Space is a page or app Muse hosts for you, in your Library and
optionally your sidebar. To make one from this export, give Muse
this HTML file and ask it to build a Space from it. The exported
file is a snapshot: the Markdown repo stays the source of truth,
so re-run the export after editing notes and refresh the Space
from the new file.

## Clone-and-run, from scratch

```sh
git clone <this repo>
cd <repo>
python3 scan.py                        # MAP.md + dashboard.html
python3 scripts/memory-map.py          # MEMORY-MAP.md (full map)
python3 scripts/export-artifact.py     # dist/{artifact.name}
python3 app/app.py                     # or serve it locally
```

Python 3 standard library only — nothing to install for the core.
See `docs/muse-features.md` for how the brain models Muse's
surfaces (Spaces, Goals, Feed, Ideas, connections, automations…).
"""
    readme_path = out / "ARTIFACT-README.md"
    readme_path.write_text(readme, encoding="utf-8")

    print(f"Exported {artifact} ({artifact.stat().st_size:,} bytes, "
          f"{len(notes)} notes, offline, no external assets)")
    print(f"Manifest: {manifest_path}")
    print(f"Read me:  {readme_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
