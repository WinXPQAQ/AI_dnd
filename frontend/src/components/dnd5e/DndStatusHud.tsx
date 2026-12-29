import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  Flame,
  Footprints,
  Hand,
  Heart,
  Info,
  Map as MapIcon,
  Moon,
  Music,
  PawPrint,
  PauseCircle,
  Shield,
  SkipForward,
  Sparkles,
  Swords,
  Users,
  Wand2,
  X,
} from 'lucide-react';
import type { Dnd5eView } from '../../types/dnd5e';
import { lookupSpellMeta, spellCostLabel } from '../../utils/spellCatalog';
import { resolveWeaponMasteryMeta } from '../../utils/weaponMastery';
import { SceneTagsBar } from './SceneTagsBar';
import { TacticalMiniMap } from './TacticalMiniMap';
import styles from './DndStatusHud.module.css';

interface DndStatusHudProps {
  dnd: Dnd5eView;
  locationName?: string;
  busy?: boolean;
  oilName?: string;
  hasThievesTools?: boolean;
  hasHealingPotion?: boolean;
  hasGreaterHealingPotion?: boolean;
  onEndTurn?: () => void;
  onPrefillCommand?: (text: string) => void;
}

const ABILITY_ZH: Record<string, string> = {
  str: '力量',
  dex: '敏捷',
  con: '体质',
  int: '智力',
  wis: '感知',
  cha: '魅力',
};

const DAMAGE_TYPE_ZH: Record<string, string> = {
  bludgeoning: '钝击',
  slashing: '挥砍',
  piercing: '穿刺',
  fire: '火焰',
  cold: '寒冷',
  lightning: '闪电',
  thunder: '雷鸣',
  acid: '强酸',
  poison: '毒素',
  necrotic: '黯蚀',
  radiant: '光耀',
  psychic: '心灵',
  force: '力场',
};

const WEAPON_NAME_ZH: Record<string, string> = {
  quarterstaff: '橡木长棍',
  longsword: '长剑',
  shortsword: '短剑',
  greataxe: '巨斧',
  handaxe: '手斧',
  dagger: '匕首',
  mace: '钉头锤',
  javelin: '标枪',
  longbow: '长弓',
  shortbow: '短弓',
  glaive: '长柄刀',
};

function formatWeaponName(w: { id: string; name: string }): string {
  if (/^[a-z0-9_ -]+$/i.test(w.name.trim())) {
    return WEAPON_NAME_ZH[w.id.toLowerCase()] ?? WEAPON_NAME_ZH[w.name.trim().toLowerCase()] ?? w.name;
  }
  return w.name;
}

function formatDamageType(dtype?: string): string {
  if (!dtype) return '';
  return DAMAGE_TYPE_ZH[dtype.toLowerCase()] ?? dtype;
}

function abilityMod(score: number): string {
  const m = Math.floor((score - 10) / 2);
  return m >= 0 ? `+${m}` : `${m}`;
}

function bandLabel(band?: string, ft?: number | null): string {
  const map: Record<string, string> = {
    melee: '近战',
    near: '近距',
    far: '远距',
  };
  const base = band ? map[band] || band : '';
  if (typeof ft === 'number') {
    return base ? `${base} ${ft}ft` : `${ft}ft`;
  }
  return base;
}

const STANCE_OPTIONS = [
  { id: 'balanced', label: '均衡', command: '战友切换均衡姿态', title: '均衡协同：优先救援，兼顾协助、援护与输出' },
  { id: 'guard', label: '护卫', command: '战友切换护卫姿态', title: '贴身护卫：优先救援，随后靠拢主角并协助干扰' },
  { id: 'aggressive', label: '进攻', command: '战友切换进攻姿态', title: '主动进攻：优先救援，随后集火合法可见敌方' },
] as const;

export function DndStatusHud({
  dnd,
  locationName,
  busy = false,
  oilName,
  hasThievesTools = false,
  hasHealingPotion = false,
  hasGreaterHealingPotion = false,
  onEndTurn,
  onPrefillCommand,
}: DndStatusHudProps) {
  const [sheetOpen, setSheetOpen] = useState(false);
  const [sheetTab, setSheetTab] = useState<'combat' | 'spells' | 'build'>('combat');
  const [mapOpen, setMapOpen] = useState(false);
  const [drawerDetailsExpanded, setDrawerDetailsExpanded] = useState(false);
  const [mobileDetailsOpen, setMobileDetailsOpen] = useState(false);

  useEffect(() => {
    if (!mapOpen && !sheetOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMapOpen(false);
        setSheetOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mapOpen, sheetOpen]);

  const {
    actor,
    economy,
    spell_slots,
    concentration,
    conditions,
    summons,
    initiative_order,
    encounter_status,
    encounter_label,
    objective,
    features,
    tactical_map,
    hit_dice,
    ready_action,
  } = dnd;
  const hpPct = actor.max_hp > 0 ? Math.max(0, Math.min(100, (actor.hp / actor.max_hp) * 100)) : 0;
  // The HUD sees the reduced cap, not the source of a hidden attack.
  const reduction = actor.max_hp_reduction ?? 0;
  const aidBonus = actor.aid_bonus ?? 0;
  const originalMaxHp = actor.normal_max_hp ?? actor.max_hp + reduction - aidBonus;
  const dead = actor.max_hp === 0 || conditions.some((condition) => condition.id === 'dead');
  const lossLabel = actor.max_hp === 0 ? '上限归零' : `上限-${reduction}`;
  const lossTitle = `生命${lossLabel}（原上限 ${originalMaxHp}，${dead ? '已死亡' : '完成长休后恢复'}）`;
  const staffDie = actor.weapons?.find((w) => w.id === dnd.shillelagh?.weapon_id)?.damage_dice;
  const staffDamage = `${staffDie ?? '1d8'}${actor.abilities ? abilityMod(actor.abilities.wis) : ''}`;
  const staffAttack = typeof actor.spell_attack_bonus === 'number'
    ? `（命中 ${actor.spell_attack_bonus >= 0 ? '+' : ''}${actor.spell_attack_bonus}）`
    : '';
  const isTurnBased = dnd.mode === 'turn_based';
  const slotLevels = Object.keys(spell_slots).sort((a, b) => Number(a) - Number(b));
  const defeated = objective?.kind === 'defeat' || dnd.encounter_outcome === 'defeat';
  const withdrew = dnd.encounter_outcome === 'retreated';
  const hasSheetDetails = Boolean(
    actor.abilities ||
      actor.cantrips?.length ||
      actor.prepared?.length ||
      actor.weapons?.length ||
      dnd.feats?.length ||
      dnd.attunement?.items?.length ||
      dnd.magic_items?.length ||
      dnd.progression?.notes?.length,
  );
  const hasTacticalMap = Boolean(tactical_map && tactical_map.cells && tactical_map.cells.length > 0);
  const visibleFeatures = Array.isArray(features)
    ? features.filter(
        (feat) =>
          !(dnd.focus_points && feat.id === 'monks_focus') &&
          !(dnd.sorcery_points && feat.id === 'sorcery_points') &&
          !(dnd.innate_sorcery && feat.id === 'innate_sorcery') &&
          !(dnd.bardic_inspiration && feat.id === 'bardic_inspiration') &&
          !(dnd.wild_shape_uses && feat.id === 'wild_shape'),
      )
    : [];

  const hasEffectsContent = Boolean(
    concentration ||
      summons.length > 0 ||
      conditions.length > 0 ||
      visibleFeatures.length > 0 ||
      hit_dice ||
      ready_action ||
      dnd.raging ||
      dnd.reckless_active ||
      dnd.frenzy_available ||
      dnd.sacred_weapon_active ||
      dnd.shield_of_faith ||
      dnd.hunters_mark_target ||
      dnd.can_move_hunters_mark ||
      dnd.longstrider ||
      dnd.pact_magic ||
      dnd.hex_target ||
      dnd.can_move_hex ||
      dnd.focus_points ||
      dnd.innate_sorcery ||
      dnd.sorcery_points ||
      dnd.bardic_inspiration ||
      (dnd.faerie_fire_targets && dnd.faerie_fire_targets.length > 0) ||
      dnd.wild_shape_uses ||
      dnd.wild_shape_form ||
      dnd.shillelagh ||
      dnd.moonbeam ||
      dnd.spirit_guardians ||
      dnd.hasted ||
      dnd.haste_lethargy ||
      dnd.silenced ||
      dnd.aid ||
      dnd.sapped ||
      dnd.weapon_slowed ||
      dnd.vex_target ||
      dnd.death_save_tally ||
      dnd.stable ||
      dnd.attunement ||
      (dnd.feats && dnd.feats.length > 0),
  );

  const isMapVisible = mapOpen && hasTacticalMap && Boolean(tactical_map);
  const isSheetVisible = sheetOpen && hasSheetDetails;
  const drawerOpen = isMapVisible || isSheetVisible;
  const hasSecondaryDetails = Boolean(objective || dnd.companion || hasEffectsContent);
  const showSecondaryDetails = !drawerOpen || drawerDetailsExpanded;

  const toggleMap = () => {
    setMapOpen((open) => {
      const next = !open;
      if (next) {
        setSheetOpen(false);
        setDrawerDetailsExpanded(false);
      }
      return next;
    });
  };

  const toggleSheet = () => {
    setSheetOpen((open) => {
      const next = !open;
      if (next) {
        setMapOpen(false);
        setDrawerDetailsExpanded(false);
      }
      return next;
    });
  };

  const companionHpPct =
    dnd.companion &&
    typeof dnd.companion.hp === 'number' &&
    typeof dnd.companion.max_hp === 'number' &&
    dnd.companion.max_hp > 0
      ? Math.max(0, Math.min(100, (dnd.companion.hp / dnd.companion.max_hp) * 100))
      : 0;
  const companionLowHp =
    dnd.companion &&
    typeof dnd.companion.hp === 'number' &&
    typeof dnd.companion.max_hp === 'number' &&
    dnd.companion.hp > 0 &&
    dnd.companion.hp / Math.max(1, dnd.companion.max_hp) <= 0.4;
  const companionDown = Boolean(
    dnd.companion && typeof dnd.companion.hp === 'number' && dnd.companion.hp <= 0 && !dnd.companion.dead,
  );

  return (
    <section
      className={styles.hud}
      aria-label="D&D 5e 角色与战术状态"
      data-testid="dnd-status-hud"
      data-drawer-open={drawerOpen ? 'true' : undefined}
    >
      <div className={styles.stickyHeader} data-testid="dnd-hud-sticky-header">
        <div className={styles.topRow}>
          <div className={styles.identity}>
            <strong className={styles.name}>{actor.name}</strong>
            <span className={styles.classMeta}>
              {actor.class_name ? `${actor.class_name} Lv.${actor.level}` : `Lv.${actor.level}`}
            </span>
            <span className={styles.modeTag} data-mode={dnd.mode}>
              {isTurnBased ? (
                <>
                  <Swords size={11} aria-hidden="true" className={styles.modeTagIcon} />
                  <span className={styles.modeTagText}>
                    {encounter_label ? `${encounter_label}` : '回合制'}
                    {dnd.round ? ` · R${dnd.round}` : ''}
                  </span>
                </>
              ) : (
                <span className={styles.modeTagText}>探索模式</span>
              )}
            </span>
            {!isTurnBased && encounter_status === 'paused' && (
              <span
                className={styles.encounterBadge}
                data-status="paused"
                data-testid="dnd-encounter-badge"
                title="当前遇敌已暂停，先攻与位次保留"
              >
                <PauseCircle size={11} aria-hidden="true" />
                {encounter_label ? `${encounter_label} · 暂停` : '遇敌暂停'}
              </span>
            )}
            {!isTurnBased && encounter_status === 'ended' && !defeated && (
              <span
                className={styles.encounterBadge}
                data-status={withdrew ? 'retreated' : 'ended'}
                data-testid="dnd-encounter-badge"
                title={withdrew ? '已脱离上一场遭遇' : '上一场遇敌已清场结束'}
              >
                {!withdrew && <CheckCircle2 size={11} aria-hidden="true" />}
                {encounter_label ? `${encounter_label} · ` : '本场'}
                {withdrew ? '已脱战' : '已清场'}
              </span>
            )}
          </div>

          <div className={styles.vitals}>
            <div
              className={styles.hpWrap}
              title={
                reduction > 0
                  ? `生命值 ${actor.hp}/${actor.max_hp} · ${lossTitle}`
                  : `生命值 ${actor.hp}/${actor.max_hp}`
              }
            >
              <Heart size={12} className={styles.hpIcon} aria-hidden="true" />
              <div className={styles.hpTrack}>
                <div
                  className={`${styles.hpFill} ${hpPct <= 30 ? styles.hpFillLow : ''}`}
                  style={{ width: `${hpPct}%` }}
                />
              </div>
              <span className={styles.hpText}>
                {actor.hp}/{actor.max_hp}
                {actor.temp_hp ? ` (+${actor.temp_hp})` : ''}
              </span>
            </div>
            {reduction > 0 && (
              <span
                className={styles.rageBadge}
                data-testid="dnd-hp-reduction"
                title={lossTitle}
              >
                {lossLabel}（{dead ? '已死亡' : '长休复原'}）
              </span>
            )}
            {aidBonus > 0 && (
              <span
                className={styles.rangerBadge}
                data-testid="dnd-hp-aid-bonus"
                title={`援助术：生命上限与当前生命 +${aidBonus}${typeof actor.aid_remaining_sec === 'number' ? `（剩余 ${Math.ceil(actor.aid_remaining_sec / 60)} 分钟）` : ''}`}
              >
                援助 +{aidBonus}
              </span>
            )}

            <span className={styles.statBadge} title="护甲等级 AC">
              <Shield size={12} aria-hidden="true" />
              AC {actor.ac}
            </span>

            {typeof actor.spell_save_dc === 'number' && (
              <span className={styles.statBadge} title="法术豁免难度 DC">
                <Sparkles size={12} aria-hidden="true" />
                DC {actor.spell_save_dc}
              </span>
            )}

            {hasTacticalMap && (
              <button
                type="button"
                className={`${styles.sheetToggle} ${isMapVisible ? styles.toggleActive : ''}`}
                onClick={toggleMap}
                aria-expanded={isMapVisible}
                data-testid="dnd-map-toggle"
              >
                <MapIcon size={13} aria-hidden="true" />
                <span>战术图</span>
                {isMapVisible ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
              </button>
            )}

            {hasSheetDetails && (
              <button
                type="button"
                className={`${styles.sheetToggle} ${isSheetVisible ? styles.toggleActive : ''}`}
                onClick={toggleSheet}
                aria-expanded={isSheetVisible}
                data-testid="dnd-sheet-toggle"
              >
                <BookOpen size={13} aria-hidden="true" />
                <span>角色卡</span>
                {isSheetVisible ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
              </button>
            )}
          </div>

          {((isTurnBased || dnd.can_roll_death_save) && !dnd.pending && onEndTurn) ||
          hasSecondaryDetails ? (
            <div className={styles.topEndActions}>
              {(isTurnBased || dnd.can_roll_death_save) && !dnd.pending && onEndTurn && (
                <button
                  type="button"
                  className={styles.endTurnBtn}
                  disabled={busy}
                  onClick={onEndTurn}
                  data-testid="dnd-end-turn-btn"
                >
                  <SkipForward size={13} aria-hidden="true" />
                  {dnd.can_roll_death_save ? '死亡豁免' : '结束回合'}
                </button>
              )}
              {hasSecondaryDetails && (
                <button
                  type="button"
                  className={`${styles.detailsToggleBtn} ${styles.detailsToggleMobile} ${
                    mobileDetailsOpen ? styles.toggleActive : ''
                  }`}
                  onClick={() => setMobileDetailsOpen((v) => !v)}
                  aria-expanded={mobileDetailsOpen}
                  data-testid="dnd-hud-details-toggle-mobile"
                  title="展开或收起当前目标、战友与状态明细"
                >
                  {companionDown && !mobileDetailsOpen && (
                    <span className={styles.mobileAlertDot} aria-hidden="true" />
                  )}
                  <span>{mobileDetailsOpen ? '收起' : '状态'}</span>
                  {mobileDetailsOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                </button>
              )}
            </div>
          ) : null}
        </div>

        <div className={styles.resourceRow}>
          <div className={styles.economyGroup} aria-label="行动经济">
            <span
              className={`${styles.pip} ${economy.action ? styles.pipAction : styles.pipSpent}`}
              title={economy.action ? '动作可用' : '动作已消耗'}
            >
              动作
            </span>
            {economy.extra_action && (
              <span
                className={`${styles.pip} ${styles.pipExtra}`}
                title="动作如潮额外动作（不可用于施法动作）"
                data-testid="dnd-extra-action-pip"
              >
                额外动作
              </span>
            )}
            {economy.haste_action && (
              <span
                className={`${styles.pip} ${styles.pipExtra}`}
                title="加速术受限动作（仅限单次武器/徒手攻击、疾走、撤离、躲藏或使用物品，不可施法）"
                data-testid="dnd-haste-action-pip"
              >
                加速动作
              </span>
            )}
            {typeof economy.attack_action_remaining === 'number' && economy.attack_action_remaining > 0 && (
              <span
                className={`${styles.pip} ${styles.pipExtra}`}
                title={`额外攻击：本 Attack 动作还剩 ${economy.attack_action_remaining} 次武器/徒手攻击（中间可移动或切换目标）`}
                data-testid="dnd-extra-attack-pip"
              >
                余 {economy.attack_action_remaining} 击
              </span>
            )}
            {economy.nick_attack && (
              <span
                className={`${styles.pip} ${styles.pipExtra}`}
                title="武器精通·迅击：本回合可用另一把匕首追加 1 次攻击（不消耗附赠动作，与轻型副手共享每回合一次）"
                data-testid="dnd-nick-attack-pip"
              >
                迅击可用
              </span>
            )}
            {economy.light_offhand_attack && !economy.nick_attack && (
              <span
                className={`${styles.pip} ${styles.pipBonus}`}
                title="轻型副手攻击：本回合可消耗附赠动作以另一件轻型武器追加 1 次攻击"
                data-testid="dnd-light-offhand-pip"
              >
                副手可用
              </span>
            )}
            <span
              className={`${styles.pip} ${economy.bonus_action ? styles.pipBonus : styles.pipSpent}`}
              title={economy.bonus_action ? '附赠动作可用' : '附赠动作已消耗'}
            >
              附赠
            </span>
            <span
              className={`${styles.pip} ${economy.reaction ? styles.pipReaction : styles.pipSpent}`}
              title={economy.reaction ? '反应可用' : '反应已消耗'}
            >
              反应
            </span>
            <span className={styles.moveBadge} title="剩余移动力">
              <Footprints size={12} aria-hidden="true" />
              {economy.movement_remaining_ft}ft
            </span>
            {economy.leveled_slot_used_this_turn && (
              <span className={styles.slotLockTag} title="本回合已消耗法术位施法">
                本回已耗环位
              </span>
            )}
            {economy.quickened_used_this_turn && !economy.leveled_slot_used_this_turn && (
              <span className={styles.slotLockTag} title="本回合已用瞬发超魔，不可再施放 1 环及以上法术">
                本回已瞬发
              </span>
            )}
          </div>

          <div className={styles.resourceRight}>
            {slotLevels.length > 0 && (
              <div className={styles.slotsGroup} aria-label="法术位">
                {slotLevels.map((lvl) => {
                  const tier = spell_slots[lvl];
                  const created = dnd.created_spell_slots?.[lvl] ?? 0;
                  const dotCount = Math.max(tier.max, tier.current);
                  return (
                    <span
                      key={lvl}
                      className={styles.slotTier}
                      title={`${lvl} 环法术位：${tier.current}/${tier.max}${created > 0 ? `（含 ${created} 个魔力之源临时位）` : ''}`}
                    >
                      <span className={styles.slotLvl}>
                        {lvl}环{created > 0 ? `+${created}` : ''}
                      </span>
                      <span className={styles.slotDots} aria-hidden="true">
                        {Array.from({ length: dotCount }).map((_, i) => (
                          <i
                            key={i}
                            className={i < tier.current ? styles.dotFull : styles.dotEmpty}
                          />
                        ))}
                      </span>
                    </span>
                  );
                })}
              </div>
            )}

            {drawerOpen && hasSecondaryDetails && (
              <button
                type="button"
                className={`${styles.detailsToggleBtn} ${styles.detailsToggleDesktop} ${
                  drawerDetailsExpanded ? styles.toggleActive : ''
                }`}
                onClick={() => setDrawerDetailsExpanded((v) => !v)}
                aria-expanded={drawerDetailsExpanded}
                data-testid="dnd-hud-details-toggle"
                title="展开或收起当前目标、战友与状态明细"
              >
                <span>{drawerDetailsExpanded ? '收起状态' : '战友 · 状态'}</span>
                {drawerDetailsExpanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
              </button>
            )}
          </div>
        </div>
      </div>

      {Array.isArray(dnd.scene_tags) && dnd.scene_tags.length > 0 && (
        <SceneTagsBar tags={dnd.scene_tags} />
      )}

      {showSecondaryDetails && objective && (
        <div
          className={`${styles.objectiveRow} ${!mobileDetailsOpen ? styles.mobileSecondaryCollapsed : ''}`}
          data-status={objective.kind === 'defeat' ? 'failed' : objective.status}
          data-testid="dnd-objective-bar"
          aria-label="当前冒险目标"
          title={objective.label}
        >
          {objective.status === 'completed' ? (
            <CheckCircle2 size={12} className={styles.objectiveIconDone} aria-hidden="true" />
          ) : (
            <Compass size={12} className={styles.objectiveIcon} aria-hidden="true" />
          )}
          <span className={styles.objectivePrefix}>
            {objective.status === 'completed'
              ? '通关达成'
              : objective.status === 'failed' || objective.kind === 'defeat'
                ? '冒险战败'
                : '当前目标'}
          </span>
          {!(defeated && objective.label === '冒险战败') && (
            <span className={styles.objectiveLabel}>{objective.label}</span>
          )}
        </div>
      )}

      {dnd.can_level_up && !dnd.pending && !defeated && (() => {
        const targetLvl = dnd.level_up_info?.target_level ?? actor.level + 1;
        const isLv5 = targetLvl >= 5;
        return (
          <div
            className={styles.levelUpRow}
            data-testid="dnd-level-up-banner"
            aria-label="里程碑升级可用"
          >
            <span className={styles.levelUpLabel}>
              <Sparkles size={12} aria-hidden="true" />
              <strong>里程碑达成 · 可升至 {targetLvl} 级</strong>
              {isLv5 ? (
                <span className={styles.levelUpHint}>
                  {dnd.level_up_info?.summary || '熟练加值 +3 · 高阶职业特性与戏法/环位跃升'}
                </span>
              ) : (
                dnd.level_up_info?.primary_ability_label && (
                  <span className={styles.levelUpHint}>
                    {onPrefillCommand && actor.abilities && Object.values(actor.abilities).every(n => n % 2 === 0)
                      ? '两项各 +1，调整值不变'
                      : `主属性：${dnd.level_up_info.primary_ability_label}+2`}
                  </span>
                )
              )}
            </span>
            {onPrefillCommand && (
              <span className={styles.levelUpActions}>
                {isLv5 ? (
                  <button
                    type="button"
                    className={styles.levelUpBtn}
                    disabled={busy}
                    data-testid="dnd-level-up-lv5-btn"
                    onClick={() => onPrefillCommand('升至5级')}
                  >
                    升至 5 级
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      className={styles.levelUpBtn}
                      disabled={busy}
                      data-testid="dnd-level-up-asi-btn"
                      onClick={() => onPrefillCommand('升至4级并选择属性提升')}
                    >
                      属性提升 ({dnd.level_up_info?.primary_ability_label ?? '主属性'}+2)
                    </button>
                    <button
                      type="button"
                      className={styles.levelUpBtn}
                      disabled={busy}
                      data-testid="dnd-level-up-alert-btn"
                      onClick={() => onPrefillCommand('升至4级并选择警觉专长')}
                    >
                      警觉
                    </button>
                    <button
                      type="button"
                      className={styles.levelUpBtn}
                      disabled={busy}
                      data-testid="dnd-level-up-savage-btn"
                      onClick={() => onPrefillCommand('升至4级并选择凶猛攻击者专长')}
                    >
                      凶猛攻击者
                    </button>
                  </>
                )}
              </span>
            )}
          </div>
        );
      })()}

      {showSecondaryDetails && dnd.companion && (() => {
        const comp = dnd.companion;
        const compSpellSlots = comp.spell_slots
          ? Object.entries(comp.spell_slots).filter(([, tier]) => tier.max > 0)
          : [];
        const hasCompanionExtras = Boolean(
          comp.dead ||
            !comp.visible ||
            companionDown ||
            (comp.max_hp_reduction ?? 0) > 0 ||
            (comp.aid_bonus ?? 0) > 0 ||
            comp.silenced ||
            (comp.conditions && comp.conditions.length > 0) ||
            comp.hasted ||
            comp.haste_lethargy ||
            comp.charmed_hypnotic ||
            comp.can_shake_awake ||
            comp.bardic_inspiration ||
            compSpellSlots.length > 0 ||
            dnd.can_advance_rescue,
        );
        return (
          <div
            className={`${styles.companionRow} ${companionDown ? styles.companionRowDanger : ''} ${
              !mobileDetailsOpen ? styles.mobileSecondaryCollapsed : ''
            }`}
            data-testid="dnd-companion-bar"
            aria-label="同行战友状态"
          >
            <div className={styles.companionPrimary}>
              <div className={styles.companionLead}>
                <span className={styles.companionWho}>
                  <Users size={12} aria-hidden="true" />
                  <strong>{comp.name}</strong>
                  <span className={styles.companionRole}>
                    {comp.role_label || comp.class_name}
                  </span>
                  {comp.visible && typeof comp.level === 'number' && (
                    <span className={styles.companionRole} data-testid="dnd-companion-level">
                      Lv.{comp.level}
                    </span>
                  )}
                </span>
                {!comp.dead && comp.visible && (
                  <span className={styles.companionCoreVitals}>
                    {typeof comp.hp === 'number' && typeof comp.max_hp === 'number' && (
                      <span
                        className={
                          companionDown ? styles.companionDownBadge : styles.companionHpWrap
                        }
                        data-testid="dnd-companion-hp"
                        title={
                          (comp.max_hp_reduction ?? 0) > 0
                            ? `生命值 ${comp.hp}/${comp.max_hp}（原上限 ${comp.normal_max_hp ?? comp.max_hp + (comp.max_hp_reduction ?? 0)}，上限削减 -${comp.max_hp_reduction}，长休恢复）`
                            : `战友生命值 ${comp.hp}/${comp.max_hp}`
                        }
                      >
                        <Heart size={11} className={styles.companionHeartIcon} aria-hidden="true" />
                        <span className={styles.companionHpTrack} aria-hidden="true">
                          <span
                            className={`${styles.companionHpFill} ${
                              companionDown
                                ? styles.companionHpFillDown
                                : companionLowHp
                                  ? styles.companionHpFillWarn
                                  : ''
                            }`}
                            style={{ width: `${companionHpPct}%` }}
                          />
                        </span>
                        <span className={styles.companionHpText}>
                          {comp.hp}/{comp.max_hp}
                          {(comp.temp_hp ?? 0) > 0 ? ` (+${comp.temp_hp})` : ''}
                        </span>
                      </span>
                    )}
                    {typeof comp.ac === 'number' && (
                      <span className={styles.companionAc}>
                        <Shield size={11} aria-hidden="true" />
                        AC {comp.ac}
                      </span>
                    )}
                  </span>
                )}
              </div>

              {!comp.dead && (
                <span
                  className={styles.stanceGroup}
                  role="group"
                  aria-label="战友战术姿态"
                  data-testid="dnd-companion-stance-group"
                >
                  {STANCE_OPTIONS.map((opt) => {
                    const currentStance = comp.stance ?? dnd.companion_stance ?? 'balanced';
                    const isActive = currentStance === opt.id;
                    const stanceAllowed =
                      !busy &&
                      !defeated &&
                      actor.hp > 0 &&
                      comp.can_change_stance !== false &&
                      dnd.can_change_companion_stance !== false &&
                      Boolean(onPrefillCommand);
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        className={`${styles.stanceBtn} ${isActive ? styles.stanceBtnActive : ''}`}
                        data-stance={opt.id}
                        data-testid={`dnd-companion-stance-${opt.id}`}
                        aria-pressed={isActive}
                        disabled={!stanceAllowed || isActive}
                        title={isActive ? `当前姿态：${opt.title}` : `切换为${opt.title}`}
                        onClick={() => onPrefillCommand?.(opt.command)}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </span>
              )}
            </div>

            {hasCompanionExtras && (
              <div className={styles.companionExtras}>
                {comp.dead ? (
                  <>
                    <span className={styles.companionDead} data-testid="dnd-companion-dead">
                      已阵亡
                    </span>
                    {comp.visible &&
                      (comp.can_revivify || dnd.can_revivify_ally) &&
                      onPrefillCommand && (
                        <button
                          type="button"
                          className={styles.levelUpBtn}
                          disabled={busy || Boolean(dnd.pending) || defeated}
                          data-testid="dnd-companion-revivify"
                          onClick={() => onPrefillCommand(`对${comp.name}施放回生术`)}
                        >
                          回生术复活
                        </button>
                      )}
                  </>
                ) : !comp.visible ? (
                  <span
                    className={styles.companionMissing}
                    data-testid="dnd-companion-out-of-sight"
                    title="战友当前不在主角视野内，无法确认实时位置与状态"
                  >
                    失联（视野外）
                  </span>
                ) : (
                  <>
                    {companionDown && (
                      <span
                        className={styles.companionRescuePulse}
                        data-testid="dnd-companion-rescue-alert"
                      >
                        <AlertTriangle size={11} aria-hidden="true" />
                        需救援！
                      </span>
                    )}
                    {typeof comp.hp === 'number' && comp.hp <= 0 && (
                      <span className={styles.companionDownBadge} data-testid="dnd-companion-down">
                        {comp.stable
                          ? '濒死·已稳定'
                          : comp.death_save_tally
                            ? `濒死 胜${comp.death_save_tally.successes}/败${comp.death_save_tally.failures}`
                            : '濒死未稳定'}
                      </span>
                    )}
                    {(comp.max_hp_reduction ?? 0) > 0 && (
                      <span
                        className={styles.companionDownBadge}
                        data-testid="dnd-companion-hp-reduction"
                        title={`战友生命上限削减 -${comp.max_hp_reduction}，完成长休恢复`}
                      >
                        上限-{comp.max_hp_reduction}
                      </span>
                    )}
                    {(comp.aid_bonus ?? 0) > 0 && (
                      <span
                        className={styles.companionInspBadge}
                        data-testid="dnd-companion-aid-bonus"
                        title={`援助术：战友生命上限 +${comp.aid_bonus}`}
                      >
                        援助+{comp.aid_bonus}
                      </span>
                    )}
                    {comp.silenced && (
                      <span
                        className={styles.companionDownBadge}
                        data-testid="dnd-companion-silenced"
                        title="沉默区内：耳聋、免疫雷鸣伤害、禁施带言语(V)成分法术"
                      >
                        沉默中
                      </span>
                    )}
                    {comp.conditions && comp.conditions.length > 0 && (
                      <span className={styles.companionCond}>
                        {comp.conditions
                          .map((id) => (comp.silenced && id === 'deafened' ? '耳聋' : id))
                          .join('·')}
                      </span>
                    )}
                    {comp.hasted && (
                      <span
                        className={styles.companionInspBadge}
                        data-testid="dnd-companion-hasted"
                        title="加速术生效中：移速翻倍、AC +2、敏捷豁免优势、每回合额外一次受限动作"
                      >
                        加速中
                      </span>
                    )}
                    {comp.haste_lethargy && (
                      <span
                        className={styles.companionDownBadge}
                        data-testid="dnd-companion-lethargy"
                        title="加速术反噬：失能且速度归零直至下一回合结束"
                      >
                        昏睡反噬
                      </span>
                    )}
                    {comp.charmed_hypnotic && (
                      <span
                        className={styles.companionDownBadge}
                        data-testid="dnd-companion-hypnotized"
                        title="催眠图纹影响中：魅惑、失能且速度归零（受伤或他人用动作摇醒可解除）"
                      >
                        催眠失能
                      </span>
                    )}
                    {comp.can_shake_awake && onPrefillCommand && (
                      <button
                        type="button"
                        className={styles.levelUpBtn}
                        disabled={busy || Boolean(dnd.pending) || defeated}
                        data-testid="dnd-companion-shake-awake"
                        onClick={() => onPrefillCommand(`摇醒${comp.name}`)}
                      >
                        摇醒{comp.name}
                      </button>
                    )}
                    {comp.bardic_inspiration && (
                      <span
                        className={styles.companionInspBadge}
                        data-testid="dnd-companion-inspiration"
                        title={`战友持有诗人激励骰 1d${comp.bardic_inspiration.die}（余 ${comp.bardic_inspiration.remaining_sec} 秒，公开攻击或豁免差 1–${comp.bardic_inspiration.die} 自动加掷）`}
                      >
                        <Music size={10} aria-hidden="true" />
                        激励 d{comp.bardic_inspiration.die}
                      </span>
                    )}
                    {compSpellSlots.map(([lvl, tier]) => (
                      <span key={lvl} className={styles.companionSlot}>
                        {lvl}环 {tier.current}/{tier.max}
                      </span>
                    ))}
                  </>
                )}
                {dnd.can_advance_rescue && (
                  <span className={styles.companionRescueTag} data-testid="dnd-can-advance-rescue">
                    可推进救援
                  </span>
                )}
              </div>
            )}
          </div>
        );
      })()}

      {showSecondaryDetails && hasEffectsContent && (
        <div
          className={`${styles.effectsRow} ${!mobileDetailsOpen ? styles.mobileSecondaryCollapsed : ''}`}
        >
          {dnd.attunement && (
            <span
              className={styles.attuneBadge}
              data-testid="dnd-attunement-badge"
              title={`魔法物品同调：已同调 ${dnd.attunement.used}/${dnd.attunement.max} 件`}
            >
              <Sparkles size={11} aria-hidden="true" />
              同调 {dnd.attunement.used}/{dnd.attunement.max}
              {dnd.attunement.items.length > 0
                ? ` · ${dnd.attunement.items.map((it) => `${it.name}${it.active ? '' : '(暂休)'}`).join('、')}`
                : ''}
            </span>
          )}
          {dnd.feats?.map((ft) => (
            <span
              key={ft.id}
              className={styles.featBadge}
              data-testid={`dnd-feat-${ft.id}`}
              title={ft.summary || ft.name}
            >
              专长：{ft.name}
            </span>
          ))}
          {dnd.death_save_tally && actor.hp <= 0 && !dnd.stable && (
            <span
              className={styles.deathSaveBadge}
              data-testid="dnd-death-save-tally"
              title={`死亡豁免进度：成功 ${dnd.death_save_tally.successes}/3（满 3 次稳定），失败 ${dnd.death_save_tally.failures}/3（满 3 次阵亡）`}
            >
              <Heart size={11} aria-hidden="true" />
              死亡豁免 ✓{dnd.death_save_tally.successes}/3 · ×{dnd.death_save_tally.failures}/3
            </span>
          )}
          {dnd.stable && actor.hp <= 0 && (
            <span
              className={styles.stableBadge}
              data-testid="dnd-stable-badge"
              title="生命值 0 且已稳定，安全脱战后可等待 1d4 小时苏醒并恢复 1 点生命值"
            >
              <Heart size={11} aria-hidden="true" />
              昏迷·已稳定{dnd.can_recover_stable ? '（可等待苏醒）' : ''}
            </span>
          )}
          {dnd.focus_points && (
            <span
              className={styles.monkBadge}
              data-testid="dnd-focus-points-badge"
              title={`武僧专注点：${dnd.focus_points.current}/${dnd.focus_points.max}（短休与长休全部恢复${
                dnd.monk_focus_dc ? ` · 专注豁免 DC ${dnd.monk_focus_dc}` : ''
              }${dnd.martial_arts_die ? ` · 武艺骰 1d${dnd.martial_arts_die}` : ''}）`}
            >
              <Hand size={11} aria-hidden="true" />
              专注点 {dnd.focus_points.current}/{dnd.focus_points.max}
            </span>
          )}
          {dnd.innate_sorcery && (
            <span
              className={dnd.innate_sorcery.active ? styles.sorcererActiveBadge : styles.sorcererBadge}
              data-testid="dnd-innate-sorcery-badge"
              title={
                dnd.innate_sorcery.active
                  ? `天生魔力已激活：术士法术豁免 DC +1，术士法术攻击检定享有优势（剩余 ${dnd.innate_sorcery.remaining_sec} 秒，非专注；剩余次数 ${dnd.innate_sorcery.current}/${dnd.innate_sorcery.max}）`
                  : `天生魔力：剩余 ${dnd.innate_sorcery.current}/${dnd.innate_sorcery.max} 次（长休恢复，开启后 60 秒内术士法术 DC+1 且法术攻击优势）`
              }
            >
              <Flame size={11} aria-hidden="true" />
              {dnd.innate_sorcery.active
                ? `天生魔力中（DC+1·优势 · ${dnd.innate_sorcery.remaining_sec}s）`
                : `天生魔力 ${dnd.innate_sorcery.current}/${dnd.innate_sorcery.max}`}
            </span>
          )}
          {dnd.sorcery_points && (
            <span
              className={styles.sorcererBadge}
              data-testid="dnd-sorcery-points-badge"
              title={`魔力之源术法点：${dnd.sorcery_points.current}/${dnd.sorcery_points.max}（${actor.level >= 5 ? '每长休间一次短休至多恢复 2 点，' : ''}长休恢复全部，支持位点互换与瞬发/极效超魔）`}
            >
              <Sparkles size={11} aria-hidden="true" />
              术法点 {dnd.sorcery_points.current}/{dnd.sorcery_points.max}
            </span>
          )}
          {dnd.bardic_inspiration && (
            <span
              className={styles.bardBadge}
              data-testid="dnd-bardic-inspiration-badge"
              title={`诗人激励：${dnd.bardic_inspiration.current}/${dnd.bardic_inspiration.max} 枚（d${dnd.bardic_inspiration.die}，${actor.level >= 5 ? '短休或长休回满，可耗一个法术位恢复一次' : '长休回满'}。尖刻嘲弄可削减 60ft 内可见敌方的攻击检定或伤害）`}
            >
              <Music size={11} aria-hidden="true" />
              诗人激励 {dnd.bardic_inspiration.current}/{dnd.bardic_inspiration.max} (d{dnd.bardic_inspiration.die})
            </span>
          )}
          {dnd.faerie_fire_targets && dnd.faerie_fire_targets.length > 0 && (
            <span
              className={styles.faerieBadge}
              data-testid="dnd-faerie-fire-badge"
              title="妖火显形：受影响可见目标发出 10ft 微光、无法受益于隐形，对其攻击检定享有优势（专注）"
            >
              <Sparkles size={11} aria-hidden="true" />
              妖火显形 · {dnd.faerie_fire_targets.length} 目标
            </span>
          )}
          {dnd.wild_shape_form && (
            <span
              className={styles.druidActiveBadge}
              data-testid="dnd-wild-shape-form-badge"
              title={`荒野形态已激活：${dnd.wild_shape_form.name}（AC ${dnd.wild_shape_form.ac} · 移速 ${dnd.wild_shape_form.speed_ft}ft${
                dnd.wild_shape_form.blindsight_ft ? ` · 盲视 ${dnd.wild_shape_form.blindsight_ft}ft` : ''
              } · 剩余 ${dnd.wild_shape_form.remaining_sec} 秒；装备融合且禁止施放新法术，可移动月华之光与发动大地之助）`}
            >
              <PawPrint size={11} aria-hidden="true" />
              兽形：{dnd.wild_shape_form.name}（AC {dnd.wild_shape_form.ac} · {dnd.wild_shape_form.speed_ft}ft
              {dnd.wild_shape_form.blindsight_ft ? ` · 盲视${dnd.wild_shape_form.blindsight_ft}ft` : ''}）
            </span>
          )}
          {dnd.wild_shape_uses && (
            <span
              className={styles.druidBadge}
              data-testid="dnd-wild-shape-uses-badge"
              title={`荒野形态：${dnd.wild_shape_uses.current}/${dnd.wild_shape_uses.max} 次（短休恢复 1 次、长休回满；可用于变身狼/巨狼蛛或发动大地之助）`}
            >
              <PawPrint size={11} aria-hidden="true" />
              荒野形态 {dnd.wild_shape_uses.current}/{dnd.wild_shape_uses.max}
            </span>
          )}
          {dnd.shillelagh && (
            <span
              className={styles.druidBadge}
              data-testid="dnd-shillelagh-badge"
              title={`橡棍术生效中（剩余 ${dnd.shillelagh.remaining_sec} 秒，非专注），木棍近战改用感知${staffAttack}，伤害 ${staffDamage} 力场或钝击`}
            >
              <Sparkles size={11} aria-hidden="true" />
              橡棍术（{staffDamage} · {dnd.shillelagh.remaining_sec}s）
            </span>
          )}
          {dnd.moonbeam && (
            <span
              className={styles.moonbeamBadge}
              data-testid="dnd-moonbeam-badge"
              title={`月华之光光柱生效中（剩余 ${dnd.moonbeam.remaining_sec} 秒，专注；后续回合可用主动作移动 60ft）`}
            >
              <Moon size={11} aria-hidden="true" />
              月华之光 · {dnd.moonbeam.remaining_sec}s
            </span>
          )}
          {dnd.spirit_guardians && (
            <span
              className={styles.radiantBadge}
              data-testid="dnd-spirit-guardians-badge"
              title={`灵体守卫 15ft 随身散发（剩余 ${dnd.spirit_guardians.remaining_sec} 秒，专注；敌方移速减半，${dnd.spirit_guardians.dice ?? '3d8'} ${dnd.spirit_guardians.damage_type === 'necrotic' ? '黯蚀' : '光耀'}${dnd.spirit_guardians.excluded_names?.length ? `，保护：${dnd.spirit_guardians.excluded_names.join('、')}` : ''}）`}
            >
              <Sparkles size={11} aria-hidden="true" />
              灵体守卫({dnd.spirit_guardians.dice ?? '3d8'}) · {dnd.spirit_guardians.remaining_sec}s
            </span>
          )}
          {dnd.hasted && (
            <span
              className={styles.rangerBadge}
              data-testid="dnd-hasted-badge"
              title={`加速术生效中（剩余 ${dnd.hasted.remaining_sec} 秒，移速翻倍、AC +2、敏捷豁免优势、每回合额外一次受限动作；结束时将陷入昏睡反噬至下回合末）`}
            >
              <Sparkles size={11} aria-hidden="true" />
              {dnd.hasted.target_name && dnd.hasted.target_name !== actor.name
                ? `${dnd.hasted.target_name}加速中`
                : '加速术 +2AC/×2速'} · {dnd.hasted.remaining_sec}s
            </span>
          )}
          {dnd.haste_lethargy && (
            <span
              className={styles.rageBadge}
              data-testid="dnd-haste-lethargy-badge"
              title="加速术反噬：失能且速度归零，无法移动或采取动作/附赠/反应直至你下一回合结束"
            >
              加速反噬 · 失能/0速
            </span>
          )}
          {dnd.silenced && (
            <span
              className={styles.rageBadge}
              data-testid="dnd-silenced-badge"
              title="处于沉默术区域内：耳聋、免疫雷鸣伤害、无法施放含言语(V)成分的法术（反制法术、催眠图纹、次级幻象与无成分魔杖不受限）"
            >
              沉默区内 · 禁V/耳聋/免雷鸣
            </span>
          )}
          {dnd.aid && (
            <span
              className={styles.rangerBadge}
              data-testid="dnd-aid-badge"
              title={`援助术生效中：生命上限与当前生命 +${dnd.aid.bonus}（剩余 ${Math.ceil(dnd.aid.remaining_sec / 60)} 分钟，无专注）`}
            >
              <Sparkles size={11} aria-hidden="true" />
              援助术 +{dnd.aid.bonus} HP · {Math.ceil(dnd.aid.remaining_sec / 60)}m
            </span>
          )}
          {dnd.vex_target && (
            <span
              className={styles.rangerBadge}
              data-testid="dnd-vex-badge"
              title={`武器精通·扰乱：下一次对「${dnd.vex_target.name}」的攻击检定具有优势（持续至你下回合结束）`}
            >
              扰乱优 · {dnd.vex_target.name}
            </span>
          )}
          {dnd.sapped && (
            <span
              className={styles.rageBadge}
              data-testid="dnd-sapped-badge"
              title="武器精通·削弱：你在施加者下回合开始前的下一次攻击检定具有劣势"
            >
              被削弱 · 下击劣势
            </span>
          )}
          {dnd.weapon_slowed && (
            <span
              className={styles.rageBadge}
              data-testid="dnd-weapon-slowed-badge"
              title="武器精通·减速：速度降低 10ft（持续至施加者下回合开始）"
            >
              武器减速 -10ft
            </span>
          )}
          {dnd.pact_magic && (
            <span
              className={styles.warlockBadge}
              data-testid="dnd-pact-magic-badge"
              title={`契约魔法：${dnd.pact_magic.slot_level} 环契约位 ${dnd.pact_magic.current}/${dnd.pact_magic.max}（短休与长休全部恢复）`}
            >
              <Sparkles size={11} aria-hidden="true" />
              契约位({dnd.pact_magic.slot_level}环) {dnd.pact_magic.current}/{dnd.pact_magic.max}
            </span>
          )}
          {dnd.hex_target && (
            <span
              className={styles.warlockBadge}
              data-testid="dnd-hex-badge"
              title={`脆弱诅咒：命中该目标追加 1d6 黯蚀伤，目标${ABILITY_ZH[dnd.hex_target.ability] ?? dnd.hex_target.ability}属性检定受劣势（专注）`}
            >
              <Sparkles size={11} aria-hidden="true" />
              脆弱诅咒：{dnd.hex_target.name}（{ABILITY_ZH[dnd.hex_target.ability] ?? dnd.hex_target.ability}劣势）
            </span>
          )}
          {!dnd.hex_target && dnd.can_move_hex && (
            <span
              className={styles.warlockBadge}
              data-testid="dnd-hex-badge"
              title="原诅咒目标已倒下，后续本人回合可用附赠动作转移脆弱诅咒至 90ft 内可见新目标"
            >
              <Sparkles size={11} aria-hidden="true" />
              脆弱诅咒 · 可转移
            </span>
          )}
          {dnd.hunters_mark_target && (
            <span
              className={styles.rangerBadge}
              data-testid="dnd-hunters-mark-badge"
              title="猎人印记：命中该目标的攻击检定额外造成 1d6 力场伤害（专注）"
            >
              <Compass size={11} aria-hidden="true" />
              猎人印记：{dnd.hunters_mark_target.name}
            </span>
          )}
          {!dnd.hunters_mark_target && dnd.can_move_hunters_mark && (
            <span
              className={styles.rangerBadge}
              data-testid="dnd-hunters-mark-badge"
              title="原标记目标已倒下，可用附赠动作转移猎人印记至 90ft 内可见新目标"
            >
              <Compass size={11} aria-hidden="true" />
              猎人印记 · 可转移
            </span>
          )}
          {dnd.longstrider && (
            <span
              className={styles.rangerBadge}
              data-testid="dnd-longstrider-badge"
              title={`大步奔行：移动速度 +${dnd.longstrider.speed_bonus_ft}ft（非专注）`}
            >
              <Footprints size={11} aria-hidden="true" />
              大步奔行 +{dnd.longstrider.speed_bonus_ft}ft
            </span>
          )}
          {dnd.sacred_weapon_active && (
            <span
              className={styles.radiantBadge}
              data-testid="dnd-sacred-weapon-badge"
              title="奉献誓言·圣化武器：命中额外加魅力调整值，可造成光耀伤害（不占专注）"
            >
              <Sparkles size={11} aria-hidden="true" />
              圣化武器：
              {dnd.sacred_weapon_active.weapon_name ||
                ({ longsword: '长剑', javelin: '标枪' }[dnd.sacred_weapon_active.weapon_id] ??
                  dnd.sacred_weapon_active.weapon_id)}
              {typeof dnd.sacred_weapon_active.attack_bonus === 'number'
                ? ` (+${dnd.sacred_weapon_active.attack_bonus})`
                : ''}
            </span>
          )}
          {dnd.shield_of_faith && (
            <span
              className={styles.radiantBadge}
              data-testid="dnd-sof-badge"
              title="虔诚护盾：护甲等级 AC +2（专注）"
            >
              <Shield size={11} aria-hidden="true" />
              虔诚护盾 +2 AC
            </span>
          )}
          {dnd.raging && (
            <span
              className={styles.rageBadge}
              data-testid="dnd-rage-badge"
              title="狂暴状态：钝击/穿刺/挥砍抗性、力量攻击+2伤害、力量检定与豁免优势（不可施法或维持专注）"
            >
              <Flame size={11} aria-hidden="true" />
              狂暴中{dnd.rage_maintained === false ? '（待维持）' : ''}
            </span>
          )}
          {dnd.reckless_active && (
            <span
              className={styles.recklessBadge}
              data-testid="dnd-reckless-badge"
              title="鲁莽攻击：至你下回合开始前，你的力量攻击具优势，敌人对你的攻击也具优势"
            >
              <Swords size={11} aria-hidden="true" />
              鲁莽（攻防优势）
            </span>
          )}
          {dnd.frenzy_available && (
            <span
              className={styles.rageBadge}
              data-testid="dnd-frenzy-badge"
              title="狂乱就绪：本回合首次命中的力量攻击额外造成 2d6 同类型伤害"
            >
              <Flame size={11} aria-hidden="true" />
              狂乱就绪 +2d6
            </span>
          )}
          {ready_action && (
            <span
              className={styles.concBadge}
              data-testid="dnd-ready-badge"
              title={`预备动作（反应触发）：${ready_action.label}`}
            >
              <Swords size={11} aria-hidden="true" />
              {ready_action.label}
            </span>
          )}
          {hit_dice && (
            <span
              className={styles.featureBadge}
              data-testid="dnd-hit-dice-badge"
              title={`生命骰：剩余 ${hit_dice.current}/${hit_dice.max} 枚（短休每枚掷 1d${hit_dice.die}+体质调整值恢复生命）`}
            >
              生命骰 {hit_dice.current}/{hit_dice.max} (d{hit_dice.die})
            </span>
          )}
          {visibleFeatures.map((feat) => (
            <span
              key={feat.id}
              className={styles.featureBadge}
              data-testid={`dnd-feature-${feat.id}`}
              title={`${feat.name}：剩余 ${feat.uses}/${feat.max_uses} 次`}
            >
              <Sparkles size={11} aria-hidden="true" />
              {feat.name} {feat.uses}/{feat.max_uses}
            </span>
          ))}
          {concentration && (
            <span className={styles.concBadge} data-testid="dnd-concentration-badge">
              <Sparkles size={11} aria-hidden="true" />
              专注：{concentration.spell_id === 'ready' ? '预备法术' : concentration.spell_name}
            </span>
          )}
          {summons.map((s) => {
            const dist = bandLabel(s.distance_band, s.distance_ft);
            return (
              <span key={s.id} className={styles.summonBadge} data-testid={`dnd-summon-${s.id}`}>
                <Hand size={11} aria-hidden="true" />
                {s.name}
                {dist ? ` · ${dist}` : ''}
                {typeof s.remaining_rounds === 'number' ? ` · 余${s.remaining_rounds}轮` : ''}
                {s.holding ? ` · 持「${s.holding}」` : ''}
              </span>
            );
          })}
          {conditions.map((c) => (
            <span key={c.id} className={styles.condBadge}>
              {c.name}
            </span>
          ))}
        </div>
      )}

      {isMapVisible && tactical_map && (
        <div
          className={styles.mapDrawerShell}
          data-testid="dnd-map-drawer-overlay"
          role="region"
          aria-label="战术地图"
        >
          <div className={styles.mobileOverlayHead}>
            <span className={styles.mobileOverlayTitle}>
              <MapIcon size={14} aria-hidden="true" />
              <strong>战术地图</strong>
              {locationName && <span className={styles.mobileOverlayLoc}>· {locationName}</span>}
            </span>
            <button
              type="button"
              className={styles.mobileOverlayClose}
              onClick={() => setMapOpen(false)}
              data-testid="dnd-map-drawer-close"
            >
              <X size={14} aria-hidden="true" />
              <span>收起地图</span>
            </button>
          </div>
          <div className={styles.mapDrawerContent}>
            <TacticalMiniMap
              map={tactical_map}
              dnd={dnd}
              busy={busy}
              oilName={oilName}
              hasThievesTools={hasThievesTools}
              hasHealingPotion={hasHealingPotion}
              hasGreaterHealingPotion={hasGreaterHealingPotion}
              onPrefillCommand={onPrefillCommand}
            />
          </div>
        </div>
      )}

      {isSheetVisible && (() => {
        const cantripMetas = (actor.cantrips ?? []).map((name) => lookupSpellMeta(name, 0));
        const preparedMetas = (actor.prepared ?? []).map((name) => lookupSpellMeta(name, 1));
        const totalSpellCount = cantripMetas.length + preparedMetas.length;
        const rawSpellGroups: { level: 0 | 1 | 2 | 3; label: string; spells: typeof cantripMetas }[] = [
          { level: 0, label: '0 环戏法', spells: cantripMetas },
          { level: 1, label: '1 环法术', spells: preparedMetas.filter((s) => s.level === 1) },
          { level: 2, label: '2 环法术', spells: preparedMetas.filter((s) => s.level === 2) },
          { level: 3, label: '3 环法术', spells: preparedMetas.filter((s) => s.level === 3) },
        ];
        const groupedSpells = rawSpellGroups.filter((g) => g.spells.length > 0);

        const lowestSlotFor = (lvl: number): number | null => {
          if (lvl === 0) return 0;
          const regular = slotLevels
            .map(Number)
            .filter((n) => n >= lvl && (spell_slots[String(n)]?.current ?? 0) > 0);
          const pact =
            dnd.pact_magic && dnd.pact_magic.current > 0 && dnd.pact_magic.slot_level >= lvl
              ? [dnd.pact_magic.slot_level]
              : [];
          const all = [...regular, ...pact].sort((a, b) => a - b);
          return all.length > 0 ? all[0] : null;
        };

        const slotStatusLabel = (lvl: 0 | 1 | 2 | 3): string => {
          if (lvl === 0) return '不耗环位';
          const tier = spell_slots[String(lvl)];
          if (tier) return `环位 ${tier.current}/${tier.max}`;
          if (dnd.pact_magic && dnd.pact_magic.slot_level >= lvl) {
            return `契约 ${dnd.pact_magic.current}/${dnd.pact_magic.max} (${dnd.pact_magic.slot_level}环)`;
          }
          const up = lowestSlotFor(lvl);
          return up !== null ? `可用 ${up} 环升环` : '环位耗尽';
        };

        const hasBuildEntries = Boolean(
          dnd.jack_of_all_trades ||
            (dnd.feats && dnd.feats.length > 0) ||
            dnd.attunement ||
            (dnd.magic_items &&
              dnd.magic_items.some((it) => it.shield || it.can_equip || it.can_unequip || it.wand)) ||
            (dnd.progression?.notes && dnd.progression.notes.length > 0),
        );

        const handleCastPrefill = (spell: (typeof cantripMetas)[number]) => {
          if (!onPrefillCommand || spell.cost === 'reaction') return;
          const slotUsed = lowestSlotFor(spell.level);
          if (spell.level > 0 && slotUsed === null) return;
          const upcastPrefix =
            spell.level > 0 && slotUsed !== null && slotUsed > spell.level
              ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[slotUsed] ?? `${slotUsed}环`)
              : '';
          const cmd = spell.buildPrefillCommand(upcastPrefix);
          if (!cmd) return;
          onPrefillCommand(cmd);
          setSheetOpen(false);
        };

        return (
          <div className={styles.sheetDrawer} data-testid="dnd-sheet-drawer">
            <div className={styles.sheetHeader}>
              <span className={styles.sheetTitle}>
                <BookOpen size={13} aria-hidden="true" />
                <strong>{actor.name} · 角色卡</strong>
              </span>
              <div className={styles.sheetTabs} role="tablist" aria-label="角色卡分页">
                <button
                  type="button"
                  role="tab"
                  aria-selected={sheetTab === 'combat'}
                  className={`${styles.sheetTabBtn} ${sheetTab === 'combat' ? styles.sheetTabBtnActive : ''}`}
                  onClick={() => setSheetTab('combat')}
                  data-testid="dnd-sheet-tab-combat"
                >
                  战力与装备
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={sheetTab === 'spells'}
                  className={`${styles.sheetTabBtn} ${sheetTab === 'spells' ? styles.sheetTabBtnActive : ''}`}
                  onClick={() => setSheetTab('spells')}
                  data-testid="dnd-sheet-tab-spells"
                >
                  <Wand2 size={12} aria-hidden="true" />
                  法术书
                  {totalSpellCount > 0 && <span className={styles.sheetTabCount}>{totalSpellCount}</span>}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={sheetTab === 'build'}
                  className={`${styles.sheetTabBtn} ${sheetTab === 'build' ? styles.sheetTabBtnActive : ''}`}
                  onClick={() => setSheetTab('build')}
                  data-testid="dnd-sheet-tab-build"
                >
                  专长 · 物品与进阶
                </button>
              </div>
              <button
                type="button"
                className={styles.sheetCloseBtn}
                onClick={() => setSheetOpen(false)}
                aria-label="收起角色卡"
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>

            <div className={styles.sheetDrawerBody}>
              {sheetTab === 'combat' && (
                <>
                  {actor.abilities && (
                    <div className={styles.abilityGrid}>
                      {(
                        [
                          ['力量', actor.abilities.str],
                          ['敏捷', actor.abilities.dex],
                          ['体质', actor.abilities.con],
                          ['智力', actor.abilities.int],
                          ['感知', actor.abilities.wis],
                          ['魅力', actor.abilities.cha],
                        ] as const
                      ).map(([label, score]) => (
                        <div key={label} className={styles.abilityCell}>
                          <span className={styles.abilityLabel}>{label}</span>
                          <strong>{score}</strong>
                          <span className={styles.abilityMod}>{abilityMod(score)}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {actor.weapons && actor.weapons.length > 0 && (
                    <div className={styles.weaponSection} data-testid="dnd-sheet-weapons-section">
                      <div className={styles.weaponSectionHead}>
                        <span className={styles.sheetKey}>
                          <Swords size={12} aria-hidden="true" />
                          武器装备
                        </span>
                      </div>
                      <div className={styles.weaponGrid}>
                        {actor.weapons.map((w, idx) => {
                          const masteryMeta = w.mastered
                            ? resolveWeaponMasteryMeta(w.mastery, w.mastery_name)
                            : null;
                          return (
                            <div
                              key={w.instance_id || `${w.id}-${idx}`}
                              className={`${styles.weaponCard} ${w.magical ? styles.weaponCardMagic : ''}`}
                            >
                              <div className={styles.weaponCardTop}>
                                <strong className={styles.weaponName}>
                                  {formatWeaponName(w)}
                                  {typeof w.quantity === 'number' ? ` ×${w.quantity}` : ''}
                                </strong>
                                {w.magical && !w.name.includes('+1') && (
                                  <span className={styles.weaponMagicPill}>魔法 +1</span>
                                )}
                                {w.damage_dice && (
                                  <span className={styles.weaponDice}>
                                    {w.damage_dice}
                                    {w.damage_type ? ` ${formatDamageType(w.damage_type)}` : ''}
                                  </span>
                                )}
                              </div>
                              <div className={styles.weaponMetaTags}>
                                {typeof w.reach_ft === 'number' && w.reach_ft > 5 && (
                                  <span className={styles.weaponPropTag}>触及 {w.reach_ft}ft</span>
                                )}
                                {typeof w.thrown_range_ft === 'number' && (
                                  <span className={styles.weaponPropTag}>
                                    投掷 {w.thrown_range_ft}/{w.thrown_long_range_ft ?? w.thrown_range_ft * 3}ft
                                  </span>
                                )}
                                {w.light && <span className={styles.weaponPropTag}>轻型</span>}
                                {w.mastered && w.mastery_name && (
                                  <span
                                    className={`${styles.masteryBadge} ${
                                      masteryMeta ? styles[`mastery_${masteryMeta.tone}`] : ''
                                    }`}
                                    title={masteryMeta ? `${masteryMeta.label}：${masteryMeta.shortDesc}` : w.mastery_name}
                                  >
                                    精通·{w.mastery_name}
                                    {masteryMeta && (
                                      <span className={styles.masteryInlineDesc}> · {masteryMeta.shortDesc}</span>
                                    )}
                                  </span>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {dnd.weapon_masteries && dnd.weapon_masteries.length > 0 && (
                    <div className={styles.masteryPanel} data-testid="dnd-sheet-masteries-row">
                      <div className={styles.masteryPanelHead}>
                        <span className={styles.sheetKey}>
                          武器精通配置
                          {typeof dnd.weapon_mastery_cap === 'number'
                            ? ` (${dnd.weapon_masteries.length}/${dnd.weapon_mastery_cap})`
                            : ''}
                        </span>
                      </div>
                      <div className={styles.masteryChipsRow}>
                        {dnd.weapon_masteries.map((m) => {
                          const meta = resolveWeaponMasteryMeta(m.mastery, m.mastery_name);
                          return (
                            <span
                              key={`${m.weapon_id}-${m.mastery}`}
                              className={`${styles.masteryBadge} ${meta ? styles[`mastery_${meta.tone}`] : ''}`}
                              title={meta ? `${m.weapon_name}（${m.mastery_name}）：${meta.shortDesc}` : `${m.weapon_name}（${m.mastery_name}）`}
                            >
                              <strong>{m.weapon_name}</strong>
                              <span>（{m.mastery_name}）</span>
                              {meta && <span className={styles.masteryInlineDesc}>· {meta.shortDesc}</span>}
                            </span>
                          );
                        })}
                      </div>
                      {typeof dnd.weapon_mastery_cap === 'number' && dnd.weapon_mastery_cap > 0 && (
                        <p className={styles.masterySwapHint}>
                          <Info size={11} aria-hidden="true" />
                          长休可声明换备武器精通（如「长休并把长剑精通换成巨斧」）
                        </p>
                      )}
                    </div>
                  )}
                </>
              )}

              {sheetTab === 'spells' && (
                <div className={styles.spellbookWrap} data-testid="dnd-sheet-spellbook">
                  {totalSpellCount === 0 ? (
                    <p className={styles.spellEmptyNote}>
                      该职业以武艺与体能见长，无需法术书。
                    </p>
                  ) : (
                    <>
                      <p className={styles.spellbookHint}>
                        <Sparkles size={11} aria-hidden="true" />
                        点击法术芯片即可一键预填中文施法指令（★ 为专注法术，反应法术将在触发窗自动弹出）
                      </p>
                      {groupedSpells.map((group) => (
                        <div key={group.level} className={styles.spellGroup}>
                          <div className={styles.spellGroupHead}>
                            <span className={styles.sheetKey}>{group.label}</span>
                            <span className={styles.spellGroupSlot}>{slotStatusLabel(group.level)}</span>
                          </div>
                          <div className={styles.spellChipGrid}>
                            {group.spells.map((spell) => {
                              const isReaction = spell.cost === 'reaction';
                              const silenceBlocked = Boolean(dnd.silenced && !spell.silencedSafe);
                              const slotMissing = spell.level > 0 && lowestSlotFor(spell.level) === null;
                              const chipDisabled =
                                busy ||
                                Boolean(dnd.pending) ||
                                defeated ||
                                !onPrefillCommand ||
                                isReaction ||
                                silenceBlocked ||
                                slotMissing;
                              const chipTitle = isReaction
                                ? `${spell.zh}（反应法术 · 触发条件满足时将在反应窗口自动弹出）`
                                : silenceBlocked
                                  ? `${spell.zh}（沉默区内无法施放含言语成分的法术）`
                                  : slotMissing
                                    ? `${spell.zh}（当前可用法术位不足）`
                                    : `点击预填施放「${spell.zh}」 · ${spellCostLabel(spell.cost)} · 射程 ${spell.rangeLabel}${spell.concentration ? ' · 专注' : ''}`;
                              return (
                                <button
                                  key={`${group.level}-${spell.id}-${spell.zh}`}
                                  type="button"
                                  className={`${styles.spellChip} ${
                                    isReaction ? styles.spellChipReaction : ''
                                  } ${silenceBlocked || slotMissing ? styles.spellChipBlocked : ''}`}
                                  disabled={chipDisabled}
                                  title={chipTitle}
                                  data-testid="dnd-spellbook-chip"
                                  data-spell-id={spell.id}
                                  onClick={() => handleCastPrefill(spell)}
                                >
                                  <span className={styles.spellChipName}>
                                    {spell.concentration && (
                                      <span className={styles.spellConcStar} aria-hidden="true">
                                        ★
                                      </span>
                                    )}
                                    {spell.zh}
                                  </span>
                                  {spell.cost !== 'action' && (
                                    <span className={styles.spellCostTag}>{spellCostLabel(spell.cost)}</span>
                                  )}
                                  <span className={styles.spellRangeTag}>{spell.rangeLabel}</span>
                                  {silenceBlocked && (
                                    <span className={styles.spellWarnTag}>沉默禁V</span>
                                  )}
                                  {!silenceBlocked && slotMissing && (
                                    <span className={styles.spellWarnTag}>缺环位</span>
                                  )}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </>
                  )}
                </div>
              )}

              {sheetTab === 'build' && (
                <div className={styles.sheetMetaRows} data-testid="dnd-sheet-build-panel">
                  {dnd.jack_of_all_trades && (
                    <div className={styles.sheetLine} data-testid="dnd-jack-of-all-trades-row">
                      <span className={styles.sheetKey}>特长</span>
                      <span>万事通（未熟练技能检定 +1 · 察觉/隐匿专精）</span>
                    </div>
                  )}
                  {dnd.feats && dnd.feats.length > 0 && (
                    <div className={styles.sheetLine} data-testid="dnd-sheet-feats-row">
                      <span className={styles.sheetKey}>专长</span>
                      <span>
                        {dnd.feats.map((f) => (f.summary ? `${f.name}（${f.summary}）` : f.name)).join(' · ')}
                      </span>
                    </div>
                  )}
                  {dnd.attunement && (
                    <div className={styles.sheetLine} data-testid="dnd-sheet-attunement-row">
                      <span className={styles.sheetKey}>
                        魔法同调 ({dnd.attunement.used}/{dnd.attunement.max})
                      </span>
                      <span>
                        {dnd.attunement.items.length > 0
                          ? dnd.attunement.items
                              .map((it) => `${it.name}${it.summary ? `（${it.summary}）` : ''}${it.active ? '' : '[未生效]'}`)
                              .join(' · ')
                          : '暂无已同调物品'}
                      </span>
                      {onPrefillCommand &&
                        (dnd.magic_items ?? [])
                          .filter((it) => it.can_attune || it.can_unattune)
                          .map((it) => (
                            <button
                              key={it.id}
                              type="button"
                              className={styles.levelUpBtn}
                              disabled={busy || Boolean(dnd.pending) || defeated}
                              data-testid={`dnd-sheet-${it.can_unattune ? 'unattune' : 'attune'}-${it.id}`}
                              onClick={() =>
                                onPrefillCommand(
                                  it.can_unattune ? `短休并解除同调${it.name}` : `短休并同调${it.name}`,
                                )
                              }
                            >
                              {it.can_unattune ? `解除同调${it.name}` : `同调${it.name}`}
                            </button>
                          ))}
                    </div>
                  )}
                  {dnd.magic_items &&
                    dnd.magic_items.some((it) => it.shield || it.can_equip || it.can_unequip) && (
                      <div className={styles.sheetLine} data-testid="dnd-sheet-shield-row">
                        <span className={styles.sheetKey}>魔法护具</span>
                        <span>
                          {dnd.magic_items
                            .filter((it) => it.shield || it.can_equip || it.can_unequip)
                            .map((it) => `${it.name}（${it.worn ? '已装备' : '未装备'}${it.summary ? ` · ${it.summary}` : ''}）`)
                            .join(' · ')}
                        </span>
                        {onPrefillCommand &&
                          dnd.magic_items
                            .filter((it) => it.can_equip || it.can_unequip)
                            .map((it) => (
                              <button
                                key={it.id}
                                type="button"
                                className={styles.levelUpBtn}
                                disabled={busy || Boolean(dnd.pending) || defeated}
                                data-testid={`dnd-sheet-${it.can_unequip ? 'unequip' : 'equip'}-${it.id}`}
                                onClick={() =>
                                  onPrefillCommand(
                                    it.can_unequip ? `卸下${it.name}` : `装备${it.name}`,
                                  )
                                }
                              >
                                {it.can_unequip ? `卸下${it.name}` : `装备${it.name}`}
                              </button>
                            ))}
                      </div>
                    )}
                  {dnd.magic_items &&
                    dnd.magic_items.some((it) => it.wand) && (
                      <div className={styles.sheetLine} data-testid="dnd-sheet-wand-row">
                        <span className={styles.sheetKey}>充能魔杖</span>
                        <span>
                          {dnd.magic_items
                            .filter((it) => it.wand)
                            .map(
                              (it) =>
                                `${it.name}（充能 ${it.charges ?? 0}/${it.max_charges ?? 7}${it.summary ? ` · ${it.summary}` : ''}）`,
                            )
                            .join(' · ')}
                        </span>
                      </div>
                    )}
                  {dnd.progression?.notes && dnd.progression.notes.length > 0 && (
                    <div className={styles.sheetLine} data-testid="dnd-sheet-progression-row">
                      <span className={styles.sheetKey}>进阶</span>
                      <span>{dnd.progression.notes.join(' · ')}</span>
                    </div>
                  )}
                  {hit_dice && (
                    <div className={styles.sheetLine}>
                      <span className={styles.sheetKey}>生命骰</span>
                      <span>
                        当前余 {hit_dice.current}/{hit_dice.max} 枚（1d{hit_dice.die} · 短休可掷骰回血）
                      </span>
                    </div>
                  )}
                  {!hasBuildEntries && (
                    <p className={styles.spellEmptyNote}>
                      当前尚未习得专长或同调魔法物品，升级至 4 级或在探索中拾获秘宝后将自动收录。
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>
        );
      })()}

      {isTurnBased && initiative_order.length > 0 && (
        <div className={styles.initRow} aria-label="先攻序列" data-testid="dnd-initiative-bar">
          {initiative_order.map((entry) => {
            const dist = bandLabel(entry.distance_band, entry.distance_ft);
            const focus =
              entry.concentration ??
              tactical_map?.tokens.find((token) => token.kind === 'hostile' && token.id === entry.id)
                ?.concentration;
            return (
              <span
                key={entry.id}
                className={`${styles.initChip} ${entry.active ? styles.initActive : ''} ${
                  entry.faction === 'hostile' ? styles.initHostile : styles.initParty
                }`}
              >
                <span className={styles.initNum}>{entry.initiative}</span>
                <span>{entry.name}</span>
                {typeof entry.hp === 'number' && typeof entry.max_hp === 'number' && (
                  <span className={styles.initMeta}>
                    {entry.hp}/{entry.max_hp}
                  </span>
                )}
                {dist && <span className={styles.initMeta}>{dist}</span>}
                {focus && (
                  <span
                    className={styles.initConcTag}
                    data-testid={`dnd-init-conc-${entry.id}`}
                    title={`正在专注「${focus.spell_name}」（造成伤害可迫使其进行体质专注豁免）`}
                  >
                    专注:{focus.spell_name}
                  </span>
                )}
              </span>
            );
          })}
        </div>
      )}
    </section>
  );
}
