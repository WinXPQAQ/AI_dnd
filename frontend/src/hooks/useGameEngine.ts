import { useCallback, useEffect, useRef, useState } from 'react';
import {
  consumeTurnStream,
  fetchArchives,
  fetchSession,
  fetchSessionTraces,
  fetchStories,
  readableError,
} from '../api/client';
import type { SavedSession, StartOptions } from '../api/client';
import type {
  ArchiveInfo,
  DialogueLine,
  StoryInfo,
  TurnDiffSummary,
  TurnTrace,
} from '../types';
import { computeTurnDiff, deriveDiffFromTrace } from '../utils/worldDiff';

function mergeTrace(list: TurnTrace[], incoming: TurnTrace): TurnTrace[] {
  const index = list.findIndex((item) => item.turn === incoming.turn);
  if (index === -1) return [...list, incoming].sort((a, b) => a.turn - b.turn);
  const next = [...list];
  next[index] = incoming;
  return next;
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

  const [stories, setStories] = useState<StoryInfo[]>([]);
  const [storiesSupported, setStoriesSupported] = useState(false);
  const [selectedStoryId, setSelectedStoryId] = useState<string>('');

  const [traces, setTraces] = useState<TurnTrace[]>([]);
  const [tracesSupported, setTracesSupported] = useState(false);
  const [turnDiffs, setTurnDiffs] = useState<Record<number, TurnDiffSummary>>({});

  const locked = useRef(false);
  const retry = useRef<{ requestId: string; sessionId: string; turn: number; text: string } | null>(null);
  const archiveRequest = useRef(0);

  const syncTraces = useCallback(async (sessionId: string | null) => {
    if (!sessionId) {
      setTraces([]);
      setTurnDiffs({});
      return;
    }
    try {
      const result = await fetchSessionTraces();
      setTracesSupported(result.supported);
      setTraces(result.traces);
      if (result.traces.length > 0) {
        const derived: Record<number, TurnDiffSummary> = {};
        for (const t of result.traces) {
          const diff = deriveDiffFromTrace(t);
          if (diff) derived[t.turn] = diff;
        }
        setTurnDiffs(derived);
      } else {
        setTurnDiffs({});
      }
    } catch {
      // Non-fatal: inspector gracefully falls back to WorldView snapshot
    }
  }, []);

  const refreshArchives = useCallback(async () => {
    const request = ++archiveRequest.current;
    setArchivesLoading(true);
    setArchiveError('');
    try {
      const list = await fetchArchives();
      if (request === archiveRequest.current) setArchives(list);
    } catch (e) {
      if (request === archiveRequest.current) setArchiveError(readableError(e));
    } finally {
      if (request === archiveRequest.current) setArchivesLoading(false);
    }
  }, []);

  const refreshStories = useCallback(async () => {
    const data = await fetchStories();
    if (data && data.stories.length > 0) {
      setStories(data.stories);
      setStoriesSupported(true);
      setSelectedStoryId((prev) => prev || data.current_story_id || data.stories[0].id);
    } else {
      setStoriesSupported(false);
    }
  }, []);

  useEffect(() => {
    let live = true;
    fetchSession()
      .then((data) => {
        if (!live) return;
        setSession(data);
        if (data.story_id) setSelectedStoryId(data.story_id);
        void syncTraces(data.session_id);
      })
      .catch((e) => {
        if (live) setError(readableError(e));
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    void refreshArchives();
    void refreshStories();
    return () => {
      live = false;
    };
  }, [refreshArchives, refreshStories, syncTraces]);

  const startSession = async (options: StartOptions) => {
    if (locked.current || loading) return false;
    locked.current = true;
    setBusy(true);
    setError('');
    try {
      const payload: StartOptions =
        'session_name' in options && !options.story_id && storiesSupported && selectedStoryId
          ? { ...options, story_id: selectedStoryId }
          : options;
      const saved = await fetchSession(payload);
      if (!saved.session_id || !saved.world_view) throw new Error('未能打开冒险存档。');
      retry.current = null;
      setArchiveChanged(false);
      setSession(saved);
      if (saved.story_id) setSelectedStoryId(saved.story_id);
      setPreview(null);
      setTurnDiffs({});
      void refreshArchives();
      void syncTraces(saved.session_id);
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
    const prevWorld = current.world_view;
    const entries: DialogueLine[] = [...current.entries, { kind: 'player', text }];
    setPreview([...entries]);

    let active: number | null = null;
    let completed = false;
    let streamedTrace: TurnTrace | null = null;

    const previous = retry.current;
    const requestId =
      previous &&
      previous.sessionId === session.session_id &&
      previous.turn === session.turn_counter &&
      previous.text === text
        ? previous.requestId
        : Array.from(crypto.getRandomValues(new Uint32Array(4)), (n) =>
            n.toString(16).padStart(8, '0'),
          ).join('');
    retry.current = { requestId, sessionId: session.session_id, turn: session.turn_counter, text };

    try {
      const response = await fetch('/api/turn/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({
          player_text: text,
          request_id: requestId,
          expected_turn: current.turn_counter,
          session_id: current.session_id,
        }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error((body as { error?: string }).error || `回合未能提交（${response.status}）`);
      }

      await consumeTurnStream(response, (event) => {
        if (event.type === 'error') throw new Error(event.message || '本回合未能完成。');

        if (event.type === 'trace' && event.trace) {
          streamedTrace = event.trace;
          setTracesSupported(true);
          setTraces((prev) => mergeTrace(prev, event.trace!));
          return;
        }

        if (event.type === 'complete') {
          if (!event.world_view || typeof event.turn_counter !== 'number') {
            throw new Error('未能确认回合结果。');
          }
          const finalTrace = event.trace ?? streamedTrace;
          if (finalTrace) {
            setTracesSupported(true);
            setTraces((prev) => mergeTrace(prev, finalTrace));
          }
          const diff = computeTurnDiff(event.turn_counter, prevWorld, event.world_view, finalTrace);
          if (diff) {
            setTurnDiffs((prev) => ({ ...prev, [event.turn_counter!]: diff }));
          }
          setSession({
            ...current,
            entries: event.entries ?? [...entries],
            world_view: event.world_view,
            turn_counter: event.turn_counter,
          });
          setPreview(null);
          completed = true;
          return;
        }

        if (event.type === 'narration_end' || event.type === 'npc_line_end') {
          active = null;
          return;
        }

        const kind =
          event.type === 'narration_chunk' || event.type === 'narration'
            ? 'dm'
            : event.type === 'npc_chunk' || event.type === 'npc_line'
              ? 'npc'
              : null;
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
        const saved = await fetchSession();
        if (saved.session_id !== current.session_id) {
          setArchiveChanged(true);
          setError('浏览器已切换存档。重新载入此局后，可以继续刚才的行动。');
          return false;
        }
        setSession(saved);
        void syncTraces(saved.session_id);
        const committedLine = saved.entries[current.entries.length];
        if (
          saved.turn_counter > current.turn_counter &&
          (committedLine?.request_id
            ? committedLine.request_id === requestId
            : committedLine?.kind === 'player' && committedLine.text === text)
        ) {
          if (saved.world_view) {
            const diff = computeTurnDiff(saved.turn_counter, prevWorld, saved.world_view, null);
            if (diff) setTurnDiffs((prev) => ({ ...prev, [saved.turn_counter]: diff }));
          }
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

  return {
    session,
    messages: preview ?? session?.entries ?? [],
    loading,
    busy,
    error,
    archiveChanged,
    archives,
    archiveError,
    archivesLoading,
    refreshArchives,
    stories,
    storiesSupported,
    selectedStoryId,
    setSelectedStoryId,
    traces,
    tracesSupported,
    turnDiffs,
    startSession,
    sendTurn,
  };
}
