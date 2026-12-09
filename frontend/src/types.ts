export interface DialogueLine {
  kind: 'dm' | 'player' | 'npc' | 'system' | 'note';
  text: string;
  speaker?: string;
  timestamp?: number;
  request_id?: string;
}

interface NamedThing {
  id: string;
  name: string;
}

export interface WorldView {
  title: string;
  phase: string;
  day: number;
  minute: number;
  time: string;
  weather: string;
  appointment?: { label: string; when: string; where: string; action: string } | null;
  location: NamedThing & { connections: NamedThing[] };
  npcs: NamedThing[];
  inventory: NamedThing[];
  witnesses?: { id: string; text: string }[];
  receipts?: { item: string; at: number; text: string }[];
  meetings?: { id: string; text: string; status: string }[];
  agreements?: { id: string; text: string; status: string; followup?: string }[];
  clues: { id: string; text: string }[];
  ending: { title: string; text: string; scene?: string; afterword?: { label: string; text: string } } | null;
  finished: boolean;
}

export interface SessionState {
  reader?: { title: string; place?: string; cover?: string; cover_title?: string; premise?: string; chapter?: string; finale?: string; restart?: string };
  initialized: boolean;
  session_id: string | null;
  turn_counter: number;
  player_name: string;
  world_view: WorldView | null;
  entries?: DialogueLine[];
  opening?: string;
}

export interface ArchiveInfo {
  id: string;
  name: string;
  created_at: string;
  created_at_display: string;
}
