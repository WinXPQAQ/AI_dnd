export interface DialogueLine {
  kind: 'dm' | 'player' | 'npc' | 'system' | 'note';
  text: string;
  speaker?: string;
  timestamp?: number;
  request_id?: string;
}

export interface NamedThing {
  id: string;
  name: string;
}

export interface ActionOption {
  id: string;
  label: string;
  kind: 'move' | 'talk' | 'show' | string;
  target_id?: string;
}

export type TurnActionInput =
  | { action_id: string; display_text: string }
  | { player_text: string };

export interface SuggestedAction {
  label: string;
  text: string;
  kind?: 'move' | 'talk' | 'show' | 'inspect' | 'item' | 'appointment' | string;
  actionId?: string;
  targetId?: string;
}

export interface WorldView {
  title: string;
  phase: string;
  day: number;
  minute: number;
  time: string;
  weather: string;
  appointment?: { label: string; when: string; where: string; action: string } | null;
  location: NamedThing & { connections: NamedThing[] };
  npcs: NamedThing[];
  inventory: NamedThing[];
  witnesses?: { id: string; text: string }[];
  receipts?: { item: string; at: number; text: string }[];
  meetings?: { id: string; text: string; status: string }[];
  agreements?: { id: string; text: string; status: string; followup?: string }[];
  clues: { id: string; text: string }[];
  ending: { title: string; text: string; scene?: string; afterword?: { label: string; text: string } } | null;
  finished: boolean;
  action_options?: ActionOption[];
  suggested_actions?: SuggestedAction[];
}

export interface ReaderMeta {
  title: string;
  place?: string;
  cover?: string;
  cover_title?: string;
  premise?: string;
  chapter?: string;
  finale?: string;
  restart?: string;
}

export interface SessionState {
  reader?: ReaderMeta;
  initialized: boolean;
  session_id: string | null;
  story_id?: string;
  turn_counter: number;
  player_name: string | null;
  world_view: WorldView | null;
  entries?: DialogueLine[];
  opening?: string;
}

export interface ArchiveInfo {
  id: string;
  name: string;
  created_at: string;
  created_at_display: string;
  story_id?: string;
}

export interface StoryInfo {
  id: string;
  title: string;
  engine: string;
  summary: string;
}

/* ---------- SSE Complete Incremental Changes (v1) ---------- */

export interface TurnChange {
  kind: 'time' | 'location' | 'npc' | 'inventory' | 'clue' | 'agreement' | string;
  op: 'add' | 'remove' | 'update' | string;
  label: string;
  id?: string;
}

export interface TurnDiffBadge {
  kind: 'time' | 'location' | 'item' | 'clue' | 'npc' | 'agreement';
  text: string;
}

export interface TurnDiffSummary {
  turn: number;
  badges: TurnDiffBadge[];
}

/* ---------- Safe Managed Model Presets (/api/dev/models) ---------- */

export type ModelRoleKey = 'dm' | 'npc' | 'narrator';
export type NarratorMode = 'template' | 'llm';

export interface SafeModelPreset {
  preset_id: string;
  label: string;
  model?: string;
  provider?: string;
  note?: string;
}

export interface SafeRoleRouting {
  preset_id: string;
  model?: string;
  label?: string;
}

export interface DevModelsResponse {
  narrator_mode: NarratorMode;
  roles: Partial<Record<ModelRoleKey, SafeRoleRouting | string>>;
  presets: SafeModelPreset[];
}

export interface DevModelsUpdatePayload {
  narrator_mode?: NarratorMode;
  roles?: Partial<Record<ModelRoleKey, { preset_id: string }>>;
}

export type ObservedModelsMap = Partial<Record<ModelRoleKey, string>>;

/* ---------- Controlled Turn Trace v1 (/api/dev/sessions/:id/turns/:n/trace) ---------- */

export interface TraceEventItem {
  kind: string;
  actor_id?: string;
  [key: string]: unknown;
}

export interface TraceCueItem {
  npc_id: string;
  decision: 'accepted' | 'rejected' | string;
  reason?: 'actor_unavailable' | 'fact_unavailable' | 'unsupported_cue' | string;
  pacing?: 'direct' | 'pause' | 'ask_first' | string;
  focus_fact_ids?: string[];
}

export interface TraceModelCallItem {
  role: 'dm' | 'npc' | 'narrator' | string;
  actor_id?: string;
  model: string;
  duration_ms: number;
  first_text_ms: number | null;
  allowed_fact_ids: string[];
}

export interface TurnTraceV1 {
  session_id: string;
  turn_counter: number;
  request_id?: string;
  events: TraceEventItem[];
  cues: TraceCueItem[];
  model_calls: TraceModelCallItem[];
}
