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

/* ---------- Safe Managed Model Presets (/api/dev/models) & Session Routing (/api/models/config) ---------- */

export type ModelRoleKey = 'dm' | 'npc' | 'narrator';
export type NarratorMode = 'template' | 'llm';

export interface SafeModelPreset {
  preset_id: string;
  label: string;
  model?: string;
  base_url?: string;
  provider?: string;
  note?: string;
}

export interface SafeRoleRouting {
  preset_id: string;
  model?: string;
  base_url?: string;
  label?: string;
  temperature?: number;
  max_tokens?: number;
  has_api_key?: boolean;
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

export interface SessionModelRoleConfig {
  provider: string;
  base_url: string;
  model: string;
  temperature: number;
  max_tokens: number;
  has_api_key: boolean;
}

export interface SessionModelPreset {
  id: string;
  label: string;
  base_url: string;
  model: string;
}

export interface SessionModelsConfigResponse {
  narrator_mode: NarratorMode;
  roles: Record<ModelRoleKey, SessionModelRoleConfig>;
  presets: SessionModelPreset[];
}

export interface SessionModelsUpdatePayload {
  narrator_mode?: NarratorMode;
  roles?: Partial<
    Record<
      ModelRoleKey,
      {
        base_url?: string;
        model?: string;
        temperature?: number;
        max_tokens?: number;
      }
    >
  >;
}

export interface ModelProbeResponse {
  ok: boolean;
  latency_ms?: number;
  available_models?: string[];
  reply_preview?: string;
  error?: string;
}

export type ObservedModelsMap = Partial<Record<ModelRoleKey, string>>;

/* ---------- Controlled Turn Trace v1 & Session Traces (/api/session/traces) ---------- */

export interface BackendDirectorCueTrace {
  npc_id: string;
  npc_name?: string;
  pacing?: string;
  mood_nudge?: string;
  focus_fact_ids?: string[];
  agenda_hint?: string;
  gate_status: 'accepted' | 'blocked' | 'filtered' | string;
  blocked_fact_ids?: string[];
  gate_reason?: string;
}

export interface BackendNpcWindowTrace {
  npc_id: string;
  npc_name: string;
  model: string;
  latency_ms: number;
  received_cue: BackendDirectorCueTrace | null;
  context_summary: {
    memory_count: number;
    memory_tail: string[];
    allowed_facts: string[];
    agreements?: string[];
    relationship?: string;
  };
  raw_output: string;
  proposed_action: string | null;
  guardrail: {
    status: string;
    reason?: string;
  };
  committed_text?: string;
}

export interface BackendWorldDiff {
  time_from: string;
  time_to: string;
  time_delta_min: number;
  location_from: string;
  location_to: string;
  committed_facts: string[];
  rejected_actions: string[];
  items_added: string[];
  items_removed: string[];
  clues_added: string[];
  npcs_entered: string[];
  npcs_left: string[];
}

export interface BackendTurnTrace {
  turn: number;
  player_text: string;
  request_id?: string;
  dm: {
    proposed_steps: string[];
    director_cues: BackendDirectorCueTrace[];
    model?: string;
    latency_ms?: number;
    intent_source?: 'rule' | 'hybrid' | 'llm' | string;
  };
  npcs: BackendNpcWindowTrace[];
  world_diff: BackendWorldDiff;
  narrator: {
    mode: NarratorMode | string;
    input_facts: string[];
    output_text: string;
    model?: string;
    latency_ms?: number;
  };
}

export interface TraceEventItem {
  kind: string;
  actor_id?: string;
  [key: string]: unknown;
}

export interface TraceCueItem {
  npc_id: string;
  npc_name?: string;
  decision: 'accepted' | 'rejected' | string;
  reason?: 'actor_unavailable' | 'fact_unavailable' | 'unsupported_cue' | string;
  pacing?: 'direct' | 'pause' | 'ask_first' | 'brief' | 'probe' | 'evasive' | 'leave' | 'normal' | string;
  focus_fact_ids?: string[];
  blocked_fact_ids?: string[];
}

export interface TraceModelCallItem {
  role: 'dm' | 'npc' | 'narrator' | string;
  actor_id?: string;
  actor_name?: string;
  model: string;
  duration_ms: number;
  first_text_ms: number | null;
  allowed_fact_ids: string[];
  memory_count?: number;
  guardrail_status?: string;
  guardrail_reason?: string;
  intent_source?: string;
}

export interface TurnTraceV1 {
  session_id: string;
  turn_counter: number;
  request_id?: string;
  player_text?: string;
  source_endpoint?: '/api/session/traces' | '/api/dev/trace' | 'sse_complete' | 'sample';
  events: TraceEventItem[];
  cues: TraceCueItem[];
  model_calls: TraceModelCallItem[];
}
