export interface DialogueLine {
    kind: 'dm' | 'player' | 'npc' | 'system' | 'note';
    text: string;
    speaker?: string;
    timestamp?: number;
    // 流式输出状态
    _streaming?: boolean;
    _npcId?: string;
}

export interface WorldView {
    time: string;
    weather: string;
    current_location: {
        id: string;
        detail: {
            name: string;
            description: string;
        }
    };
    active_npcs: Array<{
        npc_id: string;
        name: string;
    }>;
}

export interface SessionState {
    initialized: boolean;
    session_id: string | null;
    turn_counter: number;
    player_name: string;
    world_view: WorldView | null;
    opening?: string;
}

export interface HistoryResponse {
    entries: DialogueLine[];
}

export interface ArchiveInfo {
    id: string;
    name: string;
    created_at: string;
    created_at_display: string;
}
