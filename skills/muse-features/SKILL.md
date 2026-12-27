# Muse features — skill

**Trigger:** "brain: muse features", "brain: map this space/goal/
connection/automation", or whenever a new Muse surface or object
needs a home in the brain.

**Purpose:** keep the brain's model of Muse current — Spaces,
Goals & tracking, Feed & ideas, connections, chats, skills &
connectors, automations, devices — not just facts. The surface
map is `docs/muse-features.md`; read it first.

## How it works

1. Identify the surface and object type (goal, tracked item,
   space, feed-brief, idea, person, group, connection, side-chat,
   connector, skill, automation, device, memory-fact).
2. File or update one note from the matching `templates/` shape,
   with frontmatter (`type`, `surface`, `status`, `source`,
   `visibility`) and 1–3 canonical tags. One object per note.
3. Capture the fields the template names; link related notes
   (a Space to its goal, a connection to its people page, an
   automation to its owner). Point to live state — never copy a
   Space's data or a connector's contents into the note.
4. Never store credentials, tokens, or verification codes in a
   note. A connector note records permissions, not secrets.
5. Re-run `python3 scripts/memory-map.py` so MAP.md,
   MEMORY-MAP.md, the dashboard, and "What Muse knows" surface
   coverage all match. A surface at zero notes is a gap to name,
   not fill with invention.
6. To share or showcase the brain, export it:
   `python3 scripts/export-artifact.py` writes one standalone
   offline HTML artifact plus a manifest explaining how to open
   it or turn it into a Muse Space.

## Rules

- Sources under every claim, same as every other note.
- Sharing state is explicit: private by default; shared/published
  only when the owner actually shared it, recorded with a date.
- Availability varies — name capabilities, not rollout details.
