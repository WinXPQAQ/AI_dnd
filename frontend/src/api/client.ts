import type {
  ArchiveInfo,
  DevModelsResponse,
  DevModelsUpdatePayload,
  DialogueLine,
  SessionState,
  TurnChange,
  TurnTraceV1,
  WorldView,
} from '../types';

export type SavedSession = SessionState & { entries: DialogueLine[] };
export type StartOptions =
  | { dialogue_id: string }
  | { session_name: string; story_id?: string };

export interface TurnStreamEvent {
  type: string;
  text?: string;
  message?: string;
  status?: number;
  name?: string;
  npc_id?: string;
  session_id?: string;
  player_name?: string;
  world_view?: WorldView;
  narration?: string;
  npc_lines?: { npc_id?: string; name?: string; text: string }[];
  turn_entries?: DialogueLine[];
  entries?: DialogueLine[];
  changes?: TurnChange[];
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
    throw new Error(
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

export async function fetchTurnTrace(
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
    events: Array.isArray(data.events) ? data.events : [],
    cues: Array.isArray(data.cues) ? data.cues : [],
    model_calls: Array.isArray(data.model_calls) ? data.model_calls : [],
  };
}

export async function fetchDevModels(debugToken: string): Promise<DevModelsResponse> {
  return apiJson<DevModelsResponse>('/api/dev/models', {
    method: 'GET',
    headers: debugHeaders(debugToken),
  });
}

export async function updateDevModels(
  payload: DevModelsUpdatePayload,
  debugToken: string,
): Promise<DevModelsResponse> {
  return apiJson<DevModelsResponse>('/api/dev/models', {
    method: 'POST',
    headers: debugHeaders(debugToken, { 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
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
