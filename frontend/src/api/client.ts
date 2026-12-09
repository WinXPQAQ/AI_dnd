import type {
  ArchiveInfo,
  DialogueLine,
  ModelConfigPatch,
  ModelConfigResponse,
  ModelProbeRequest,
  ModelProbeResponse,
  ReplayRequest,
  ReplayResponse,
  SessionState,
  StoriesResponse,
  TracesResponse,
  TurnTrace,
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
  name?: string;
  npc_id?: string;
  world_view?: WorldView;
  entries?: DialogueLine[];
  turn_counter?: number;
  trace?: TurnTrace;
}

export class ApiNotAvailableError extends Error {
  status: number;
  constructor(status: number, message = '该接口尚未在当前后端部署') {
    super(message);
    this.name = 'ApiNotAvailableError';
    this.status = status;
  }
}

export async function apiJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, { credentials: 'same-origin', ...options });
  if (response.status === 404 || response.status === 405 || response.status === 501) {
    throw new ApiNotAvailableError(response.status);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error((body as { error?: string }).error || `请求失败（${response.status}）`);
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

export async function fetchStories(): Promise<StoriesResponse | null> {
  try {
    return await apiJson<StoriesResponse>('/api/stories');
  } catch (err) {
    if (err instanceof ApiNotAvailableError) return null;
    return null;
  }
}

export async function fetchSessionTraces(): Promise<{ supported: boolean; traces: TurnTrace[] }> {
  try {
    const data = await apiJson<TracesResponse>('/api/session/traces');
    return { supported: true, traces: Array.isArray(data.traces) ? data.traces : [] };
  } catch (err) {
    if (err instanceof ApiNotAvailableError) {
      return { supported: false, traces: [] };
    }
    throw err;
  }
}

export async function fetchModelConfig(): Promise<ModelConfigResponse> {
  return apiJson<ModelConfigResponse>('/api/models/config');
}

export async function updateModelConfig(patch: ModelConfigPatch): Promise<ModelConfigResponse> {
  return apiJson<ModelConfigResponse>('/api/models/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
}

export async function probeModelEndpoint(req: ModelProbeRequest): Promise<ModelProbeResponse> {
  return apiJson<ModelProbeResponse>('/api/models/probe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
}

export async function replayTurn(req: ReplayRequest): Promise<ReplayResponse> {
  return apiJson<ReplayResponse>('/api/turn/replay', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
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
