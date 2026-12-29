import type {
  ArchiveInfo,
  BackendTurnReplayResponse,
  BackendTurnTrace,
  DevModelsResponse,
  DevModelsUpdatePayload,
  DialogueLine,
  ModelProbePayload,
  ModelProbeResponse,
  ModelRoleKey,
  ReplayNpcLine,
  SessionState,
  StoryInfo,
  TraceCueItem,
  TraceEventItem,
  TraceModelCallItem,
  TurnChange,
  TurnReplayOverrideConfig,
  TurnReplayPayload,
  TurnReplayResult,
  TurnTraceV1,
  WorldView,
} from '../types';
import type { SoftAdjudicationFeedback } from '../types/softAdjudication';

export type SavedSession = SessionState & { entries: DialogueLine[] };
export type StartOptions =
  | { dialogue_id: string; story_id?: string }
  | { session_name: string; story_id?: string; class_id?: string; companion_id?: string | null };

export interface TurnStreamEvent {
  type: string;
  text?: string;
  hint?: string;
  whisper?: boolean;
  message?: string;
  status?: number;
  name?: string;
  npc_id?: string;
  faction?: 'party' | 'hostile' | 'neutral' | string;
  soft_ruling?: SoftAdjudicationFeedback | null;
  session_id?: string;
  player_name?: string;
  world_view?: WorldView;
  narration?: string;
  npc_lines?: {
    npc_id?: string;
    name?: string;
    faction?: 'party' | 'hostile' | 'neutral' | string;
    text: string;
    whisper?: boolean;
  }[];
  turn_entries?: DialogueLine[];
  entries?: DialogueLine[];
  changes?: TurnChange[];
  trace?: BackendTurnTrace;
  turn_counter?: number;
}

export class ApiNotAvailableError extends Error {
  status: number;
  constructor(status: number, message = '该接口尚未在当前后端部署') {
    super(message);
    this.name = 'ApiNotAvailableError';
    this.status = status;
  }
}

export class ApiAuthError extends Error {
  status: number;
  constructor(status: number, message = '调试凭证无效或无权访问该受控接口') {
    super(message);
    this.name = 'ApiAuthError';
    this.status = status;
  }
}

export class ApiHttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiHttpError';
    this.status = status;
  }
}

function debugHeaders(debugToken: string, extra?: Record<string, string>): HeadersInit {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  if (debugToken.trim()) {
    headers['X-Debug-Token'] = debugToken.trim();
  }
  return headers;
}

export async function apiJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, { credentials: 'same-origin', ...options });
  if (response.status === 401 || response.status === 403) {
    const body = await response.json().catch(() => ({}));
    const msg =
      (body as { error?: string; message?: string }).error ||
      (body as { message?: string }).message ||
      `调试凭证无效或无访问权限（HTTP ${response.status}）`;
    throw new ApiAuthError(response.status, msg);
  }
  if (response.status === 404 || response.status === 405 || response.status === 501) {
    throw new ApiNotAvailableError(response.status);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiHttpError(
      response.status,
      (body as { error?: string; message?: string }).error ||
        (body as { message?: string }).message ||
        `请求失败（${response.status}）`,
    );
  }
  return response.json() as Promise<T>;
}

export function readableError(error: unknown): string {
  if (error instanceof TypeError) return '暂时连不上游戏服务，请检查连接后重试。';
  return error instanceof Error ? error.message : '请求没有完成，请再试一次。';
}

export async function fetchSession(options?: StartOptions): Promise<SavedSession> {
  const session = options
    ? await apiJson<SessionState>('/api/session/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(options),
      })
    : await apiJson<SessionState>('/api/session');

  if (!session.session_id) return { ...session, entries: [] };
  const entries =
    session.entries ??
    (await apiJson<{ entries: DialogueLine[] }>('/api/session/history')).entries;
  return { ...session, entries };
}

export async function fetchArchives(): Promise<ArchiveInfo[]> {
  const result = await apiJson<{ archives: ArchiveInfo[] }>('/api/session/archives');
  return result.archives;
}

export async function fetchStories(): Promise<{
  current_story_id: string;
  stories: StoryInfo[];
}> {
  return apiJson<{ current_story_id: string; stories: StoryInfo[] }>('/api/stories');
}

function traceBudget(budget: BackendTurnTrace['budget']) {
  return budget && typeof budget.used === 'number' && typeof budget.limit === 'number'
    ? { budget }
    : {};
}

export function normalizeBackendTrace(
  sessionId: string,
  raw: BackendTurnTrace,
  sourceEndpoint: TurnTraceV1['source_endpoint'] = '/api/session/traces',
): TurnTraceV1 {
  const events: TraceEventItem[] = [];
  const diff = raw.world_diff;

  if (
    raw.dm?.proposed_steps?.length ||
    raw.dm?.intent_source === 'dm_adjudicate' ||
    raw.dm?.intent_source === 'gibberish'
  ) {
    events.push({
      kind: 'dm_steps',
      steps:
        raw.dm.proposed_steps?.length
          ? raw.dm.proposed_steps.join(' → ')
          : raw.dm.intent_source === 'gibberish'
            ? 'gibberish'
            : 'dm_adjudicate',
      intent_source: raw.dm.intent_source || 'unknown',
      ...(raw.dm.adjudication_kind ? { adjudication_kind: raw.dm.adjudication_kind } : {}),
    });
  }

  const toolCalls = Array.isArray(raw.dm?.tool_calls) ? raw.dm.tool_calls : [];
  for (const call of toolCalls) {
    events.push({
      kind: 'dm_tool_call',
      tool: call.tool,
      ok: call.ok,
      ...(call.args && Object.keys(call.args).length > 0 ? { args: call.args } : {}),
      ...(call.reason ? { reason: call.reason } : {}),
    });
  }

  const npcActions = Array.isArray(raw.npc_actions) ? raw.npc_actions : [];
  for (const act of npcActions) {
    events.push({
      kind: 'npc_autonomous_action',
      actor_id: act.npc_id,
      name: act.name,
      decision: act.decision,
      ...(act.action ? { action: act.action } : {}),
      ...(act.reason ? { reason: act.reason } : {}),
    });
  }

  const clockDelta =
    raw.clock_delta && typeof raw.clock_delta.minutes === 'number' ? raw.clock_delta : null;
  if (clockDelta) {
    events.push({
      kind: 'clock_delta_adjudicated',
      minutes: clockDelta.minutes,
      ...(clockDelta.reason ? { reason: clockDelta.reason } : {}),
    });
  }

  if (diff) {
    if (diff.time_delta_min > 0 || diff.time_from !== diff.time_to) {
      events.push({
        kind: 'world_clock_advanced',
        from: diff.time_from,
        to: diff.time_to,
        delta_min: diff.time_delta_min,
      });
    }
    if (diff.location_from && diff.location_to && diff.location_from !== diff.location_to) {
      events.push({
        kind: 'location_changed',
        from: diff.location_from,
        to: diff.location_to,
      });
    }
    for (const item of diff.items_added ?? []) {
      events.push({ kind: 'item_transferred', op: 'add', item });
    }
    for (const item of diff.items_removed ?? []) {
      events.push({ kind: 'item_transferred', op: 'remove', item });
    }
    for (const clue of diff.clues_added ?? []) {
      events.push({ kind: 'fact_witnessed', clue });
    }
    for (const npc of diff.npcs_entered ?? []) {
      events.push({ kind: 'npc_entered', actor_id: npc });
    }
    for (const npc of diff.npcs_left ?? []) {
      events.push({ kind: 'npc_left', actor_id: npc });
    }
    for (const fact of diff.committed_facts ?? []) {
      events.push({ kind: 'fact_committed', text: fact });
    }
    for (const rej of diff.rejected_actions ?? []) {
      events.push({ kind: 'action_rejected', detail: rej });
    }
  }

  const cues: TraceCueItem[] = (raw.dm?.director_cues ?? [])
    .filter((cue): cue is NonNullable<typeof cue> => Boolean(cue))
    .map((cue) => ({
      npc_id: cue.npc_id || 'unknown',
      npc_name: cue.npc_name,
      decision: cue.gate_status === 'accepted' ? 'accepted' : 'rejected',
      reason: cue.gate_reason || (cue.gate_status !== 'accepted' ? cue.gate_status : undefined),
      pacing: cue.pacing,
      focus_fact_ids: cue.focus_fact_ids,
      blocked_fact_ids: cue.blocked_fact_ids,
    }));

  const modelCalls: TraceModelCallItem[] = [];
  if (
    raw.dm &&
    (raw.dm.intent_source === 'dm_adjudicate' ||
      raw.dm.intent_source === 'gibberish' ||
      (raw.dm.model && raw.dm.intent_source !== 'rule'))
  ) {
    modelCalls.push({
      role: 'dm',
      model: raw.dm.model || 'deterministic',
      duration_ms: Math.round(raw.dm.latency_ms ?? 0),
      first_text_ms:
        typeof raw.dm.first_text_ms === 'number' ? Math.round(raw.dm.first_text_ms) : null,
      allowed_fact_ids: [],
      intent_source: raw.dm.intent_source,
      ...(raw.dm.adjudication_kind ? { adjudication_kind: raw.dm.adjudication_kind } : {}),
    });
  }

  for (const npc of raw.npcs ?? []) {
    modelCalls.push({
      role: 'npc',
      actor_id: npc.npc_id,
      actor_name: npc.npc_name,
      model: npc.model || 'unknown',
      duration_ms: Math.round(npc.latency_ms ?? 0),
      first_text_ms:
        typeof npc.first_text_ms === 'number' ? Math.round(npc.first_text_ms) : null,
      allowed_fact_ids: Array.isArray(npc.context_summary?.allowed_facts)
        ? npc.context_summary.allowed_facts
        : [],
      memory_count: npc.context_summary?.memory_count,
      guardrail_status: npc.guardrail?.status,
      guardrail_reason: npc.guardrail?.reason,
    });
  }

  if (raw.narrator?.model) {
    modelCalls.push({
      role: 'narrator',
      model: raw.narrator.model,
      duration_ms: Math.round(raw.narrator.latency_ms ?? 0),
      first_text_ms:
        typeof raw.narrator.first_text_ms === 'number'
          ? Math.round(raw.narrator.first_text_ms)
          : null,
      allowed_fact_ids: Array.isArray(raw.narrator.input_facts)
        ? raw.narrator.input_facts.map((_, i) => `committed_fact_${i + 1}`)
        : [],
    });
  }

  return {
    session_id: sessionId,
    turn_counter: raw.turn,
    request_id: raw.request_id,
    player_text: raw.player_text,
    narrator_mode: raw.narrator?.mode,
    source_endpoint: sourceEndpoint,
    events,
    cues,
    model_calls: modelCalls,
    ...(toolCalls.length > 0 ? { tool_calls: toolCalls } : {}),
    ...(npcActions.length > 0 ? { npc_actions: npcActions } : {}),
    ...(clockDelta ? { clock_delta: clockDelta } : {}),
    ...traceBudget(raw.budget),
  };
}

export async function fetchSessionTraces(
  debugToken = '',
): Promise<{ session_id: string | null; traces: TurnTraceV1[] }> {
  const data = await apiJson<{ session_id: string | null; traces: BackendTurnTrace[] }>(
    '/api/session/traces',
    {
      method: 'GET',
      headers: debugHeaders(debugToken),
    },
  );
  const sid = data.session_id || '';
  const list = Array.isArray(data.traces)
    ? data.traces.map((t) => normalizeBackendTrace(sid, t, '/api/session/traces'))
    : [];
  return { session_id: data.session_id, traces: list };
}

async function fetchDevTurnTrace(
  sessionId: string,
  turnCounter: number,
  debugToken: string,
): Promise<TurnTraceV1> {
  const url = `/api/dev/sessions/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(String(turnCounter))}/trace`;
  const data = await apiJson<TurnTraceV1>(url, {
    method: 'GET',
    headers: debugHeaders(debugToken),
  });
  return {
    session_id: data.session_id || sessionId,
    turn_counter: typeof data.turn_counter === 'number' ? data.turn_counter : turnCounter,
    request_id: data.request_id,
    player_text: data.player_text,
    source_endpoint: '/api/dev/trace',
    events: Array.isArray(data.events) ? data.events : [],
    cues: Array.isArray(data.cues) ? data.cues : [],
    model_calls: Array.isArray(data.model_calls) ? data.model_calls : [],
    ...(Array.isArray(data.tool_calls) && data.tool_calls.length > 0
      ? { tool_calls: data.tool_calls }
      : {}),
    ...(Array.isArray(data.npc_actions) && data.npc_actions.length > 0
      ? { npc_actions: data.npc_actions }
      : {}),
    ...(data.clock_delta && typeof data.clock_delta.minutes === 'number'
      ? { clock_delta: data.clock_delta }
      : {}),
    ...traceBudget(data.budget),
  };
}

export async function fetchTurnTrace(
  sessionId: string,
  turnCounter: number,
  debugToken: string,
): Promise<TurnTraceV1> {
  const hasToken = Boolean(debugToken.trim());

  // When both sessionId and debugToken are present, prefer /api/dev/sessions/:id/turns/:n/trace
  // which always returns full include_details=True events/cues/model_calls/allowed_fact_ids.
  // Fallback to /api/session/traces only on 404.
  if (sessionId && hasToken) {
    try {
      return await fetchDevTurnTrace(sessionId, turnCounter, debugToken);
    } catch (err) {
      if (!(err instanceof ApiNotAvailableError && err.status === 404)) {
        throw err;
      }
    }

    const res = await fetchSessionTraces(debugToken);
    if (!res.session_id || res.session_id === sessionId) {
      const match = res.traces.find((t) => t.turn_counter === turnCounter);
      if (match) return match;
      return {
        session_id: sessionId,
        turn_counter: turnCounter,
        source_endpoint: '/api/session/traces',
        events: [],
        cues: [],
        model_calls: [],
      };
    }
    throw new ApiNotAvailableError(404, '当前存档没有这个回合的调试记录。');
  }

  // Without debugToken, try /api/session/traces first and fallback to /api/dev/.../trace on 404.
  try {
    const res = await fetchSessionTraces(debugToken);
    if (!res.session_id || res.session_id === sessionId) {
      const match = res.traces.find((t) => t.turn_counter === turnCounter);
      if (match) return match;
      return {
        session_id: sessionId,
        turn_counter: turnCounter,
        source_endpoint: '/api/session/traces',
        events: [],
        cues: [],
        model_calls: [],
      };
    }
  } catch (err) {
    if (!(err instanceof ApiNotAvailableError)) {
      throw err;
    }
  }

  return fetchDevTurnTrace(sessionId, turnCounter, debugToken);
}

function sanitizeOverrideConfig(
  override?: TurnReplayOverrideConfig,
): TurnReplayOverrideConfig | undefined {
  if (!override) return undefined;
  const clean: TurnReplayOverrideConfig = {};
  if (override.narrator_mode === 'template' || override.narrator_mode === 'llm') {
    clean.narrator_mode = override.narrator_mode;
  }
  if (override.roles) {
    const cleanRoles: Partial<Record<ModelRoleKey, { preset_id: string }>> = {};
    const allowedRoles: ModelRoleKey[] = ['dm', 'npc', 'narrator'];
    for (const role of allowedRoles) {
      const presetId = override.roles[role]?.preset_id?.trim();
      if (presetId) {
        cleanRoles[role] = { preset_id: presetId };
      }
    }
    if (Object.keys(cleanRoles).length > 0) {
      clean.roles = cleanRoles;
    }
  }
  return Object.keys(clean).length > 0 ? clean : undefined;
}

export async function replayTurn(
  payload: TurnReplayPayload,
  debugToken: string,
): Promise<TurnReplayResult> {
  const body: Record<string, unknown> = {
    turn: payload.turn,
  };
  if (payload.session_id) {
    body.session_id = payload.session_id;
  }
  const trimmedText = payload.player_text?.trim();
  if (trimmedText) {
    body.player_text = trimmedText;
  }
  const safeOverride = sanitizeOverrideConfig(payload.override_config);
  if (safeOverride) {
    body.override_config = safeOverride;
  }

  const data = await apiJson<BackendTurnReplayResponse>('/api/turn/replay', {
    method: 'POST',
    headers: debugHeaders(debugToken, { 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  });

  const entries: DialogueLine[] = Array.isArray(data.entries) ? data.entries : [];
  const narrationParts = entries
    .filter((entry) => entry.kind === 'dm' && entry.text)
    .map((entry) => entry.text.trim())
    .filter(Boolean);
  const npcLines: ReplayNpcLine[] = entries
    .filter((entry) => entry.kind === 'npc' && entry.text)
    .map((entry) => ({
      npc_id: entry.npc_id,
      speaker: entry.speaker || entry.npc_id || 'NPC',
      text: entry.text.trim(),
    }));
  const playerEntry = entries.find((entry) => entry.kind === 'player');
  const sid = payload.session_id || '';
  const normalizedTrace = data.trace
    ? normalizeBackendTrace(sid, data.trace, '/api/turn/replay')
    : {
        session_id: sid,
        turn_counter: data.turn ?? payload.turn,
        source_endpoint: '/api/turn/replay' as const,
        events: [],
        cues: [],
        model_calls: [],
      };

  return {
    dry_run: Boolean(data.dry_run),
    turn: typeof data.turn === 'number' ? data.turn : payload.turn,
    entries,
    player_text: playerEntry?.text || normalizedTrace.player_text || trimmedText || '',
    narration: narrationParts.join('\n\n'),
    npc_lines: npcLines,
    trace: normalizedTrace,
  };
}

function normalizeModelsResponse(raw: DevModelsResponse): DevModelsResponse {
  const presets = Array.isArray(raw.presets)
    ? raw.presets.map((p) => ({
        ...p,
        preset_id: p.preset_id || p.id || '',
      }))
    : [];
  return {
    narrator_mode: raw.narrator_mode === 'llm' ? 'llm' : 'template',
    roles: raw.roles ?? {},
    presets,
    profiles: Array.isArray(raw.profiles) ? raw.profiles : [],
  };
}

export async function fetchModelsConfig(debugToken = ''): Promise<DevModelsResponse> {
  const data = await apiJson<DevModelsResponse>('/api/models/config', {
    method: 'GET',
    headers: debugHeaders(debugToken),
  });
  return normalizeModelsResponse(data);
}

export async function updateModelsConfig(
  payload: DevModelsUpdatePayload,
  debugToken = '',
): Promise<DevModelsResponse> {
  const data = await apiJson<DevModelsResponse>('/api/models/config', {
    method: 'POST',
    headers: debugHeaders(debugToken, { 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return normalizeModelsResponse(data);
}

export async function probeModelPreset(
  payload: ModelProbePayload,
  debugToken = '',
): Promise<ModelProbeResponse> {
  return apiJson<ModelProbeResponse>('/api/models/probe', {
    method: 'POST',
    headers: debugHeaders(debugToken, { 'Content-Type': 'application/json' }),
    body: JSON.stringify({ preset_id: payload.preset_id }),
  });
}

export async function fetchDevModels(debugToken: string): Promise<DevModelsResponse> {
  const data = await apiJson<DevModelsResponse>('/api/dev/models', {
    method: 'GET',
    headers: debugHeaders(debugToken),
  });
  return normalizeModelsResponse(data);
}

export async function updateDevModels(
  payload: DevModelsUpdatePayload,
  debugToken: string,
): Promise<DevModelsResponse> {
  const data = await apiJson<DevModelsResponse>('/api/dev/models', {
    method: 'POST',
    headers: debugHeaders(debugToken, { 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return normalizeModelsResponse(data);
}

export async function consumeTurnStream(
  response: Response,
  onEvent: (event: TurnStreamEvent) => void,
): Promise<void> {
  if (!response.body) throw new Error('连接没有返回可读的内容。');
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';

  function processLine(line: string) {
    if (line.startsWith('data:')) {
      const value = line.slice(5).trim();
      if (value) onEvent(JSON.parse(value) as TurnStreamEvent);
    }
  }

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split('\n');
      pending = lines.pop() || '';
      for (const line of lines) processLine(line);
    }
    if (pending) processLine(pending);
  } finally {
    reader.releaseLock();
  }
}
