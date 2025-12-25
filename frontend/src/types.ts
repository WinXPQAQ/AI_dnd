export interface DialogueLine {
    kind: 'dm' | 'player' | 'npc' | 'system' | 'note';
    text: string;
    speaker?: string;
    timestamp?: number;
    // 流式输出状态
    _streaming?: boolean;
    _npcId?: string;
}

export interface LocationProfile {
    name: string;
    description: string;
    connections: string[];
    npcs?: string[];
}

export interface NPCProfileView {
    npc_id: string;
    name: string;
    first_impression?: string;
    roleplay_notes?: string;
    daily_routine?: string;
    dm_instruction?: string;
    source?: string;
}

export interface SceneLocation {
    id: string;
    name: string;
    description: string;
    connections: Array<{ id: string; name: string }>;
}

export interface SceneState {
    time: string;
    weather: string;
    location: SceneLocation;
    location_npcs: NPCProfileView[];
    active_npcs: string[];
    dialogue_log: DialogueLine[];
}

export interface WorldProfile {
    title: string;
    campaign_id: string;
    player_party_context: string;
    dm_background: string[];
    locations_profiles: Record<string, LocationProfile>;
    npc_profiles: Record<string, NPCProfileView>;
}

export interface WorldView {
    world_profile: WorldProfile;
    current_scene: SceneState;
    players: Array<{
        player_id: string;
        name: string;
        class?: string;
        alignment?: string;
        concept_summary?: string;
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
