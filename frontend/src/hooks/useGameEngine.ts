import { useCallback, useEffect, useRef, useState } from 'react';
import type { ArchiveInfo, DialogueLine, SessionState, WorldView } from '../types';

type SavedSession = SessionState & { entries: DialogueLine[] };
type StartOptions = { dialogue_id: string } | { session_name: string };
type TurnEvent = {
  type: string;
  text?: string;
  message?: string;
  name?: string;
  npc_id?: string;
  world_view?: WorldView;
  entries?: DialogueLine[];
  turn_counter?: number;
};

async function json<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, { credentials: 'same-origin', ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || '请求失败（' + response.status + '）');
  }
  return response.json();
}

async function readSession(options?: StartOptions): Promise<SavedSession> {
  const session = options
    ? await json<SessionState>('/api/session/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(options),
      })
    : await json<SessionState>('/api/session');
  if (!session.session_id) return { ...session, entries: [] };
  const entries = session.entries ??
    (await json<{ entries: DialogueLine[] }>('/api/session/history')).entries;
  return { ...session, entries };
}

async function consumeEvents(response: Response, onEvent: (event: TurnEvent) => void) {
  if (!response.body) throw new Error('连接没有返回可读的内容。');
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  function processLine(line: string) {
    if (line.startsWith('data:')) {
      const value = line.slice(5).trim();
      if (value) onEvent(JSON.parse(value));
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

function readableError(e: unknown) {
  if (e instanceof TypeError) return '暂时连不上游戏服务，请检查连接后重试。';
  return e instanceof Error ? e.message : '请求没有完成，请再试一次。';
}

export function useGameEngine() {
  const [session, setSession] = useState<SavedSession | null>(null);
  const [preview, setPreview] = useState<DialogueLine[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [archiveChanged, setArchiveChanged] = useState(false);
  const [archives, setArchives] = useState<ArchiveInfo[]>([]);
  const [archiveError, setArchiveError] = useState('');
  const [archivesLoading, setArchivesLoading] = useState(false);
  const locked = useRef(false);
  const retry = useRef<{ requestId: string; sessionId: string; turn: number; text: string } | null>(null);
  const archiveRequest = useRef(0);

  const refreshArchives = useCallback(async () => {
    const request = ++archiveRequest.current;
    setArchivesLoading(true);
    setArchiveError('');
    try {
      const result = await json<{ archives: ArchiveInfo[] }>('/api/session/archives');
      if (request === archiveRequest.current) setArchives(result.archives);
    } catch (e) {
      if (request === archiveRequest.current) setArchiveError(readableError(e));
    } finally {
      if (request === archiveRequest.current) setArchivesLoading(false);
    }
  }, []);

  useEffect(() => {
    let live = true;
    readSession()
      .then((data) => { if (live) setSession(data); })
      .catch((e) => { if (live) setError(readableError(e)); })
      .finally(() => { if (live) setLoading(false); });
    void refreshArchives();
    return () => { live = false; };
  }, [refreshArchives]);

  const startSession = async (options: StartOptions) => {
    if (locked.current || loading) return false;
    locked.current = true;
    setBusy(true);
    setError('');
    try {
      const saved = await readSession(options);
      if (!saved.session_id || !saved.world_view) throw new Error('未能打开冒险存档。');
      retry.current = null;
      setArchiveChanged(false);
      setSession(saved);
      setPreview(null);
      void refreshArchives();
      return true;
    } catch (e) {
      setError(readableError(e));
      return false;
    } finally {
      locked.current = false;
      setBusy(false);
    }
  };

  const sendTurn = async (action: string) => {
    const text = action.trim();
    if (!text || !session?.session_id || session.world_view?.finished || locked.current) return false;
    locked.current = true;
    setBusy(true);
    setError('');
    const current = session;
    const entries: DialogueLine[] = [...current.entries, { kind: 'player', text }];
    setPreview([...entries]);
    let active: number | null = null;
    let completed = false;
    const previous = retry.current;
    const requestId = previous && previous.sessionId === session.session_id &&
      previous.turn === session.turn_counter && previous.text === text
      ? previous.requestId : Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8, '0')).join('');
    retry.current = { requestId, sessionId: session.session_id, turn: session.turn_counter, text };
    try {
      const response = await fetch('/api/turn/stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
        body: JSON.stringify({ player_text: text, request_id: requestId, expected_turn: current.turn_counter, session_id: current.session_id }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.error || '回合未能提交（' + response.status + '）');
      }
      await consumeEvents(response, (event) => {
        if (event.type === 'error') throw new Error(event.message || '本回合未能完成。');
        if (event.type === 'complete') {
          if (!event.world_view || typeof event.turn_counter !== 'number') throw new Error('未能确认回合结果。');
          setSession({ ...current, entries: event.entries ?? [...entries], world_view: event.world_view, turn_counter: event.turn_counter });
          setPreview(null);
          completed = true;
          return;
        }
        if (event.type === 'narration_end' || event.type === 'npc_line_end') {
          active = null;
          return;
        }
        const kind = event.type === 'narration_chunk' || event.type === 'narration' ? 'dm'
          : event.type === 'npc_chunk' || event.type === 'npc_line' ? 'npc' : null;
        if (!kind || !event.text) return;
        const chunk = event.type.endsWith('_chunk');
        if (!chunk || active === null || entries[active].kind !== kind || entries[active].speaker !== event.name) {
          entries.push({ kind, text: event.text, speaker: event.name });
          active = chunk ? entries.length - 1 : null;
        } else {
          entries[active] = { ...entries[active], text: entries[active].text + event.text };
        }
        setPreview([...entries]);
      });
      if (!completed) throw new Error('连接中断，已尝试恢复存档。');
      retry.current = null;
      return true;
    } catch (e) {
      try {
        const saved = await readSession();
        if (saved.session_id !== current.session_id) {
          setArchiveChanged(true);
          setError('浏览器已切换存档。重新载入此局后，可以继续刚才的行动。');
          return false;
        }
        setSession(saved);
        // A lost final event may follow a successful server commit.
        const action = saved.entries[current.entries.length];
        if (saved.turn_counter > current.turn_counter &&
            (action?.request_id ? action.request_id === requestId : action?.kind === 'player' && action.text === text)) {
          retry.current = null;
          return true;
        }
      } catch {
        // Keep the last committed snapshot while the server is unreachable.
      }
      setError(readableError(e));
      return false;
    } finally {
      locked.current = false;
      setBusy(false);
      setPreview(null);
    }
  };

  return { session, messages: preview ?? session?.entries ?? [], loading, busy, error, archiveChanged,
    archives, archiveError, archivesLoading, refreshArchives, startSession, sendTurn };
}
