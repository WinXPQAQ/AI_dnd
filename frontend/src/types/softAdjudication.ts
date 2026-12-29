export type SceneTagKind = 'illusion_stimulus' | 'social_stance' | 'disguise' | 'clue';

export interface SoftSceneTag {
  id: string;
  effect_id: string;
  kind: SceneTagKind;
  label: string;
  spell_name: string;
  concentration?: boolean;
  remaining_label?: string;
  source_note?: string;
  exiting?: boolean;
}

export type SoftRulingOutcome =
  | 'accept'
  | 'partial'
  | 'bounded_refusal'
  | 'resisted'
  | 'concentration_broken';

export interface SoftFollowUpHint {
  label: string;
  command: string;
}

export type SoftActionKind = 'spell' | 'social';

export interface SoftAdjudicationFeedback {
  id?: string;
  action_kind?: SoftActionKind;
  spell_name: string;
  spell_level?: number | null;
  ruling: SoftRulingOutcome;
  player_intent: string;
  narrative_result: string;
  cost_summary: string;
  save_summary?: string;
  state_cleanup_note?: string;
  bound_tag?: SoftSceneTag | null;
  follow_up_hint?: SoftFollowUpHint | null;
}
