import { Dices } from 'lucide-react';
import type { DndRollRecord } from '../../types/dnd5e';
import styles from './DiceRollCard.module.css';

interface DiceRollCardProps {
  rolls: DndRollRecord[];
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
  if (!rolls.length) return null;

  return (
    <div className={styles.wrap} data-testid="dnd-dice-roll-list">
      {rolls.map((roll, idx) => {
        const badge = outcomeMeta(roll.outcome);
        const groupSize = roll.kept?.length;
        const twoGroups = roll.savage_attacker && groupSize > 0 && roll.rolls.length === groupSize * 2;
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

        return (
          <div
            key={`${roll.formula}-${idx}`}
            className={`${styles.card} ${badge ? styles[`tone_${badge.tone}`] : ''}`}
            data-testid="dnd-dice-roll-card"
          >
            <span className={styles.dieIcon} aria-hidden="true">
              <Dices size={14} />
            </span>
            <div className={styles.body}>
              <div className={styles.topLine}>
                {roll.label && <span className={styles.label}>{twoGroups ? '武器伤害骰' : roll.label}</span>}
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
                  <span className={styles.monkPill} data-testid="dnd-roll-weapon-mastery">
                    {roll.mastery_label
                      ? roll.mastery_label.startsWith('精通')
                        ? roll.mastery_label
                        : `精通·${roll.mastery_label}`
                      : ({
                          sap: '精通·削弱',
                          vex: '精通·扰乱',
                          slow: '精通·减速',
                          topple: '精通·绊倒',
                          graze: '精通·擦伤',
                          cleave: '精通·顺劈',
                          nick: '精通·迅击',
                        }[roll.weapon_mastery ?? ''] ?? `精通·${roll.weapon_mastery}`)}
                  </span>
                )}
                {roll.cleave && !roll.weapon_mastery && !roll.mastery_label && (
                  <span className={styles.monkPill} data-testid="dnd-roll-cleave">
                    顺劈
                  </span>
                )}
                {roll.nick && !roll.weapon_mastery && !roll.mastery_label && (
                  <span className={styles.monkPill} data-testid="dnd-roll-nick">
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
                {targetLabel && <span className={styles.target}>{targetLabel}</span>}
              </div>
              <div className={styles.diceRow}>
                <span className={styles.rolls}>
                  {twoGroups
                    ? `[${roll.rolls.slice(0, groupSize).join('+')}] 与 [${roll.rolls.slice(groupSize).join('+')}] 取高`
                    : `[${roll.rolls.join(', ')}]`}
                  {formatMod(roll.modifier)}
                </span>
                <span className={styles.eq}>=</span>
                <strong className={styles.total}>{roll.total}</strong>
                {typeof roll.cutting_words_total === 'number' && (
                  <span className={styles.bardPill}>嘲弄后 {roll.cutting_words_total}</span>
                )}
                {typeof roll.bardic_inspiration_total === 'number' && (
                  <span className={styles.bardPill}>激励后 {roll.bardic_inspiration_total}</span>
                )}
                {badge && <span className={styles.outcome}>{badge.text}</span>}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
