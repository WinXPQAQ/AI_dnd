import type { SoftSceneTag } from './softAdjudication';

export interface DndRollRecord {
  label?: string;
  formula: string;
  rolls: number[];
  kept: number[];
  modifier: number;
  total: number;
  mode?: 'normal' | 'advantage' | 'disadvantage' | string;
  target_dc?: number | null;
  target_ac?: number | null;
  cover_bonus?: number | null;
  reckless?: boolean;
  thrown?: boolean;
  danger_sense?: boolean;
  frenzy?: boolean;
  divine_smite?: boolean;
  sacred_weapon?: boolean;
  hunters_mark?: boolean;
  colossus_slayer?: boolean;
  eldritch_blast?: boolean;
  hex?: boolean;
  hellish_rebuke?: boolean;
  martial_arts?: boolean;
  flurry_of_blows?: boolean;
  open_hand?: boolean;
  deflect_attacks?: boolean;
  deflect_redirect?: boolean;
  innate_sorcery?: boolean;
  metamagic_quickened?: boolean;
  metamagic_heightened?: boolean;
  burning_hands?: boolean;
  cutting_words?: boolean;
  cutting_words_total?: number;
  vicious_mockery?: boolean;
  faerie_fire?: boolean;
  shatter?: boolean;
  jack_of_all_trades?: boolean;
  wild_shape?: boolean;
  lands_aid?: boolean;
  shillelagh?: boolean;
  starry_wisp?: boolean;
  ray_of_frost?: boolean;
  thunderwave?: boolean;
  moonbeam?: boolean;
  help?: boolean;
  stabilize?: boolean;
  pack_tactics?: boolean;
  bardic_inspiration?: boolean;
  bardic_inspiration_total?: number;
  concentration_save?: boolean;
  hold_person?: boolean;
  spiritual_weapon?: boolean;
  pact_blade?: boolean;
  brazier_ignite?: boolean;
  savage_attacker?: boolean;
  greater_healing?: boolean;
  cloak_of_protection?: boolean;
  stone_of_good_luck?: boolean;
  alert_feat?: boolean;
  fireball?: boolean;
  dispel_magic?: boolean;
  stunning_strike?: boolean;
  uncanny_dodge?: boolean;
  sear_undead?: boolean;
  magical_weapon?: boolean;
  counterspell?: boolean;
  spirit_guardians?: boolean;
  life_drain?: boolean;
  ghoul_paralysis?: boolean;
  hypnotic_pattern?: boolean;
  haste?: boolean;
  cunning_strike?: boolean;
  ring_of_protection?: boolean;
  lightning_bolt?: boolean;
  spike_growth?: boolean;
  wand_of_magic_missiles?: boolean;
  weapon_mastery?: 'sap' | 'vex' | 'slow' | 'topple' | 'graze' | 'cleave' | 'nick' | string;
  mastery_label?: string;
  cleave?: boolean;
  nick?: boolean;
  light_offhand?: boolean;
  damage_type?: string;
  resistance?: boolean;
  vulnerability?: boolean;
  immunity?: boolean;
  raw_total?: number;
  final_damage?: number;
  modifier_note?: string;
  outcome?: 'success' | 'failure' | 'crit' | 'fumble' | 'hit' | 'miss' | string;
}

export interface DndSpellSlotTier {
  current: number;
  max: number;
}

export interface DndActionEconomy {
  action: boolean;
  extra_action?: boolean;
  haste_action?: boolean;
  attack_action_remaining?: number;
  nick_attack?: boolean;
  light_offhand_attack?: boolean;
  bonus_action: boolean;
  reaction: boolean;
  movement_remaining_ft: number;
  movement_max_ft?: number;
  leveled_slot_used_this_turn?: boolean;
  quickened_used_this_turn?: boolean;
}

export interface DndConcentration {
  spell_id: string;
  spell_name: string;
  remaining_sec?: number | null;
}

export interface DndSummonBadge {
  id: string;
  kind?: 'mage_hand' | 'spiritual_weapon' | string;
  name: string;
  pos?: [number, number];
  zone_name?: string;
  distance_ft?: number | null;
  distance_band?: 'melee' | 'near' | 'far' | string;
  remaining_rounds?: number | null;
  holding?: string | null;
}

export interface DndInitiativeEntry {
  id: string;
  name: string;
  faction: 'party' | 'hostile' | 'neutral' | string;
  initiative: number;
  active: boolean;
  hp?: number;
  max_hp?: number;
  distance_ft?: number | null;
  distance_band?: 'melee' | 'near' | 'far' | string;
  conditions?: string[];
  concentration?: DndConcentration | null;
}

export interface DndPendingOption {
  option_id: string;
  label: string;
  command_kind: string;
  args?: Record<string, unknown>;
}

export interface DndPendingWindow {
  pending_id: string;
  kind: 'reaction' | 'decision' | string;
  responder_id: string;
  prompt: string;
  options: DndPendingOption[];
  frozen_rolls?: Record<string, unknown>;
}

export interface DndActorSheet {
  id: string;
  name: string;
  class_name?: string;
  level: number;
  hp: number;
  max_hp: number;
  normal_max_hp?: number;
  max_hp_reduction?: number;
  aid_bonus?: number;
  aid_remaining_sec?: number;
  temp_hp?: number;
  ac: number;
  spell_save_dc?: number | null;
  spell_attack_bonus?: number | null;
  proficiency_bonus?: number;
  abilities?: {
    str: number;
    dex: number;
    con: number;
    int: number;
    wis: number;
    cha: number;
  };
  cantrips?: string[];
  prepared?: string[];
  weapons?: {
    id: string;
    instance_id?: string;
    name: string;
    damage_dice?: string;
    damage_type?: string;
    magical?: boolean;
    quantity?: number;
    thrown_range_ft?: number | null;
    thrown_long_range_ft?: number | null;
    reach_ft?: number;
    light?: boolean;
    mastery?: string;
    mastery_name?: string;
    mastered?: boolean;
  }[];
}

export type DndEncounterStatus = 'active' | 'paused' | 'ended';

export interface DndObjective {
  id: string;
  kind?: string;
  label: string;
  status: 'active' | 'completed' | string;
  door_id?: string;
  sanctum_zone?: string;
  relic_id?: string;
}

export interface DndFeatureBadge {
  id: string;
  name: string;
  uses: number;
  max_uses: number;
}

export interface DndHitDice {
  current: number;
  max: number;
  die: number;
}

export interface DndReadyAction {
  trigger: string;
  label: string;
  weapon_id?: string;
  spell_id?: string;
}

export interface DndTacticalCell {
  pos: [number, number];
  visibility: 'visible' | 'seen' | string;
  difficult?: boolean;
  obscured?: boolean;
  reachable?: boolean;
  grease_ok?: boolean;
  spirit_move_ok?: boolean;
  web_ok?: boolean;
  web_ignitable?: boolean;
  cover_bonus?: number;
  hazard?: 'ember' | string;
  light?: 'bright' | 'dim' | 'dark' | string;
  terrain?: 'ice' | string;
  fog_cloud_ok?: boolean;
  entangle_ok?: boolean;
  faerie_fire_ok?: boolean;
  shatter_ok?: boolean;
  lands_aid_ok?: boolean;
  lands_aid_ally_ok?: boolean;
  moonbeam_ok?: boolean;
  moonbeam_move_ok?: boolean;
  fireball_ok?: boolean;
  hypnotic_pattern_ok?: boolean;
  tactical_shift_ok?: boolean;
  lightning_bolt_ok?: boolean;
  silence_ok?: boolean;
  spike_growth_ok?: boolean;
}

export interface DndTacticalBarrier {
  pos: [number, number];
  side: 'n' | 's' | 'e' | 'w' | string;
  kind: 'wall' | 'door' | 'grate' | string;
  state: 'solid' | 'open' | 'closed' | 'locked' | string;
  id?: string;
  name?: string;
}

export interface DndTacticalToken {
  id: string;
  pos: [number, number];
  kind: 'pc' | 'hostile' | 'ally' | 'object' | 'summon' | 'trap' | string;
  label: string;
  hp?: number;
  max_hp?: number;
  prone?: boolean;
  grappled?: boolean;
  restrained?: boolean;
  armed?: boolean;
  hand_liftable?: boolean;
  spirit_attack_ok?: boolean;
  trap_disarm_ok?: boolean;
  burning_hands_ok?: boolean;
  faerie_fire?: boolean;
  vicious_mockery_disadvantage?: boolean;
  vicious_mockery_ok?: boolean;
  starry_wisp_lit?: boolean;
  ray_of_frost_slowed?: boolean;
  thunderwave_ok?: boolean;
  can_help?: boolean;
  helped?: boolean;
  temp_hp?: number;
  ac?: number;
  stable?: boolean;
  dead?: boolean;
  unconscious?: boolean;
  death_save_tally?: { successes: number; failures: number } | null;
  can_stabilize?: boolean;
  healing_word_slots?: number[];
  cure_wounds_slots?: number[];
  shield_of_faith_slots?: number[];
  longstrider_slots?: number[];
  longstrider_both_slots?: number[];
  lesser_restoration_slots?: number[];
  restorable_conditions?: string[];
  lay_on_hands_max?: number;
  can_lay_on_hands_cure?: boolean;
  shield_of_faith?: boolean;
  longstrider?: boolean;
  object_kind?: 'brazier' | 'mechanism' | 'magic_item' | 'potion' | string;
  equipment_id?: string;
  requires_attunement?: boolean;
  lit?: boolean;
  light_ok?: boolean;
  extinguish_ok?: boolean;
  fire_bolt_light_ok?: boolean;
  concentration?: DndConcentration | null;
  can_grant_bardic_inspiration?: boolean;
  bardic_inspiration?: { die: number; remaining_sec: number } | null;
  dispel_ok?: boolean;
  hypnotized?: boolean;
  can_shake_awake?: boolean;
  can_haste?: boolean;
  can_revivify?: boolean;
  silenced?: boolean;
  aid_bonus?: number;
  sapped?: boolean;
  vexed?: boolean;
  weapon_slowed?: boolean;
}

export type DndCompanionStance = 'balanced' | 'guard' | 'aggressive';

export interface DndCompanionView {
  id: string;
  companion_id: 'fighter' | 'cleric' | 'rogue' | 'bard' | string;
  name: string;
  class_id: string;
  class_name: string;
  level?: number;
  role_label?: string;
  visible: boolean;
  dead?: boolean;
  stance?: DndCompanionStance | string;
  can_change_stance?: boolean;
  bardic_inspiration?: { die: number; remaining_sec: number } | null;
  can_grant_bardic_inspiration?: boolean;
  zone_name?: string;
  hp?: number;
  max_hp?: number;
  normal_max_hp?: number;
  max_hp_reduction?: number;
  aid_bonus?: number;
  aid_remaining_sec?: number;
  temp_hp?: number;
  ac?: number;
  speed_ft?: number;
  conditions?: string[];
  stable?: boolean;
  death_save_tally?: { successes: number; failures: number } | null;
  spell_slots?: Record<string, DndSpellSlotTier>;
  features?: DndFeatureBadge[];
  hasted?: boolean;
  haste_lethargy?: boolean;
  charmed_hypnotic?: boolean;
  can_revivify?: boolean;
  can_shake_awake?: boolean;
  silenced?: boolean;
}

export interface DndTacticalArea {
  kind:
    | 'grease'
    | 'oil'
    | 'burning_oil'
    | 'web'
    | 'burning_web'
    | 'fog_cloud'
    | 'entangle'
    | 'moonbeam'
    | 'spirit_guardians'
    | 'silence'
    | 'spike_growth'
    | string;
  cells: [number, number][];
  remaining_sec?: number;
  effect_id?: string;
  dispel_ok?: boolean;
}

export interface DndTacticalMap {
  cell_ft: number;
  cells: DndTacticalCell[];
  barriers: DndTacticalBarrier[];
  tokens: DndTacticalToken[];
  areas: DndTacticalArea[];
}

export interface DndLevelUpFeatOption {
  id: string;
  name: string;
  summary: string;
}

export interface DndLevelUpInfo {
  target_level: number;
  primary_ability?: string;
  primary_ability_label?: string;
  hp_preview_base: number;
  feat_options?: DndLevelUpFeatOption[];
  summary?: string;
}

export interface DndFeatEntry {
  id: string;
  name: string;
  summary?: string;
}

export interface DndAttunedItemSummary {
  id: string;
  equipment_id: string;
  name: string;
  worn?: boolean;
  active: boolean;
  summary: string;
}

export interface DndAttunementView {
  used: number;
  max: number;
  items: DndAttunedItemSummary[];
}

export interface DndMagicItemView {
  id: string;
  equipment_id: string;
  name: string;
  requires_attunement: boolean;
  attuned: boolean;
  worn?: boolean;
  active: boolean;
  can_attune: boolean;
  can_unattune: boolean;
  can_drink?: boolean;
  can_feed_ally?: boolean;
  shield?: boolean;
  can_equip?: boolean;
  can_unequip?: boolean;
  weapon_id?: string;
  weapon_instance_id?: string;
  wand?: boolean;
  charges?: number;
  max_charges?: number;
  can_use_wand?: boolean;
  summary: string;
}

export interface DndProgressionInfo {
  class_level: number;
  cantrip_cap?: number;
  prepared_cap?: number;
  notes?: string[];
}

export interface Dnd5eView {
  ruleset_id: string;
  variant_id?: string;
  clock_sec: number;
  mode: 'exploration' | 'turn_based' | string;
  round?: number | null;
  encounter_id?: string | null;
  encounter_status?: DndEncounterStatus | string | null;
  encounter_label?: string | null;
  encounter_outcome?: 'cleared' | 'retreated' | 'defeat' | null;
  completed_encounters_count?: number;
  objective?: DndObjective | null;
  features?: DndFeatureBadge[];
  tactical_map?: DndTacticalMap | null;
  can_hide?: boolean;
  can_enter_turn_based?: boolean;
  can_steady_aim?: boolean;
  can_short_rest?: boolean;
  can_escape_web?: boolean;
  can_ready?: boolean;
  ready_action?: DndReadyAction | null;
  raging?: boolean;
  rage_maintained?: boolean;
  can_rage?: boolean;
  can_extend_rage?: boolean;
  can_end_rage?: boolean;
  reckless_active?: boolean;
  can_reckless?: boolean;
  frenzy_available?: boolean;
  rage_uses?: { current: number; max: number } | null;
  lay_on_hands_pool?: { current: number; max: number } | null;
  free_smite_uses?: { current: number; max: number } | null;
  sacred_weapon_active?: {
    weapon_id: string;
    weapon_name?: string;
    attack_bonus?: number;
    remaining_sec?: number;
  } | null;
  shield_of_faith?: boolean;
  can_lay_on_hands_heal?: boolean;
  can_lay_on_hands_cure?: boolean;
  can_sacred_weapon?: boolean;
  can_end_sacred_weapon?: boolean;
  can_lesser_restoration?: boolean;
  favored_enemy_uses?: { current: number; max: number } | null;
  hunters_mark_target?: { id: string; name: string } | null;
  can_move_hunters_mark?: boolean;
  longstrider?: { speed_bonus_ft: number; remaining_sec: number } | null;
  can_escape_entangle?: boolean;
  pact_magic?: { slot_level: number; current: number; max: number } | null;
  hex_target?: { id: string; name: string; ability: string } | null;
  can_move_hex?: boolean;
  stable?: boolean;
  can_recover_stable?: boolean;
  can_roll_death_save?: boolean;
  death_save_tally?: { successes: number; failures: number } | null;
  focus_points?: { current: number; max: number } | null;
  martial_arts_die?: number | null;
  monk_focus_dc?: number | null;
  can_martial_arts_bonus?: boolean;
  can_flurry_of_blows?: boolean;
  can_patient_defense?: boolean;
  can_patient_defense_focus?: boolean;
  can_step_of_the_wind?: boolean;
  can_step_of_the_wind_focus?: boolean;
  innate_sorcery?: {
    current: number;
    max: number;
    active: boolean;
    remaining_sec: number;
  } | null;
  sorcery_points?: { current: number; max: number } | null;
  created_spell_slots?: Record<string, number>;
  spell_attack_advantage?: boolean;
  can_innate_sorcery?: boolean;
  can_create_spell_slot_levels?: number[];
  can_convert_spell_slot_levels?: number[];
  can_quicken_spell?: boolean;
  can_heighten_spell?: boolean;
  bardic_inspiration?: { current: number; max: number; die: number } | null;
  jack_of_all_trades?: boolean;
  faerie_fire_targets?: string[];
  wild_shape_uses?: { current: number; max: number } | null;
  wild_shape_form?: {
    form_id: string;
    name: string;
    ac: number;
    speed_ft: number;
    remaining_sec: number;
    blindsight_ft?: number;
  } | null;
  can_wild_shape?: boolean;
  can_end_wild_shape?: boolean;
  can_lands_aid?: boolean;
  shillelagh?: { weapon_id: string; weapon_name?: string; remaining_sec: number } | null;
  can_shillelagh?: boolean;
  moonbeam?: { pos: [number, number]; remaining_sec: number; can_move: boolean } | null;
  spirit_guardians?: {
    remaining_sec: number;
    damage_type?: 'radiant' | 'necrotic' | string;
    dice?: string;
    excluded_names?: string[];
  } | null;
  can_spirit_guardians?: boolean;
  hasted?: { remaining_sec: number; target_name?: string } | null;
  haste_lethargy?: boolean;
  can_haste?: boolean;
  can_hypnotic_pattern?: boolean;
  can_revivify_ally?: boolean;
  can_tactical_shift?: boolean;
  silenced?: boolean;
  aid?: { bonus: number; remaining_sec: number } | null;
  can_lightning_bolt?: boolean;
  can_silence?: boolean;
  can_spike_growth?: boolean;
  can_aid?: boolean;
  can_aid_ally?: boolean;
  weapon_masteries?: {
    weapon_id: string;
    weapon_name: string;
    mastery: string;
    mastery_name: string;
  }[];
  weapon_mastery_cap?: number;
  can_nick?: boolean;
  can_light_offhand?: boolean;
  sapped?: boolean;
  weapon_slowed?: boolean;
  vex_target?: { id: string; name: string } | null;
  companion?: DndCompanionView | null;
  companion_stance?: DndCompanionStance | string;
  can_change_companion_stance?: boolean;
  can_grant_bardic_inspiration?: boolean;
  can_font_of_inspiration_slots?: number[];
  can_wild_resurgence_shape_slots?: number[];
  can_wild_resurgence_slot?: boolean;
  lighting_enabled?: boolean;
  can_advance_rescue?: boolean;
  can_level_up?: boolean;
  level_up_info?: DndLevelUpInfo | null;
  feats?: DndFeatEntry[];
  attunement?: DndAttunementView | null;
  magic_items?: DndMagicItemView[];
  progression?: DndProgressionInfo | null;
  hit_dice?: DndHitDice | null;
  grappling_target_id?: string | null;
  actor: DndActorSheet;
  economy: DndActionEconomy;
  spell_slots: Record<string, DndSpellSlotTier>;
  concentration?: DndConcentration | null;
  conditions: { id: string; name: string }[];
  summons: DndSummonBadge[];
  initiative_order: DndInitiativeEntry[];
  scene_tags?: SoftSceneTag[];
  pending?: DndPendingWindow | null;
}
