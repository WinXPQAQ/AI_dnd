import { useState, useEffect, useCallback, useRef } from 'react';
import type { DialogueLine, SessionState, WorldView, HistoryResponse } from '../types';

export function useGameEngine() {
    const [messages, setMessages] = useState<DialogueLine[]>([]);
    const [world, setWorld] = useState<WorldView | null>(null);
    const [isBusy, setIsBusy] = useState(false);
    const [sessionId, setSessionId] = useState<string | null>(null);
    const [isConnected, setIsConnected] = useState(false);
    const [error, setError] = useState<string | null>(null);

    // Polling ref to avoid closure staleness if needed, though simple useEffect is fine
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
                if (data.opening && messages.length === 0) {
                    // If just loaded and has opening, we might want to ensure it's in history
                    // But usually history sync covers it.
                }
            }
        } catch (e) {
            console.error("Failed to connect", e);
            // Don't set global error for background polling of session check
            setIsConnected(false);
        }
    }, [messages.length]);

    const syncHistory = useCallback(async () => {
        if (!sessionRef.current) return;
        try {
            const res = await fetch('/api/session/history', { credentials: 'include' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data: HistoryResponse = await res.json();
            // Simple diff or replace. For a demo, replace is safer to ensure consistency.
            // We map backend 'kind' to our types.
            setMessages(data.entries);

            // Also update world view if available (usually returned in turn response, but good to keep fresh)
            // Actually /session/history returns turn_counter but not full world view.
            // World view is updated on turn or initial load.
        } catch (e: any) {
            console.error("Sync failed", e);
            setError(e.message || "Failed to sync history");
        }
    }, []);

    const startSession = async () => {
        setIsBusy(true);
        setError(null);
        try {
            const res = await fetch('/api/session/start', { method: 'POST', credentials: 'include' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data: SessionState = await res.json();
            setSessionId(data.session_id);
            setWorld(data.world_view);
            if (data.opening) {
                // The backend adds opening to recent events? Maybe not formatted as dialogue line in history api immediately?
                // In old client: "addEntry('dm', data.opening ...)"
                // We should rely on history sync, but if backend doesn't persist opening in history list, we add local.
                // Looking at backend code: it logs "dm_intro".
                // Backend get_transcript_entries reads from logs. So it should be there.
            }
            await syncHistory();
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
        // Optimistic update
        const tempUserMsg: DialogueLine = { kind: 'player', text, timestamp: Date.now() / 1000 };
        setMessages(prev => [...prev, tempUserMsg]);

        try {
            const res = await fetch('/api/turn', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ player_text: text }),
                credentials: 'include'
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            if (data.world_view) {
                setWorld(data.world_view);
            }
            // After turn, sync full history including DM response
            await syncHistory();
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
    }, [fetchSession]);

    // Polling
    useEffect(() => {
        if (!sessionId) return;
        const timer = setInterval(syncHistory, 2000);
        return () => clearInterval(timer);
    }, [sessionId, syncHistory]);

    return {
        messages,
        world,
        isBusy,
        isConnected,
        isSessionActive: !!sessionId,
        error,
        startSession,
        sendTurn
    };
}
