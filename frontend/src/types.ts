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

export interface SuggestedAction {
  label: string;
  text: string;
  kind?: 'move' | 'talk' | 'inspect' | 'item' | 'appointment';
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
  player_name: string;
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

export interface StoriesResponse {
  current_story_id: string;
  stories: StoryInfo[];
}

/* ---------- Model Routing Config (M1) ---------- */

export type ModelRoleKey = 'dm' | 'narrator' | 'npc';
export type NarratorMode = 'template' | 'llm';

export interface RoleModelConfig {
  provider?: string;
  base_url: string;
  model: string;
  temperature: number;
  max_tokens?: number;
  has_api_key?: boolean;
  api_key?: string;
}

export interface ModelPreset {
  id: string;
  label: string;
  base_url: string;
  model: string;
  note?: string;
}

export interface ModelConfigResponse {
  narrator_mode: NarratorMode;
  roles: Record<ModelRoleKey, RoleModelConfig>;
  presets: ModelPreset[];
}

export interface ModelConfigPatch {
  narrator_mode?: NarratorMode;
  roles?: Partial<Record<ModelRoleKey, Partial<RoleModelConfig>>>;
}

export interface ModelProbeRequest {
  base_url: string;
  model: string;
  api_key?: string;
}

export interface ModelProbeResponse {
  ok: boolean;
  latency_ms?: number;
  available_models?: string[];
  reply_preview?: string;
  error?: string;
}

/* ---------- TurnTrace & Director Inspector (M1) ---------- */

export interface DirectorCueTrace {
  npc_id: string;
  npc_name?: string;
  pacing?: 'brief' | 'probe' | 'evasive' | 'leave' | 'normal' | string;
  mood_nudge?: string;
  focus_fact_ids?: string[];
  agenda_hint?: string;
  gate_status: 'accepted' | 'filtered' | 'blocked';
  blocked_fact_ids?: string[];
  gate_reason?: string;
}

export interface NpcWindowTrace {
  npc_id: string;
  npc_name: string;
  model: string;
  latency_ms: number;
  received_cue?: DirectorCueTrace | null;
  context_summary: {
    memory_count: number;
    memory_tail: string[];
    allowed_facts: string[];
    agreements?: string[];
    relationship?: string;
  };
  raw_output: string;
  proposed_action?: string | null;
  guardrail: {
    status: 'passed' | 'retried' | 'fallback';
    reason?: string;
  };
}

export interface WorldDiffTrace {
  time_from?: string;
  time_to?: string;
  time_delta_min?: number;
  location_from?: string;
  location_to?: string;
  committed_facts: string[];
  rejected_actions: string[];
  items_added?: string[];
  items_removed?: string[];
  clues_added?: string[];
  npcs_entered?: string[];
  npcs_left?: string[];
}

export interface TurnTrace {
  turn: number;
  request_id?: string;
  player_text: string;
  dm: {
    model: string;
    latency_ms: number;
    intent_source: 'rule' | 'llm' | 'hybrid';
    proposed_steps: string[];
    director_cues: DirectorCueTrace[];
  };
  world_diff: WorldDiffTrace;
  narrator: {
    mode: NarratorMode;
    model?: string;
    latency_ms?: number;
    input_facts: string[];
    output_text: string;
  };
  npcs: NpcWindowTrace[];
}

export interface TracesResponse {
  session_id: string;
  traces: TurnTrace[];
}

export interface ReplayRequest {
  turn: number;
  player_text?: string;
  override_config: ModelConfigPatch;
}

export interface ReplayResponse {
  dry_run: boolean;
  turn: number;
  entries: DialogueLine[];
  trace: TurnTrace;
}

/* ---------- Client-side Turn Diff Banner ---------- */

export interface TurnDiffBadge {
  kind: 'time' | 'location' | 'item' | 'clue' | 'npc';
  text: string;
}

export interface TurnDiffSummary {
  turn: number;
  badges: TurnDiffBadge[];
}
