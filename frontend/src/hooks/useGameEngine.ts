import { useCallback, useEffect, useRef, useState } from 'react';
import {
  consumeTurnStream,
  fetchArchives,
  fetchSession,
  fetchStories,
  normalizeBackendTrace,
  readableError,
} from '../api/client';
import type { SavedSession, StartOptions } from '../api/client';
import type {
  ArchiveInfo,
  DialogueLine,
  StoryInfo,
  TurnActionInput,
  TurnDiffSummary,
  TurnTraceV1,
  WorldView,
} from '../types';
import { computeTurnDiff } from '../utils/worldDiff';

// StoryTranscript groups passages by player entry index. In D&D 5e, read-only look
// and rejected turns add a transcript entry without incrementing server turn_counter,
// so diff banners must key off the player entry index to stay anchored to their turn.
function resolveDiffIndex(world: WorldView, entries: DialogueLine[], committedTurn: number): number {
  return world.mode === 'dnd5e'
    ? entries.filter((line) => line.kind === 'player').length
    : committedTurn;
}

function createRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return Array.from(crypto.getRandomValues(new Uint32Array(4)), (n) =>
    n.toString(16).padStart(8, '0'),
  ).join('');
}

export function useGameEngine() {
  const [session, setSession] = useState<SavedSession | null>(null);
  const [preview, setPreview] = useState<DialogueLine[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [statusText, setStatusText] = useState('');
  const [error, setError] = useState('');
  const [archiveChanged, setArchiveChanged] = useState(false);

  const [archives, setArchives] = useState<ArchiveInfo[]>([]);
  const [archiveError, setArchiveError] = useState('');
  const [archivesLoading, setArchivesLoading] = useState(false);

  const [stories, setStories] = useState<StoryInfo[]>([]);
  const [selectedStoryId, setSelectedStoryId] = useState('');

  const [turnDiffs, setTurnDiffs] = useState<Record<number, TurnDiffSummary>>({});
  const [sseTraces, setSseTraces] = useState<Record<number, TurnTraceV1>>({});

  const locked = useRef(false);
  const retry = useRef<{
    requestId: string;
    sessionId: string;
    turn: number;
    inputKey: string;
  } | null>(null);
  const archiveRequest = useRef(0);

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

  useEffect(() => {
    let live = true;
    fetchSession()
      .then((data) => {
        if (!live) return;
        setSession(data);
        if (data.story_id) {
          setSelectedStoryId((curr) => curr || data.story_id || '');
        }
      })
      .catch((e) => {
        if (live) setError(readableError(e));
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    fetchStories()
      .then((catalog) => {
        if (!live) return;
        setStories(Array.isArray(catalog.stories) ? catalog.stories : []);
        if (catalog.current_story_id) {
          setSelectedStoryId((curr) => curr || catalog.current_story_id);
        }
      })
      .catch(() => {
        // Older single-story backends may not expose /api/stories; keep graceful empty list.
      });
    void refreshArchives();
    return () => {
      live = false;
    };
  }, [refreshArchives]);

  const startSession = async (options: StartOptions) => {
    if (locked.current || loading) return false;
    locked.current = true;
    setBusy(true);
    setError('');
    setStatusText('');
    try {
      const saved = await fetchSession(options);
      if (!saved.session_id || !saved.world_view) throw new Error('未能打开冒险存档。');
      retry.current = null;
      setArchiveChanged(false);
      setSession(saved);
      if (saved.story_id) {
        setSelectedStoryId(saved.story_id);
      }
      setPreview(null);
      setTurnDiffs({});
      setSseTraces({});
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

  const sendTurn = async (input: TurnActionInput) => {
    const isActionId = 'action_id' in input;
    const actionId = isActionId ? input.action_id.trim() : '';
    const playerText = !isActionId ? input.player_text.trim() : '';
    const displayText = isActionId ? input.display_text.trim() || actionId : playerText;

    if (isActionId && !actionId) return false;
    if (!isActionId && !playerText) return false;
    if (!session?.session_id || session.world_view?.finished || locked.current) return false;

    locked.current = true;
    setBusy(true);
    setStatusText('');
    setError('');

    const current = session;
    const sessionId = current.session_id!;
    const prevWorld = current.world_view;
    const inputKey = isActionId ? `action:${actionId}` : `text:${playerText}`;

    const previous = retry.current;
    const requestId =
      previous &&
      previous.sessionId === sessionId &&
      previous.turn === current.turn_counter &&
      previous.inputKey === inputKey
        ? previous.requestId
        : createRequestId();
    retry.current = {
      requestId,
      sessionId,
      turn: current.turn_counter,
      inputKey,
    };

    const entries: DialogueLine[] = [
      ...current.entries,
      { kind: 'player', text: displayText, request_id: requestId },
    ];
    setPreview([...entries]);

    let active: number | null = null;
    let completed = false;

    const payload = isActionId
      ? {
          session_id: current.session_id,
          expected_turn: current.turn_counter,
          request_id: requestId,
          action_id: actionId,
        }
      : {
          session_id: current.session_id,
          expected_turn: current.turn_counter,
          request_id: requestId,
          player_text: playerText,
        };

    try {
      const response = await fetch('/api/turn/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(
          (body as { error?: string; message?: string }).error ||
            (body as { message?: string }).message ||
            `回合未能提交（${response.status}）`,
        );
      }

      await consumeTurnStream(response, (event) => {
        if (event.type === 'error') {
          throw new Error(
            event.message ||
              (event.status ? `本回合未能完成（${event.status}）。` : '本回合未能完成。'),
          );
        }

        if (event.type === 'status') {
          setStatusText(event.message || event.text || '正在推演本回合…');
          return;
        }

        if (event.type === 'hint') {
          const hintText = (event.text || event.hint || '').trim();
          if (!hintText) return;
          active = null;
          const existingIdx = entries.findIndex(
            (line) => line.kind === 'hint' && line.request_id === requestId,
          );
          if (existingIdx >= 0) {
            entries[existingIdx] = { ...entries[existingIdx], text: hintText };
          } else {
            entries.push({ kind: 'hint', text: hintText, request_id: requestId });
          }
          setPreview([...entries]);
          return;
        }

        if (event.type === 'complete') {
          if (!event.world_view || typeof event.turn_counter !== 'number') {
            throw new Error('未能确认回合结果。');
          }

          let committedEntries: DialogueLine[];
          let turnSliceStart = current.entries.length;
          if (Array.isArray(event.turn_entries) && event.turn_entries.length > 0) {
            committedEntries = [...current.entries, ...event.turn_entries];
          } else if (Array.isArray(event.entries)) {
            committedEntries = [...event.entries];
            turnSliceStart = Math.max(0, committedEntries.length - 1);
            for (let i = committedEntries.length - 1; i >= 0; i--) {
              if (committedEntries[i].kind === 'player') {
                turnSliceStart = i;
                break;
              }
            }
          } else if (
            entries.filter((line) => !(line.kind === 'hint' && line.request_id === requestId))
              .length ===
              current.entries.length + 1 &&
            (event.narration || event.npc_lines?.length)
          ) {
            committedEntries = entries.filter(
              (line) => !(line.kind === 'hint' && line.request_id === requestId),
            );
            if (event.narration) {
              committedEntries.push({
                kind: 'dm',
                text: event.narration,
                ...(event.soft_ruling ? { soft_ruling: event.soft_ruling } : {}),
              });
            }
            if (Array.isArray(event.npc_lines)) {
              for (const line of event.npc_lines) {
                if (line.text) {
                  committedEntries.push({
                    kind: 'npc',
                    speaker: line.name,
                    npc_id: line.npc_id,
                    ...(line.faction ? { faction: line.faction } : {}),
                    text: line.text,
                    ...(line.whisper ? { whisper: true } : {}),
                  });
                }
              }
            }
          } else {
            committedEntries = entries.filter(
              (line) => !(line.kind === 'hint' && line.request_id === requestId),
            );
          }

          const confirmedHint =
            typeof event.hint === 'string' && event.hint.trim() ? event.hint.trim() : null;
          if (confirmedHint) {
            const turnSlice = committedEntries.slice(turnSliceStart);
            const alreadyPresent = turnSlice.some(
              (line) =>
                (line.kind === 'hint' && line.text.trim() === confirmedHint) ||
                (typeof line.hint === 'string' && line.hint.trim() === confirmedHint),
            );
            if (!alreadyPresent) {
              committedEntries.push({
                kind: 'hint',
                text: confirmedHint,
                request_id: requestId,
              });
            }
          }

          const diff = computeTurnDiff(
            event.turn_counter,
            prevWorld,
            event.world_view,
            event.changes,
          );
          if (diff) {
            const index = resolveDiffIndex(event.world_view, committedEntries, event.turn_counter);
            setTurnDiffs((prev) => ({ ...prev, [index]: diff }));
          }

          if (event.trace) {
            const normalized = normalizeBackendTrace(
              event.session_id || sessionId,
              event.trace,
              'sse_complete',
            );
            setSseTraces((prev) => ({ ...prev, [event.turn_counter!]: normalized }));
          }

          setSession({
            ...current,
            player_name: event.player_name ?? current.player_name,
            entries: committedEntries,
            world_view: event.world_view,
            turn_counter: event.turn_counter,
          });
          setPreview(null);
          setStatusText('');
          completed = true;
          return;
        }

        if (event.type === 'narration_end' || event.type === 'npc_line_end') {
          if (
            event.type === 'npc_line_end' &&
            event.whisper &&
            active !== null &&
            entries[active]?.kind === 'npc'
          ) {
            entries[active] = { ...entries[active], whisper: true };
            setPreview([...entries]);
          }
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

        setStatusText('');
        const chunk = event.type.endsWith('_chunk');
        if (
          !chunk ||
          active === null ||
          entries[active].kind !== kind ||
          entries[active].speaker !== event.name
        ) {
          entries.push({
            kind,
            text: event.text,
            speaker: event.name,
            npc_id: event.npc_id,
            ...(kind === 'npc' && event.faction ? { faction: event.faction } : {}),
            ...(kind === 'npc' && event.whisper ? { whisper: true } : {}),
            ...(kind === 'dm' && event.soft_ruling ? { soft_ruling: event.soft_ruling } : {}),
          });
          active = chunk ? entries.length - 1 : null;
        } else {
          entries[active] = {
            ...entries[active],
            text: entries[active].text + event.text,
            ...(kind === 'npc' && event.faction ? { faction: event.faction } : {}),
            ...(kind === 'npc' && event.whisper ? { whisper: true } : {}),
            ...(kind === 'dm' && event.soft_ruling ? { soft_ruling: event.soft_ruling } : {}),
          };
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
        const committedLine = saved.entries[current.entries.length];
        if (
          saved.turn_counter > current.turn_counter &&
          (committedLine?.request_id
            ? committedLine.request_id === requestId
            : committedLine?.kind === 'player' && committedLine.text === displayText)
        ) {
          if (saved.world_view) {
            const diff = computeTurnDiff(saved.turn_counter, prevWorld, saved.world_view, null);
            if (diff) {
              const index = resolveDiffIndex(saved.world_view, saved.entries, saved.turn_counter);
              setTurnDiffs((prev) => ({ ...prev, [index]: diff }));
            }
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
      setStatusText('');
      setPreview(null);
    }
  };

  return {
    session,
    messages: preview ?? session?.entries ?? [],
    loading,
    busy,
    statusText,
    error,
    archiveChanged,
    archives,
    archiveError,
    archivesLoading,
    refreshArchives,
    stories,
    selectedStoryId,
    setSelectedStoryId,
    turnDiffs,
    sseTraces,
    startSession,
    sendTurn,
  };
}
