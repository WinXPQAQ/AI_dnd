import { useState } from 'react';
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Heart,
  Shield,
  Sparkles,
  Sword,
  Swords,
} from 'lucide-react';
import type { ActionOption, CombatState, TurnActionInput } from '../types';
import { estimateCombatOutcome } from '../utils/combatForecast';
import styles from './CombatPanel.module.css';

interface CombatPanelProps {
  combat: CombatState;
  actionOptions: ActionOption[];
  interactive: boolean;
  finished: boolean;
  onExecuteAction: (input: TurnActionInput) => void;
}

const UPGRADE_SPECS = [
  {
    stat: 'attack',
    defaultLabel: '攻 +1',
    feeling: '刀柄在手心里沉了一点',
    fallbackText: '加攻击',
  },
  {
    stat: 'defense',
    defaultLabel: '守 +1',
    feeling: '护臂绑带又紧了一扣',
    fallbackText: '加防御',
  },
  {
    stat: 'hp',
    defaultLabel: '生命 +4',
    feeling: '冷没那么往骨头里钻了',
    fallbackText: '加生命',
  },
] as const;

function upgradeIcon(stat: (typeof UPGRADE_SPECS)[number]['stat']) {
  switch (stat) {
    case 'attack':
      return <Sword size={13} />;
    case 'defense':
      return <Shield size={13} />;
    case 'hp':
      return <Heart size={13} />;
  }
}

export function CombatPanel({
  combat,
  actionOptions,
  interactive,
  finished,
  onExecuteAction,
}: CombatPanelProps) {
  const [expandedMap, setExpandedMap] = useState<Record<string, boolean>>({});
  const [lastHeroHp, setLastHeroHp] = useState(combat.hp);
  const [heroHpDelta, setHeroHpDelta] = useState<{ delta: number; seq: number } | null>(null);

  if (combat.hp !== lastHeroHp) {
    const delta = combat.hp - lastHeroHp;
    setLastHeroHp(combat.hp);
    setHeroHpDelta((prev) => ({ delta, seq: (prev?.seq ?? 0) + 1 }));
  }

  const toggleDetails = (enemyId: string) => {
    setExpandedMap((prev) => ({ ...prev, [enemyId]: !prev[enemyId] }));
  };

  const hpRatio = combat.max_hp > 0 ? Math.max(0, Math.min(1, combat.hp / combat.max_hp)) : 0;
  const hpToneClass =
    hpRatio <= 0.3
      ? styles.hpFillCritical
      : hpRatio <= 0.55
        ? styles.hpFillCaution
        : styles.hpFillHealthy;

  const xpPercent =
    combat.next_level_xp === null
      ? 100
      : combat.next_level_xp > 0
        ? Math.max(0, Math.min(100, (combat.xp / combat.next_level_xp) * 100))
        : 0;

  const showUpgradeCard = combat.unspent_points > 0 && !combat.encounter && !finished;
  const enemies = combat.encounter ? [combat.encounter] : combat.available_encounters;

  const findUpgradeOption = (stat: string) =>
    actionOptions.find((opt) => opt.kind === 'combat_upgrade' && opt.target_id === stat);

  const findAttackOption = (enemyId: string) =>
    actionOptions.find((opt) => opt.kind === 'combat_attack' && opt.target_id === enemyId);

  return (
    <section className={styles.combatSection} aria-label="旅人状态与胜算">
      {/* 1. Adventurer Status Card — Chinese labels + serif numerals */}
      <div className={styles.heroCard} data-testid="combat-hero-card">
        <div className={styles.cardHead}>
          <h3 className={styles.cardTitle}>
            <Shield size={13} />
            旅人状态
          </h3>
          <span className={styles.levelSeal} aria-label={`第 ${combat.level} 阶`}>
            第 {combat.level} 阶
          </span>
        </div>

        <div className={styles.meterGroup}>
          <div className={styles.meterRow}>
            <div className={styles.meterLabels}>
              <span className={styles.meterName}>
                <Heart size={11} />
                生命
              </span>
              <span className={styles.meterValueWrap}>
                {heroHpDelta && heroHpDelta.delta !== 0 && (
                  <span
                    key={heroHpDelta.seq}
                    className={`${styles.damageDelta} ${
                      heroHpDelta.delta < 0 ? styles.damageDeltaLoss : styles.damageDeltaGain
                    }`}
                  >
                    {heroHpDelta.delta > 0 ? `+${heroHpDelta.delta}` : `−${Math.abs(heroHpDelta.delta)}`}
                  </span>
                )}
                <span className={styles.meterValue}>
                  {combat.hp}/{combat.max_hp}
                </span>
              </span>
            </div>
            <div
              className={styles.meterTrack}
              role="progressbar"
              aria-label="生命"
              aria-valuenow={combat.hp}
              aria-valuemin={0}
              aria-valuemax={combat.max_hp}
            >
              <div
                className={`${styles.meterFill} ${hpToneClass}`}
                style={{ width: `${Math.round(hpRatio * 100)}%` }}
              />
            </div>
          </div>

          <div className={styles.meterRow}>
            <div className={styles.meterLabels}>
              <span className={styles.meterName}>
                <Sparkles size={11} />
                历练
              </span>
              <span className={styles.meterValue}>
                {combat.xp}/{combat.next_level_xp ?? '满'}
              </span>
            </div>
            <div
              className={styles.meterTrack}
              role="progressbar"
              aria-label="历练"
              aria-valuenow={combat.xp}
              aria-valuemin={0}
              aria-valuemax={combat.next_level_xp ?? Math.max(1, combat.xp)}
            >
              <div
                className={`${styles.meterFill} ${styles.xpFill}`}
                style={{ width: `${Math.round(xpPercent)}%` }}
              />
            </div>
          </div>
        </div>

        <div className={styles.statGrid}>
          <div className={styles.statCell}>
            <span className={styles.statLabel}>
              <Sword size={12} />
              <span>攻</span>
            </span>
            <strong className={styles.statNumber}>{combat.attack}</strong>
          </div>
          <div className={styles.statCell}>
            <span className={styles.statLabel}>
              <Shield size={12} />
              <span>守</span>
            </span>
            <strong className={styles.statNumber}>{combat.defense}</strong>
          </div>
        </div>
      </div>

      {/* 2. Level-Up Allocation Card with bodily feeling descriptions (§8.2 / §9.3) */}
      {showUpgradeCard && (
        <div className={styles.upgradeCard} data-testid="combat-upgrade-card">
          <div className={styles.upgradeHead}>
            <Sparkles size={13} />
            <span>可调息强化（余 {combat.unspent_points} 点）</span>
          </div>
          <div className={styles.upgradeGrid}>
            {UPGRADE_SPECS.map((spec) => {
              const opt = findUpgradeOption(spec.stat);
              const label = opt?.label || spec.defaultLabel;
              return (
                <button
                  key={spec.stat}
                  type="button"
                  className={styles.upgradeBtn}
                  disabled={!interactive}
                  title={`分配升级点数：${label}`}
                  onClick={() =>
                    opt
                      ? onExecuteAction({ action_id: opt.id, display_text: opt.label })
                      : onExecuteAction({ player_text: spec.fallbackText })
                  }
                >
                  <span className={styles.upgradeBtnHead}>
                    {upgradeIcon(spec.stat)}
                    <span>{label}</span>
                  </span>
                  <span className={styles.upgradeFeeling}>{spec.feeling}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 3. Encounter / Active Combat Cards */}
      {enemies.length > 0 && (
        <div className={styles.encounterBlock} data-testid="combat-encounters">
          <div className={styles.subHeader}>
            <h3 className={styles.cardTitle}>
              <Swords size={13} />
              {combat.encounter ? '正在交手' : '眼前对手'}
            </h3>
            <span className={styles.subHint}>胜算</span>
          </div>

          <div className={styles.enemyList}>
            {enemies.map((enemy) => {
              const isEngaged = combat.encounter?.id === enemy.id;
              const est = estimateCombatOutcome(combat, enemy);
              const enemyHpPercent =
                enemy.max_hp > 0 ? Math.max(0, Math.min(100, (enemy.hp / enemy.max_hp) * 100)) : 0;
              const attackOpt = findAttackOption(enemy.id);
              const detailsOpen = Boolean(expandedMap[enemy.id]);

              const stanceClass =
                est.stance.level === 'perilous'
                  ? styles.stancePerilous
                  : est.stance.level === 'advantage'
                    ? styles.stanceAdvantage
                    : styles.stanceEven;

              return (
                <div
                  key={enemy.id}
                  className={`${styles.enemyCard} ${isEngaged ? styles.enemyCardEngaged : ''}`}
                  data-testid={`combat-enemy-${enemy.id}`}
                >
                  <div className={styles.enemyHead}>
                    <span className={styles.enemyName}>{enemy.name}</span>
                    {isEngaged ? (
                      <span className={styles.engagedBadge}>交战中</span>
                    ) : (
                      <span className={styles.readyBadge}>在场</span>
                    )}
                  </div>

                  <div className={styles.enemyMeter}>
                    <div className={styles.meterLabels}>
                      <span className={styles.enemyHpLabel}>生命</span>
                      <span className={styles.meterValue}>
                        {enemy.hp}/{enemy.max_hp}
                      </span>
                    </div>
                    <div className={styles.meterTrack}>
                      <div
                        className={`${styles.meterFill} ${styles.enemyHpFill}`}
                        style={{ width: `${Math.round(enemyHpPercent)}%` }}
                      />
                    </div>
                  </div>

                  {/* Intuitive Stance Row + Collapsible Exact Forecast Toggle */}
                  <div className={styles.stanceRow}>
                    <div className={`${styles.stanceSeal} ${stanceClass}`}>
                      {est.stance.level === 'perilous' && <AlertTriangle size={12} />}
                      <span className={styles.stanceLabel}>{est.stance.label}</span>
                      {est.stance.level === 'perilous' && (
                        <span className={styles.stanceAdvice}>{est.stance.advice}</span>
                      )}
                    </div>
                    <button
                      type="button"
                      className={styles.detailsToggle}
                      aria-expanded={detailsOpen}
                      onClick={() => toggleDetails(enemy.id)}
                    >
                      <span>推演</span>
                      {detailsOpen ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                    </button>
                  </div>

                  {/* Expandable Exact Numeric Breakdown */}
                  {detailsOpen && (
                    <div
                      className={styles.detailsBox}
                      data-testid={`combat-details-${enemy.id}`}
                    >
                      <div className={styles.enemyStatsRow}>
                        <span>
                          攻 <strong>{enemy.attack}</strong>
                        </span>
                        <span className={styles.dotSep} aria-hidden="true">
                          ·
                        </span>
                        <span>
                          守 <strong>{enemy.defense}</strong>
                        </span>
                        <span className={styles.exchangeHint}>
                          我伤 {est.playerDmg} / 敌伤 {est.enemyDmg}
                        </span>
                      </div>

                      <div
                        className={`${styles.forecastSeal} ${
                          est.willLose
                            ? styles.forecastDanger
                            : est.estimatedLoss > 0 && est.estimatedLoss >= combat.hp * 0.65
                              ? styles.forecastHeavy
                              : styles.forecastSafe
                        }`}
                      >
                        {est.willLose ? (
                          <>
                            <AlertTriangle size={12} />
                            <span>预计落败（先调息强化或寻路绕行）</span>
                          </>
                        ) : (
                          <>
                            <Swords size={12} />
                            <span>
                              预计损血 {est.estimatedLoss}（{est.hitsToKill} 回合胜）
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  )}

                  {!finished && (
                    <button
                      type="button"
                      className={`${styles.attackBtn} ${isEngaged ? styles.attackBtnEngaged : ''}`}
                      disabled={!interactive}
                      title={attackOpt ? attackOpt.label : `攻击${enemy.name}`}
                      onClick={() =>
                        attackOpt
                          ? onExecuteAction({
                              action_id: attackOpt.id,
                              display_text: attackOpt.label,
                            })
                          : onExecuteAction({ player_text: `攻击${enemy.name}` })
                      }
                    >
                      <Swords size={13} />
                      <span>{isEngaged ? `继续迎战 ${enemy.name}` : `迎战 ${enemy.name}`}</span>
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
