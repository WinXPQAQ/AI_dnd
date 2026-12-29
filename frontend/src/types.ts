import type { Dnd5eView, DndRollRecord } from './types/dnd5e';
import type { SoftAdjudicationFeedback } from './types/softAdjudication';

export interface DialogueLine {
  kind: 'dm' | 'player' | 'npc' | 'system' | 'note' | 'hint';
  text: string;
  speaker?: string;
  npc_id?: string;
  faction?: 'party' | 'hostile' | 'neutral' | string;
  whisper?: boolean;
  hint?: string;
  timestamp?: number;
  request_id?: string;
  rolls?: DndRollRecord[];
  soft_ruling?: SoftAdjudicationFeedback | null;
  unexecuted_clause?: string;
}

export interface NamedThing {
  id: string;
  name: string;
}

export interface WorldNpc extends NamedThing {
  suspicion?: 0 | 1 | 2;
  role?: string;
  status?: string;
  dynamic?: boolean;
}

export interface DiscoveredLocation extends NamedThing {
  dynamic?: boolean;
}

export interface WorldInventoryItem extends NamedThing {
  state?: string;
}

export interface WorldClueItem {
  id: string;
  text: string;
  source?: string;
}

export interface CombatEnemy {
  id: string;
  name: string;
  hp: number;
  max_hp: number;
  attack: number;
  defense: number;
}

export interface CombatState {
  level: number;
  hp: number;
  max_hp: number;
  attack: number;
  defense: number;
  xp: number;
  next_level_xp: number | null;
  unspent_points: number;
  encounter: CombatEnemy | null;
  available_encounters: CombatEnemy[];
}

export interface ActionOption {
  id: string;
  label: string;
  kind: 'move' | 'talk' | 'show' | 'inspect' | 'appointment' | 'combat_attack' | 'combat_upgrade' | string;
  target_id?: string;
  minutes?: number;
  cost_minutes?: number;
  reaches_deadline?: boolean;
}

export type TurnActionInput =
  | { action_id: string; display_text: string }
  | { player_text: string };

export interface SuggestedAction {
  label: string;
  text: string;
  kind?:
    | 'move'
    | 'talk'
    | 'show'
    | 'inspect'
    | 'item'
    | 'appointment'
    | 'combat_attack'
    | 'combat_upgrade'
    | string;
  actionId?: string;
  targetId?: string;
  costMinutes?: number;
  reachesDeadline?: boolean;
}

export interface DeadlineChoice {
  label: string;
  prompt: string;
}

export interface WorldView {
  title: string;
  mode?: 'open_trpg' | 'dnd5e' | string;
  phase: string;
  day: number;
  minute: number;
  time: string;
  weather: string;
  appointment?: { label: string; when: string; where: string; action: string } | null;
  remaining_minutes?: number | null;
  deadline_choice?: DeadlineChoice | null;
  location: NamedThing & { connections: NamedThing[] };
  discovered_locations?: DiscoveredLocation[];
  npcs: WorldNpc[];
  inventory: WorldInventoryItem[];
  witnesses?: { id: string; text: string }[];
  receipts?: { item: string; at: number; text: string }[];
  meetings?: { id: string; text: string; status: string }[];
  agreements?: { id: string; text: string; status: string; followup?: string }[];
  clues: WorldClueItem[];
  ending: { title: string; text: string; scene?: string; afterword?: { label: string; text: string } } | null;
  finished: boolean;
  probe?: { id: string; npc_id: string; prompt: string };
  combat?: CombatState | null;
  dnd5e?: Dnd5eView | null;
  action_options?: ActionOption[];
  suggested_actions?: SuggestedAction[];
}

export interface ReaderMeta {
  title: string;
  theme?: 'emberlight' | 'tidepost' | 'night_train' | 'ember_road' | 'typhoon_noon' | string;
  place?: string;
  cover?: string;
  cover_title?: string;
  premise?: string;
  chapter?: string;
  notebook_title?: string;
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

export interface CharacterPresetInfo {
  id: string;
  name: string;
  class_name: string;
  summary: string;
}

export interface CompanionPresetInfo {
  id: string;
  name: string;
  class_name: string;
  role_label?: string;
  summary: string;
}

export interface StoryInfo {
  id: string;
  title: string;
  engine: string;
  summary: string;
  theme?: 'emberlight' | 'tidepost' | 'night_train' | 'ember_road' | string;
  character_presets?: CharacterPresetInfo[];
  companion_presets?: CompanionPresetInfo[];
}

/* ---------- SSE Complete Incremental Changes (v1) ---------- */

export interface TurnChange {
  kind: 'time' | 'location' | 'npc' | 'inventory' | 'clue' | 'agreement' | 'combat' | 'upgrade' | string;
  op: 'add' | 'remove' | 'update' | string;
  label: string;
  id?: string;
  target_id?: string;
  target_name?: string;
}

export interface TurnDiffBadge {
  kind: 'time' | 'location' | 'item' | 'clue' | 'npc' | 'agreement' | 'combat' | 'upgrade';
  text: string;
}

export interface TurnDiffSummary {
  turn: number;
  badges: TurnDiffBadge[];
}

/* ---------- Safe Managed Model Presets (/api/models/config & /api/dev/models) ---------- */

export type ModelRoleKey = 'dm' | 'npc' | 'narrator';
export type NarratorMode = 'template' | 'llm';

export interface SafeModelPreset {
  id?: string;
  preset_id: string;
  label: string;
  model?: string;
  note?: string;
  roles?: Partial<Record<ModelRoleKey, string>>;
  narrator_mode?: NarratorMode;
}

export interface SafeRoleRouting {
  preset_id: string;
  model?: string;
  label?: string;
}

export interface SafeRoutingProfile {
  id: string;
  label: string;
  roles: Partial<Record<ModelRoleKey, SafeRoleRouting>>;
  narrator_mode?: NarratorMode;
}

export interface DevModelsResponse {
  narrator_mode: NarratorMode;
  roles: Partial<Record<ModelRoleKey, SafeRoleRouting | string>>;
  presets: SafeModelPreset[];
  profiles?: SafeRoutingProfile[];
}

export interface DevModelsUpdatePayload {
  narrator_mode?: NarratorMode;
  profile_id?: string;
  roles?: Partial<Record<ModelRoleKey, { preset_id: string }>>;
}

export interface ModelProbePayload {
  preset_id: string;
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
  first_text_ms?: number | null;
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

export interface BackendDmToolCall {
  tool: string;
  args?: Record<string, unknown>;
  ok: boolean;
  reason?: string;
}

export interface BackendNpcActionTrace {
  npc_id: string;
  name: string;
  decision: 'speak' | 'silent' | 'act' | string;
  action?: string;
  reason?: string;
}

export interface BackendClockDelta {
  minutes: number;
  reason?: string;
}

export interface BackendBudgetAttempt {
  phase: string;
  status: string;
  duration_ms: number;
  prompt_tokens?: number;
  completion_tokens?: number;
}

export interface BackendTurnBudget {
  limit: number;
  used: number;
  model_ms: number;
  turn_ms: number;
  degraded?: string[];
  attempts?: BackendBudgetAttempt[];
}

export interface BackendTurnTrace {
  turn: number;
  player_text: string;
  request_id?: string;
  dm: {
    proposed_steps: string[];
    director_cues: BackendDirectorCueTrace[];
    tool_calls?: BackendDmToolCall[];
    model?: string;
    latency_ms?: number;
    first_text_ms?: number | null;
    intent_source?: 'rule' | 'hybrid' | 'llm' | 'dm_adjudicate' | string;
    adjudication_kind?: string;
  };
  npcs: BackendNpcWindowTrace[];
  npc_actions?: BackendNpcActionTrace[];
  clock_delta?: BackendClockDelta | null;
  budget?: BackendTurnBudget | null;
  world_diff: BackendWorldDiff;
  narrator: {
    mode: NarratorMode | string;
    input_facts: string[];
    output_text: string;
    model?: string;
    latency_ms?: number;
    first_text_ms?: number | null;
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
  adjudication_kind?: string;
}

export interface TurnTraceV1 {
  session_id: string;
  turn_counter: number;
  request_id?: string;
  player_text?: string;
  narrator_mode?: NarratorMode | string;
  source_endpoint?:
    | '/api/session/traces'
    | '/api/dev/trace'
    | '/api/turn/replay'
    | 'sse_complete'
    | 'sample';
  events: TraceEventItem[];
  cues: TraceCueItem[];
  model_calls: TraceModelCallItem[];
  tool_calls?: BackendDmToolCall[];
  npc_actions?: BackendNpcActionTrace[];
  clock_delta?: BackendClockDelta | null;
  budget?: BackendTurnBudget | null;
}

/* ---------- Turn Dry-Run Replay (POST /api/turn/replay) ---------- */

export interface TurnReplayOverrideConfig {
  narrator_mode?: NarratorMode;
  roles?: Partial<Record<ModelRoleKey, { preset_id: string }>>;
}

export interface TurnReplayPayload {
  turn: number;
  session_id?: string;
  player_text?: string;
  override_config?: TurnReplayOverrideConfig;
}

export interface BackendTurnReplayResponse {
  dry_run: boolean;
  turn: number;
  entries: DialogueLine[];
  trace: BackendTurnTrace;
}

export interface ReplayNpcLine {
  npc_id?: string;
  speaker: string;
  text: string;
}

export interface TurnReplayResult {
  dry_run: boolean;
  turn: number;
  entries: DialogueLine[];
  player_text: string;
  narration: string;
  npc_lines: ReplayNpcLine[];
  trace: TurnTraceV1;
}
