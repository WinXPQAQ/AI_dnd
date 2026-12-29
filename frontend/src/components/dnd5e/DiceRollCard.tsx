import { useState } from 'react';
import { ChevronDown, ChevronUp, Dices, Sparkles, XCircle } from 'lucide-react';
import type { DndRollRecord } from '../../types/dnd5e';
import { resolveWeaponMasteryMeta } from '../../utils/weaponMastery';
import styles from './DiceRollCard.module.css';

interface DiceRollCardProps {
  rolls: DndRollRecord[];
}

const LABEL_FINAL_DMG_RE = /\s*[·•]\s*([^·•]*?)→\s*实伤\s*(\d+)\s*$/;

function parseRollLabel(roll: DndRollRecord): {
  displayLabel: string;
  parsedFinalDamage?: number;
} {
  const raw = (roll.label ?? '').trim();
  if (!raw) return { displayLabel: '' };
  const match = raw.match(LABEL_FINAL_DMG_RE);
  if (!match) return { displayLabel: raw };
  const cleaned = raw.slice(0, match.index).trim();
  const parsed = Number.parseInt(match[2], 10);
  return {
    displayLabel: cleaned || raw,
    parsedFinalDamage: Number.isFinite(parsed) ? parsed : undefined,
  };
}

function formatMod(mod: number): string {
  if (mod === 0) return '';
  return mod > 0 ? `+${mod}` : `${mod}`;
}

function outcomeMeta(outcome?: string): { text: string; tone: string } | null {
  switch (outcome) {
    case 'crit':
      return { text: '大成功', tone: 'crit' };
    case 'fumble':
      return { text: '大失败', tone: 'fumble' };
    case 'hit':
      return { text: '命中', tone: 'success' };
    case 'miss':
      return { text: '未中', tone: 'failure' };
    case 'success':
      return { text: '通过', tone: 'success' };
    case 'failure':
      return { text: '失败', tone: 'failure' };
    default:
      return null;
  }
}

export function DiceRollCard({ rolls }: DiceRollCardProps) {
  const isDense = rolls.length > 5;
  const [expanded, setExpanded] = useState(false);

  if (!rolls.length) return null;

  const compactMode = isDense && !expanded;
  const hitOrPassCount = rolls.filter(
    (r) => r.outcome === 'hit' || r.outcome === 'success' || r.outcome === 'crit',
  ).length;
  const critCount = rolls.filter((r) => r.outcome === 'crit').length;
  const fumbleCount = rolls.filter((r) => r.outcome === 'fumble').length;

  return (
    <div className={styles.container} data-testid="dnd-dice-roll-list">
      {isDense && (
        <div className={styles.summaryBar} data-testid="dnd-dice-summary-bar">
          <span className={styles.summaryStats}>
            <Dices size={13} aria-hidden="true" />
            <span>本回合 {rolls.length} 次检定</span>
            {hitOrPassCount > 0 && <span className={styles.summaryGood}>命中/通过 {hitOrPassCount}</span>}
            {critCount > 0 && <span className={styles.summaryCrit}>★ 大成功 {critCount}</span>}
            {fumbleCount > 0 && <span className={styles.summaryFumble}>✕ 大失败 {fumbleCount}</span>}
          </span>
          <button
            type="button"
            className={styles.summaryToggle}
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
            data-testid="dnd-dice-expand-toggle"
          >
            {expanded ? (
              <>
                收起精简 <ChevronUp size={13} aria-hidden="true" />
              </>
            ) : (
              <>
                展开全部 {rolls.length} 骰 <ChevronDown size={13} aria-hidden="true" />
              </>
            )}
          </button>
        </div>
      )}

      <div className={`${styles.wrap} ${compactMode ? styles.wrapCompact : ''}`}>
        {rolls.map((roll, idx) => {
          const badge = outcomeMeta(roll.outcome);
          const groupSize = roll.kept?.length;
          const twoGroups =
            roll.savage_attacker && groupSize > 0 && roll.rolls.length === groupSize * 2;
          const modeTag =
            roll.mode === 'advantage'
              ? '优势'
              : roll.mode === 'disadvantage'
                ? '劣势'
                : null;
          const targetLabel =
            typeof roll.target_ac === 'number'
              ? `AC ${roll.target_ac}`
              : typeof roll.target_dc === 'number'
                ? `DC ${roll.target_dc}`
                : null;
          const masteryMeta = resolveWeaponMasteryMeta(
            roll.weapon_mastery || (roll.cleave ? 'cleave' : roll.nick ? 'nick' : undefined),
            roll.mastery_label,
          );
          const masteryToneClass = masteryMeta ? styles[`mastery_${masteryMeta.tone}`] : styles.monkPill;
          const masteryTitle = masteryMeta
            ? `武器精通·${masteryMeta.label}：${masteryMeta.shortDesc}`
            : roll.mastery_label || '武器精通';
          const { displayLabel, parsedFinalDamage } = parseRollLabel(roll);
          const effectiveFinalDamage =
            typeof roll.final_damage === 'number' ? roll.final_damage : parsedFinalDamage;
          const labelAndNote = `${roll.label || ''} ${roll.modifier_note || ''}`;
          const isImmune = Boolean(roll.immunity) || /免疫/.test(labelAndNote);
          const isResisted = !isImmune && (Boolean(roll.resistance) || /抗性|减半/.test(labelAndNote));
          const isVulnerable = !isImmune && (Boolean(roll.vulnerability) || /易伤|翻倍|加倍/.test(labelAndNote));
          const hasFinalDamageDiff =
            typeof effectiveFinalDamage === 'number' && effectiveFinalDamage !== roll.total;
          const keptDistinct =
            !twoGroups &&
            Array.isArray(roll.kept) &&
            roll.kept.length > 0 &&
            roll.kept.length < roll.rolls.length;
          const rollsBreakdown = twoGroups
            ? `[${roll.rolls.slice(0, groupSize).join('+')}] 与 [${roll.rolls.slice(groupSize).join('+')}] 取高`
            : keptDistinct
              ? `[${roll.rolls.join(', ')} → ${roll.kept.join('+')}]`
              : `[${roll.rolls.join(', ')}]`;

          if (compactMode) {
            return (
              <div
                key={`${roll.formula}-${idx}`}
                className={`${styles.compactCard} ${badge ? styles[`tone_${badge.tone}`] : ''}`}
                data-testid="dnd-dice-roll-card"
                title={`${displayLabel || roll.formula} ${rollsBreakdown}${formatMod(roll.modifier)} = ${roll.total}${hasFinalDamageDiff ? ` → 实伤 ${effectiveFinalDamage}` : ''}`}
              >
                <span className={styles.compactLabel}>
                  {twoGroups ? '武器伤害骰' : displayLabel || roll.formula}
                </span>
                {(roll.weapon_mastery || roll.mastery_label || roll.cleave || roll.nick) && (
                  <span
                    className={`${styles.masteryPill} ${masteryToneClass}`}
                    data-testid={
                      roll.weapon_mastery || roll.mastery_label
                        ? 'dnd-roll-weapon-mastery'
                        : roll.cleave
                          ? 'dnd-roll-cleave'
                          : 'dnd-roll-nick'
                    }
                    title={masteryTitle}
                  >
                    {masteryMeta ? `精通·${masteryMeta.label}` : roll.mastery_label || '精通'}
                  </span>
                )}
                {isImmune && <span className={styles.immunePill}>免疫</span>}
                {isResisted && <span className={styles.resistPill}>抗性减半</span>}
                {isVulnerable && <span className={styles.vulnPill}>易伤翻倍</span>}
                <strong className={styles.compactTotal}>
                  {hasFinalDamageDiff ? `${roll.total}→${effectiveFinalDamage}` : roll.total}
                </strong>
                {badge && (
                  <span className={`${styles.outcome} ${styles[`outcome_${badge.tone}`]}`}>
                    {badge.tone === 'crit' ? `★ ${badge.text}` : badge.tone === 'fumble' ? `✕ ${badge.text}` : badge.text}
                  </span>
                )}
              </div>
            );
          }

          return (
            <div
              key={`${roll.formula}-${idx}`}
              className={`${styles.card} ${badge ? styles[`tone_${badge.tone}`] : ''}`}
              data-testid="dnd-dice-roll-card"
            >
              <span
                className={`${styles.dieIcon} ${badge ? styles[`dieIcon_${badge.tone}`] : ''}`}
                aria-hidden="true"
              >
                {badge?.tone === 'crit' ? (
                  <Sparkles size={14} />
                ) : badge?.tone === 'fumble' ? (
                  <XCircle size={14} />
                ) : (
                  <Dices size={14} />
                )}
              </span>
              <div className={styles.body}>
                <div className={styles.topLine}>
                  {displayLabel && (
                    <span className={styles.label}>{twoGroups ? '武器伤害骰' : displayLabel}</span>
                  )}
                  <span className={styles.formula}>{roll.formula}</span>
                  {modeTag && <span className={styles.modePill}>{modeTag}</span>}
                  {roll.reckless && (
                    <span className={styles.ragePill} data-testid="dnd-roll-reckless">
                      鲁莽
                    </span>
                  )}
                  {roll.thrown && (
                    <span className={styles.thrownPill} data-testid="dnd-roll-thrown">
                      投掷
                    </span>
                  )}
                  {roll.frenzy && (
                    <span className={styles.ragePill} data-testid="dnd-roll-frenzy">
                      狂乱
                    </span>
                  )}
                  {roll.divine_smite && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-smite">
                      至圣斩
                    </span>
                  )}
                  {roll.sacred_weapon && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-sacred-weapon">
                      圣化武器
                    </span>
                  )}
                  {roll.hunters_mark && (
                    <span className={styles.rangerPill} data-testid="dnd-roll-hunters-mark">
                      猎人印记
                    </span>
                  )}
                  {roll.colossus_slayer && (
                    <span className={styles.rangerPill} data-testid="dnd-roll-colossus-slayer">
                      巨像杀手
                    </span>
                  )}
                  {roll.eldritch_blast && (
                    <span className={styles.warlockPill} data-testid="dnd-roll-eldritch-blast">
                      魔能爆
                    </span>
                  )}
                  {roll.hex && (
                    <span className={styles.warlockPill} data-testid="dnd-roll-hex">
                      脆弱诅咒
                    </span>
                  )}
                  {roll.hellish_rebuke && (
                    <span className={styles.ragePill} data-testid="dnd-roll-hellish-rebuke">
                      炼狱叱喝
                    </span>
                  )}
                  {roll.martial_arts && (
                    <span className={styles.monkPill} data-testid="dnd-roll-martial-arts">
                      武艺
                    </span>
                  )}
                  {roll.flurry_of_blows && (
                    <span className={styles.monkPill} data-testid="dnd-roll-flurry-of-blows">
                      疾风连击
                    </span>
                  )}
                  {roll.open_hand && (
                    <span className={styles.monkPill} data-testid="dnd-roll-open-hand">
                      散打技法
                    </span>
                  )}
                  {roll.deflect_attacks && (
                    <span className={styles.monkPill} data-testid="dnd-roll-deflect-attacks">
                      拨挡攻击
                    </span>
                  )}
                  {roll.deflect_redirect && (
                    <span className={styles.monkPill} data-testid="dnd-roll-deflect-redirect">
                      反制偏转
                    </span>
                  )}
                  {roll.innate_sorcery && (
                    <span className={styles.sorcererPill} data-testid="dnd-roll-innate-sorcery">
                      天生魔力
                    </span>
                  )}
                  {roll.metamagic_quickened && (
                    <span className={styles.sorcererPill} data-testid="dnd-roll-quickened">
                      瞬发
                    </span>
                  )}
                  {roll.metamagic_heightened && (
                    <span className={styles.sorcererPill} data-testid="dnd-roll-heightened">
                      极效
                    </span>
                  )}
                  {roll.burning_hands && (
                    <span className={styles.ragePill} data-testid="dnd-roll-burning-hands">
                      燃烧之手
                    </span>
                  )}
                  {roll.cutting_words && (
                    <span className={styles.bardPill} data-testid="dnd-roll-cutting-words">
                      尖刻嘲弄
                    </span>
                  )}
                  {roll.vicious_mockery && (
                    <span className={styles.bardPill} data-testid="dnd-roll-vicious-mockery">
                      恶言相加
                    </span>
                  )}
                  {roll.faerie_fire && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-faerie-fire">
                      妖火
                    </span>
                  )}
                  {roll.shatter && (
                    <span className={styles.bardPill} data-testid="dnd-roll-shatter">
                      粉碎音波
                    </span>
                  )}
                  {roll.jack_of_all_trades && (
                    <span className={styles.bardPill} data-testid="dnd-roll-jack-of-all-trades">
                      万事通
                    </span>
                  )}
                  {roll.wild_shape && (
                    <span className={styles.druidPill} data-testid="dnd-roll-wild-shape">
                      荒野形态
                    </span>
                  )}
                  {roll.lands_aid && (
                    <span className={styles.druidPill} data-testid="dnd-roll-lands-aid">
                      大地之助
                    </span>
                  )}
                  {roll.shillelagh && (
                    <span className={styles.druidPill} data-testid="dnd-roll-shillelagh">
                      橡棍术
                    </span>
                  )}
                  {roll.starry_wisp && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-starry-wisp">
                      星辰微光
                    </span>
                  )}
                  {roll.ray_of_frost && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-ray-of-frost">
                      冷冻射线
                    </span>
                  )}
                  {roll.thunderwave && (
                    <span className={styles.bardPill} data-testid="dnd-roll-thunderwave">
                      雷鸣波
                    </span>
                  )}
                  {roll.moonbeam && (
                    <span className={styles.moonbeamPill} data-testid="dnd-roll-moonbeam">
                      月华之光
                    </span>
                  )}
                  {roll.help && (
                    <span className={styles.rangerPill} data-testid="dnd-roll-help">
                      协助
                    </span>
                  )}
                  {roll.stabilize && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-stabilize">
                      稳定
                    </span>
                  )}
                  {roll.pack_tactics && (
                    <span className={styles.druidPill} data-testid="dnd-roll-pack-tactics">
                      集群战术
                    </span>
                  )}
                  {roll.bardic_inspiration && (
                    <span className={styles.bardPill} data-testid="dnd-roll-bardic-inspiration">
                      诗人激励
                    </span>
                  )}
                  {roll.concentration_save && (
                    <span className={styles.warlockPill} data-testid="dnd-roll-concentration">
                      专注豁免
                    </span>
                  )}
                  {roll.hold_person && (
                    <span className={styles.warlockPill} data-testid="dnd-roll-hold-person">
                      定身术
                    </span>
                  )}
                  {roll.spiritual_weapon && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-spiritual-weapon">
                      灵体武器
                    </span>
                  )}
                  {roll.pact_blade && (
                    <span className={styles.ragePill} data-testid="dnd-roll-pact-blade">
                      契约之刃
                    </span>
                  )}
                  {roll.brazier_ignite && (
                    <span className={styles.ragePill} data-testid="dnd-roll-brazier-ignite">
                      火盆引燃
                    </span>
                  )}
                  {roll.savage_attacker && (
                    <span className={styles.ragePill} data-testid="dnd-roll-savage-attacker">
                      凶猛攻击者
                    </span>
                  )}
                  {roll.greater_healing && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-greater-healing">
                      强效药水
                    </span>
                  )}
                  {roll.cloak_of_protection && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-cloak-of-protection">
                      防护斗篷 +1
                    </span>
                  )}
                  {roll.stone_of_good_luck && (
                    <span className={styles.rangerPill} data-testid="dnd-roll-stone-of-good-luck">
                      幸运石 +1
                    </span>
                  )}
                  {roll.alert_feat && (
                    <span className={styles.modePill} data-testid="dnd-roll-alert">
                      警觉 +PB
                    </span>
                  )}
                  {roll.fireball && (
                    <span className={styles.ragePill} data-testid="dnd-roll-fireball">
                      火球术
                    </span>
                  )}
                  {roll.dispel_magic && (
                    <span className={styles.warlockPill} data-testid="dnd-roll-dispel-magic">
                      解除魔法
                    </span>
                  )}
                  {roll.stunning_strike && (
                    <span className={styles.monkPill} data-testid="dnd-roll-stunning-strike">
                      震慑击
                    </span>
                  )}
                  {roll.uncanny_dodge && (
                    <span className={styles.modePill} data-testid="dnd-roll-uncanny-dodge">
                      直觉闪避
                    </span>
                  )}
                  {roll.sear_undead && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-sear-undead">
                      灼烧不死
                    </span>
                  )}
                  {roll.magical_weapon && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-magical-weapon">
                      魔法 +1
                    </span>
                  )}
                  {roll.counterspell && (
                    <span className={styles.warlockPill} data-testid="dnd-roll-counterspell">
                      反制法术
                    </span>
                  )}
                  {roll.spirit_guardians && (
                    <span className={styles.radiantPill} data-testid="dnd-roll-spirit-guardians">
                      灵体守卫
                    </span>
                  )}
                  {roll.life_drain && (
                    <span className={styles.ragePill} data-testid="dnd-roll-life-drain">
                      生命汲取
                    </span>
                  )}
                  {roll.ghoul_paralysis && (
                    <span className={styles.ragePill} data-testid="dnd-roll-ghoul-paralysis">
                      食尸鬼麻痹
                    </span>
                  )}
                  {roll.hypnotic_pattern && (
                    <span className={styles.bardPill} data-testid="dnd-roll-hypnotic-pattern">
                      催眠图纹
                    </span>
                  )}
                  {roll.haste && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-haste">
                      加速术
                    </span>
                  )}
                  {roll.cunning_strike && (
                    <span className={styles.monkPill} data-testid="dnd-roll-cunning-strike">
                      诡诈打击
                    </span>
                  )}
                  {roll.ring_of_protection && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-ring-of-protection">
                      守护戒指 +1
                    </span>
                  )}
                  {roll.lightning_bolt && (
                    <span className={styles.faeriePill} data-testid="dnd-roll-lightning-bolt">
                      闪电束
                    </span>
                  )}
                  {roll.spike_growth && (
                    <span className={styles.rangerPill} data-testid="dnd-roll-spike-growth">
                      荆棘丛生
                    </span>
                  )}
                  {roll.wand_of_magic_missiles && (
                    <span className={styles.sorcererPill} data-testid="dnd-roll-wand-missiles">
                      飞弹魔杖
                    </span>
                  )}
                  {(roll.weapon_mastery || roll.mastery_label) && (
                    <span
                      className={`${styles.masteryPill} ${masteryToneClass}`}
                      data-testid="dnd-roll-weapon-mastery"
                      title={masteryTitle}
                    >
                      {roll.mastery_label
                        ? roll.mastery_label.startsWith('精通')
                          ? roll.mastery_label
                          : `精通·${roll.mastery_label}`
                        : masteryMeta
                          ? `精通·${masteryMeta.label}`
                          : `精通·${roll.weapon_mastery}`}
                    </span>
                  )}
                  {roll.cleave && !roll.weapon_mastery && !roll.mastery_label && (
                    <span
                      className={`${styles.masteryPill} ${styles.mastery_cleave}`}
                      data-testid="dnd-roll-cleave"
                      title={masteryTitle}
                    >
                      顺劈
                    </span>
                  )}
                  {roll.nick && !roll.weapon_mastery && !roll.mastery_label && (
                    <span
                      className={`${styles.masteryPill} ${styles.mastery_nick}`}
                      data-testid="dnd-roll-nick"
                      title={masteryTitle}
                    >
                      迅击
                    </span>
                  )}
                  {roll.light_offhand && (
                    <span className={styles.modePill} data-testid="dnd-roll-light-offhand">
                      轻型副手
                    </span>
                  )}
                  {roll.danger_sense && (
                    <span className={styles.modePill} data-testid="dnd-roll-danger-sense">
                      危险感知
                    </span>
                  )}
                  {typeof roll.cover_bonus === 'number' && roll.cover_bonus > 0 && (
                    <span className={styles.coverPill} data-testid="dnd-roll-cover-bonus">
                      掩护 +{roll.cover_bonus}
                    </span>
                  )}
                  {isImmune && (
                    <span className={styles.immunePill} data-testid="dnd-roll-immunity">
                      伤害免疫
                    </span>
                  )}
                  {isResisted && (
                    <span className={styles.resistPill} data-testid="dnd-roll-resistance">
                      抗性减半
                    </span>
                  )}
                  {isVulnerable && (
                    <span className={styles.vulnPill} data-testid="dnd-roll-vulnerability">
                      易伤翻倍
                    </span>
                  )}
                  {roll.modifier_note && !isImmune && !isResisted && !isVulnerable && (
                    <span className={styles.notePill} data-testid="dnd-roll-modifier-note">
                      {roll.modifier_note}
                    </span>
                  )}
                  {targetLabel && <span className={styles.target}>{targetLabel}</span>}
                </div>
                <div className={styles.diceRow}>
                  <span className={styles.rolls}>
                    {rollsBreakdown}
                    {formatMod(roll.modifier)}
                  </span>
                  <span className={styles.eq}>=</span>
                  <strong className={`${styles.total} ${badge ? styles[`total_${badge.tone}`] : ''}`}>
                    {roll.total}
                  </strong>
                  {hasFinalDamageDiff && (
                    <span className={styles.finalDamage} data-testid="dnd-roll-final-damage">
                      → 实伤 {effectiveFinalDamage}
                    </span>
                  )}
                  {typeof roll.cutting_words_total === 'number' && (
                    <span className={styles.bardPill}>嘲弄后 {roll.cutting_words_total}</span>
                  )}
                  {typeof roll.bardic_inspiration_total === 'number' && (
                    <span className={styles.bardPill}>激励后 {roll.bardic_inspiration_total}</span>
                  )}
                  {badge && (
                    <span className={`${styles.outcome} ${styles[`outcome_${badge.tone}`]}`}>
                      {badge.tone === 'crit'
                        ? `★ ${badge.text}`
                        : badge.tone === 'fumble'
                          ? `✕ ${badge.text}`
                          : badge.text}
                    </span>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
