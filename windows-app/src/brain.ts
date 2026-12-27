// brain.ts — the brain's data, as bundled by scripts/generate-brain-data.py.
//
// The Markdown files are the source of truth; `brain-data.json` is a
// generated snapshot of them (same role as dashboard.html's embedded
// data). Re-run `npm run brain-data` after editing notes, before
// building the .exe. Nothing here touches the network.

import brainData from './brain-data.json';

export interface NoteData {
  stem: string;
  title: string;
  tags: string[];
  links: string[];
  text: string;
  area: string;
  mtime: number;
  incoming: string[];
}

export interface ClusterData {
  label: string;
  members: string[];
}

export interface SuggestionData {
  a: string;
  b: string;
  cosine: number;
  shared_tags: string[];
}

export interface DuplicateData {
  a: string;
  b: string;
  kind: string;
  score: number;
}

export interface HubData {
  stem: string;
  title: string;
  degree: number;
}

export interface BrainData {
  generated: string;
  source: string;
  notes: NoteData[];
  positions: Record<string, [number, number]>;
  clusters: ClusterData[];
  clusterColors: string[];
  clusterIndex: Record<string, number>;
  hubs: HubData[];
  suggestions: SuggestionData[];
  orphans: string[];
  broken: [string, string][];
  stale: string[];
  duplicates: DuplicateData[];
}

export interface ProfileData {
  owner: string;
  display_name: string;
  demo: boolean;
}

export interface InsightData {
  entities: {name: string; mentions: number; notes: string[]}[];
  bridges: {stem: string; betweenness: number; degree: number}[];
  quality: Record<string, {quality: number; stale: boolean; flags: string[]}>;
  suggested_tags: Record<string, {tag: string; neighbours: number}[]>;
  summary: {notes: number; avg_quality: number; source_coverage_pct: number;
    stale: number; quiet: number; source_needed: number};
}

export interface KnowsTopic {
  stem: string;
  title: string;
  tags: string[];
  area: string;
  area_tag: string;
  excerpt: string;
  sources: string[];
  source_needed: boolean;
  degree: number;
  links: string[];
  incoming: string[];
  cluster: {index: number; label: string} | null;
  surface: string;
  type: string;
  status: string;
  quality: number | null;
  stale: boolean;
  flags: string[];
  bridge: number;
  entities: string[];
  suggested_tags: string[];
}

export interface KnowsData {
  topics: KnowsTopic[];
  areas: {tag: string; label: string; count: number; with_source: number;
    avg_quality: number | null; topics: string[]}[];
  surfaces: {key: string; label: string; blurb: string; count: number;
    with_source: number; topics: string[]}[];
  coverage: {total: number; with_source: number; source_needed: number;
    linked: number; quiet: number; source_coverage_pct: number;
    avg_quality: number | null; stale: number;
    surfaces_modelled: number; surfaces_total: number};
}

export const BRAIN: BrainData = brainData as unknown as BrainData;

/** The signed-in profile (brain-profile.json, via generate-brain-data.py). */
export const PROFILE: ProfileData =
  (brainData as unknown as {profile?: ProfileData}).profile ??
  {owner: 'You', display_name: 'You', demo: false};

/** "What Muse knows": topics + areas + coverage, generated from the notes. */
export const KNOWS: KnowsData =
  (brainData as unknown as {knows?: KnowsData}).knows ??
  {topics: [], areas: [], surfaces: [], coverage: {total: 0, with_source: 0,
    source_needed: 0, linked: 0, quiet: 0, source_coverage_pct: 0,
    avg_quality: null, stale: 0, surfaces_modelled: 0, surfaces_total: 0}};

/** ML insights (entities, bridges, quality) from the snapshot. */
export const INSIGHTS: InsightData | null =
  (brainData as unknown as {insights?: InsightData}).insights ?? null;

export const NOTE_BY_STEM: Record<string, NoteData> = Object.fromEntries(
  BRAIN.notes.map(n => [n.stem, n]),
);

export const TAG_COUNTS: Record<string, number> = (() => {
  const counts: Record<string, number> = {};
  for (const note of BRAIN.notes) {
    for (const tag of note.tags) {
      counts[tag] = (counts[tag] ?? 0) + 1;
    }
  }
  return counts;
})();

export const TOTAL_LINKS = BRAIN.notes.reduce((s, n) => s + n.links.length, 0);

/** Shared cluster palette (docs/design-system.md) — same order as the
 *  dashboard and the Mac app. Colour is cluster rank, largest first. */
export const CLUSTER_COLORS: string[] = BRAIN.clusterColors ?? [
  '#7C5CFF', '#14B8A6', '#F59E0B', '#F43F5E',
  '#0EA5E9', '#10B981', '#F97316', '#6366F1',
];

export function clusterColorFor(stem: string, tags: string[]): string {
  const ci = (BRAIN.clusterIndex ?? {})[stem];
  if (ci !== undefined) {
    return CLUSTER_COLORS[ci % CLUSTER_COLORS.length];
  }
  const sortedTags = [...new Set(BRAIN.notes.flatMap(n => n.tags))].sort();
  const idx = Math.max(0, sortedTags.indexOf(tags[0] ?? 'notes'));
  return CLUSTER_COLORS[idx % CLUSTER_COLORS.length];
}

export function degreeOf(stem: string): number {
  const note = NOTE_BY_STEM[stem];
  return (note ? note.links.length : 0) + (note ? note.incoming.length : 0);
}
