# Muse features — what this brain models

Muse is Meta's personal AI agent: one agent, on its own persistent
computer, that remembers, builds, tracks, and acts for one person.
A second brain for Muse therefore has to model more than facts.
It has to model what Muse can **build, track, share, and
automate** — the surfaces below. This file is the brain's map of
those surfaces; `scan.py` groups every note into one of them
(frontmatter `surface:` / `type:` first, then tags), and
"What Muse knows" shows the coverage honestly — a surface with
zero notes is a named gap, not a guess.

Availability varies by plan, region, and surface; this file names
capabilities, not rollout details. (Source: Muse product docs,
summarised Dec 27, 2026.)

## The surfaces

| Surface | What it is | A brain note captures |
|---|---|---|
| **Memory & topics** | Durable facts, preferences, boundaries; topic files; import from another AI's summary or a chat export | The fact, its provenance and date, what it supersedes |
| **People & groups** | A page per person and group, ranked by closeness; relationships upkeep keeps them current | Relationship, history, boundaries, open threads |
| **Goals & tracking** | Durable outcomes in the Goals tab (subgoals, dated progress) plus tracked commitments — reservations, deliveries, reminders, trips | Outcome, status, parent goal, progress log, owned automations |
| **Spaces & library** | Spaces are pages/apps Muse builds and hosts (documents, static pages, interactive apps with their own data), kept in the Library, optionally in the sidebar; sharing can publish a link or share with a connection | Title, kind, purpose, data it holds, placement, sharing state, linked goal — point to the Space, never duplicate its live data |
| **Feed & ideas** | Feed is a personal newspaper Muse writes fresh, steered by one editable brief and learned taste; Ideas are suggestion cards Muse proposes — only acted-on ideas earn a note | The brief and taste preferences; an idea's status and what it became |
| **Connections & sharing** | Muse Network: connections with people/groups (and their Muses), each with sharing rules; specific Spaces/goals/files can be shared under approval, everything else stays private | Counterpart, scope, sharing rules, what is shared, pending approvals |
| **Chats & channels** | Main chat plus topic side chats (pin/rename/archive, searchable); messaging channels are transports bound to a side chat | Purpose, channel binding, what scope it owns, linked goals/automations |
| **Skills & connectors** | Skills are reusable playbooks; connectors are documented commands into services (mail, calendar, notes, music…) with per-action permissions. Custom connectors/skills exist for undocumented services | Service, account label, permissions, custom or built-in, last verified — **never credentials** |
| **Automations & proactivity** | Crons run tasks on a schedule; hooks wake Muse when a condition changes; proactive editions reach out unprompted, paced and steerable. Jobs can be owned by a goal or tracked item | Mechanism, cadence, scope, completion condition, owner, delivery chat, quiet rules, last outcome |
| **Devices & surfaces** | Web, phone, Mac/Windows apps, browser extension, messaging channels; paired phone/computer/glasses and home devices extend what Muse can sense and do; voice conversation and dictation | Device, capabilities actually granted, surface preferences — preferences, not transcripts |

## Note types

Every note may carry a small frontmatter header declaring what
kind of Muse object it is. Templates in `templates/` show the
shapes: `goal.md`, `space.md`, `connection.md`, `idea.md`,
`automation.md` (plus `person.md`, `project.md`, `atomic-note.md`).

```markdown
---
type: goal
surface: goals
status: active
source: user, 2026-12-27
---
# Goal title
...
Tags: #goals
```

Common fields: `type`, `surface`, `status`, `source`,
`visibility` (private / shared / published). Per-type fields are
in each template. The `Tags:` line still carries 1–3 tags from
the canonical set in `MUSE.md`, which now includes the surface
tags: `#spaces #feed #connections #automation #devices #chats
#skills #connectors`.

## How the brain uses this

- `scan.py` assigns each note a surface and embeds surfaces +
  coverage in the dashboard, `/api/knows`, the Windows snapshot,
  and `MEMORY-MAP.md`.
- "What Muse knows" groups topics **by Muse surface** and by
  area, each with its source trail and ML quality score.
- `skills/muse-features/` is the playbook for mapping a new
  Muse feature, Space, goal, connection, or automation into
  the brain.
- Background upkeep (memory, relationships, goals/tracking,
  profiles, alignment, skill improvement) rewrites notes over
  time — expect notes to be maintained, not only appended.
  Corrections stay first-class: old claim struck through, new
  claim sourced.

## Export as an artifact

Anyone who clones this repo can export the whole brain as one
standalone artifact — premium memory map, What Muse knows,
search, ML insights, login gate — in a single offline HTML file:

```sh
git clone <this repo> && cd <repo>
python3 scripts/export-artifact.py   # dist/muse-brain-artifact.html
```

Open the file in any browser, or hand it to Muse and ask it to
turn it into a Space. The Markdown repo stays the source of
truth; re-export after editing notes. See the generated
`dist/ARTIFACT-README.md` and `artifact-manifest.json`.
