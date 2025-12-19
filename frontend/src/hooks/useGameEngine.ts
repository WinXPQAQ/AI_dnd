import { useState, useEffect, useCallback, useRef } from 'react';
import type { DialogueLine, SessionState, WorldView, HistoryResponse, ArchiveInfo } from '../types';

type StartSessionOptions = {
    archiveId?: string;
    sessionName?: string;
};

export function useGameEngine() {
    const [messages, setMessages] = useState<DialogueLine[]>([]);
    const [world, setWorld] = useState<WorldView | null>(null);
    const [isBusy, setIsBusy] = useState(false);
    const [sessionId, setSessionId] = useState<string | null>(null);
    const [isConnected, setIsConnected] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [archives, setArchives] = useState<ArchiveInfo[]>([]);
    const [archivesLoading, setArchivesLoading] = useState(false);

    // Track if we've ever streamed - once we have, don't let polling overwrite
    const hasStreamedRef = useRef(false);
    const sessionRef = useRef(sessionId);
    sessionRef.current = sessionId;

    const fetchSession = useCallback(async () => {
        try {
            const res = await fetch('/api/session', { credentials: 'include' });
            const data: SessionState = await res.json();
            if (data.session_id) {
                setSessionId(data.session_id);
                setWorld(data.world_view);
                setIsConnected(true);
            }
        } catch (e) {
            console.error("Failed to connect", e);
            setIsConnected(false);
        }
    }, []);

    const syncHistory = useCallback(async () => {
        // NEVER sync if we've already received streaming data
        if (!sessionRef.current || hasStreamedRef.current) return;
        try {
            const res = await fetch('/api/session/history', { credentials: 'include' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data: HistoryResponse = await res.json();
            setMessages(data.entries);
        } catch (e: any) {
            console.error("Sync failed", e);
        }
    }, []);

    const fetchArchives = useCallback(async () => {
        setArchivesLoading(true);
        try {
            const res = await fetch('/api/session/archives', { credentials: 'include' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            setArchives(Array.isArray(data.archives) ? data.archives : []);
        } catch (e) {
            console.error('Failed to load archives', e);
        } finally {
            setArchivesLoading(false);
        }
    }, []);

    const startSession = async (options?: StartSessionOptions) => {
        setIsBusy(true);
        setError(null);
        hasStreamedRef.current = false; // Reset on new session
        try {
            const payload: Record<string, string> = {};
            if (options?.archiveId) {
                payload.dialogue_id = options.archiveId;
            }
            if (options?.sessionName) {
                payload.session_name = options.sessionName;
            }
            const res = await fetch('/api/session/start', {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            setSessionId(data.session_id);
            setWorld(data.world_view);

            // Display opening text immediately if available
            if (data.opening) {
                setMessages([{
                    kind: 'dm',
                    text: data.opening,
                    timestamp: Date.now() / 1000
                }]);
                hasStreamedRef.current = true; // Mark as streamed to prevent polling from overwriting
            }
        } catch (e: any) {
            console.error("Start session failed", e);
            setError(e.message || "Failed to start session");
        } finally {
            setIsBusy(false);
        }
    };

    const sendTurn = async (text: string) => {
        if (!text.trim()) return;
        setIsBusy(true);
        setError(null);

        // Optimistic update for player message
        const tempUserMsg: DialogueLine = { kind: 'player', text, timestamp: Date.now() / 1000 };
        setMessages(prev => [...prev, tempUserMsg]);

        try {
            const res = await fetch('/api/turn/stream', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ player_text: text }),
                credentials: 'include'
            });

            if (!res.ok) {
                const errorData = await res.json().catch(() => ({}));
                throw new Error(errorData.error || `HTTP ${res.status}`);
            }
            if (!res.body) throw new Error('No response body');

            const reader = res.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop() || '';

                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        try {
                            const event = JSON.parse(line.slice(6));

                            switch (event.type) {
                                case 'narration_chunk':
                                    // 流式旁白 - 追加到最后一条 dm 消息，或创建新消息
                                    hasStreamedRef.current = true;
                                    setMessages(prev => {
                                        const last = prev[prev.length - 1];
                                        if (last && last.kind === 'dm' && last._streaming) {
                                            // 追加到现有流式消息
                                            return [
                                                ...prev.slice(0, -1),
                                                { ...last, text: last.text + event.text }
                                            ];
                                        } else {
                                            // 创建新的流式消息
                                            return [...prev, {
                                                kind: 'dm' as const,
                                                text: event.text,
                                                timestamp: Date.now() / 1000,
                                                _streaming: true
                                            }];
                                        }
                                    });
                                    break;
                                case 'narration_end':
                                    // 旁白结束 - 标记消息为完成
                                    setMessages(prev => {
                                        const last = prev[prev.length - 1];
                                        if (last && last.kind === 'dm' && last._streaming) {
                                            return [
                                                ...prev.slice(0, -1),
                                                { ...last, _streaming: false }
                                            ];
                                        }
                                        return prev;
                                    });
                                    break;
                                case 'narration':
                                    // 兼容旧的完整旁白事件
                                    hasStreamedRef.current = true;
                                    setMessages(prev => [...prev, {
                                        kind: 'dm',
                                        text: event.text,
                                        timestamp: Date.now() / 1000
                                    }]);
                                    break;
                                case 'npc_chunk':
                                    // 流式 NPC 对话 - 追加到最后一条匹配的 npc 消息
                                    hasStreamedRef.current = true;
                                    setMessages(prev => {
                                        const last = prev[prev.length - 1];
                                        if (last && last.kind === 'npc' && last._streaming && last._npcId === event.npc_id) {
                                            return [
                                                ...prev.slice(0, -1),
                                                { ...last, text: last.text + event.text }
                                            ];
                                        } else {
                                            return [...prev, {
                                                kind: 'npc' as const,
                                                speaker: event.name || event.npc_id,
                                                text: event.text,
                                                timestamp: Date.now() / 1000,
                                                _streaming: true,
                                                _npcId: event.npc_id
                                            }];
                                        }
                                    });
                                    break;
                                case 'npc_line_end':
                                    // NPC 对话结束
                                    setMessages(prev => {
                                        const last = prev[prev.length - 1];
                                        if (last && last.kind === 'npc' && last._streaming && last._npcId === event.npc_id) {
                                            return [
                                                ...prev.slice(0, -1),
                                                { ...last, _streaming: false }
                                            ];
                                        }
                                        return prev;
                                    });
                                    break;
                                case 'npc_line':
                                    // 兼容旧的完整 NPC 对话事件
                                    hasStreamedRef.current = true;
                                    setMessages(prev => [...prev, {
                                        kind: 'npc',
                                        speaker: event.name || event.npc_id,
                                        text: event.text,
                                        timestamp: Date.now() / 1000
                                    }]);
                                    break;
                                case 'complete':
                                    if (event.world_view) {
                                        setWorld(event.world_view);
                                    }
                                    break;
                                case 'error':
                                    setError(event.message);
                                    break;
                            }
                        } catch (parseError) {
                            console.warn('Failed to parse SSE event:', line);
                        }
                    }
                }
            }
        } catch (e: any) {
            console.error("Turn failed", e);
            setError(e.message || "Failed to send turn");
        } finally {
            setIsBusy(false);
        }
    };

    // Initial load
    useEffect(() => {
        fetchSession();
        fetchArchives();
    }, [fetchSession, fetchArchives]);

    // Polling - DISABLED once we've started streaming to prevent overwrites
    useEffect(() => {
        if (!sessionId || isBusy || hasStreamedRef.current) return;
        const timer = setInterval(syncHistory, 6000);
        return () => clearInterval(timer);
    }, [sessionId, syncHistory, isBusy]);

    return {
        messages,
        world,
        isBusy,
        isConnected,
        isSessionActive: !!sessionId,
        error,
        startSession,
        sendTurn,
        archives,
        archivesLoading,
        refreshArchives: fetchArchives
    };
}
