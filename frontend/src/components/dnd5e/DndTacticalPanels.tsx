import {
  AlertTriangle,
  CheckCircle2,
  Compass,
  Heart,
  Music,
  Shield,
  Users,
} from 'lucide-react';
import type { Dnd5eView } from '../../types/dnd5e';
import styles from './DndTacticalPanels.module.css';

const STANCE_OPTIONS = [
  { id: 'balanced', label: '均衡', command: '战友切换均衡姿态', title: '均衡协同：优先救援，兼顾协助、援护与输出' },
  { id: 'guard', label: '护卫', command: '战友切换护卫姿态', title: '贴身护卫：优先救援，随后靠拢主角并协助干扰' },
  { id: 'aggressive', label: '进攻', command: '战友切换进攻姿态', title: '主动进攻：优先救援，随后集火合法可见敌方' },
] as const;

interface DndObjectivePanelProps {
  dnd: Dnd5eView;
  layout?: 'hud' | 'sidebar';
  collapsedOnCompact?: boolean;
}

export function DndObjectivePanel({
  dnd,
  layout = 'hud',
  collapsedOnCompact = false,
}: DndObjectivePanelProps) {
  const { objective } = dnd;
  if (!objective) return null;
  const defeated = objective.kind === 'defeat' || dnd.encounter_outcome === 'defeat';

  return (
    <div
      className={`${styles.objectiveRow} ${
        layout === 'sidebar' ? styles.objectiveSidebar : ''
      } ${collapsedOnCompact ? styles.compactCollapsed : ''}`}
      data-status={objective.kind === 'defeat' ? 'failed' : objective.status}
      data-testid="dnd-objective-bar"
      aria-label="当前冒险目标"
      title={objective.label}
    >
      {objective.status === 'completed' ? (
        <CheckCircle2 size={13} className={styles.objectiveIconDone} aria-hidden="true" />
      ) : (
        <Compass size={13} className={styles.objectiveIcon} aria-hidden="true" />
      )}
      <div className={styles.objectiveBody}>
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
    </div>
  );
}

interface DndCompanionPanelProps {
  dnd: Dnd5eView;
  busy?: boolean;
  layout?: 'hud' | 'sidebar';
  collapsedOnCompact?: boolean;
  onPrefillCommand?: (text: string) => void;
}

export function DndCompanionPanel({
  dnd,
  busy = false,
  layout = 'hud',
  collapsedOnCompact = false,
  onPrefillCommand,
}: DndCompanionPanelProps) {
  const comp = dnd.companion;
  if (!comp) return null;

  const { actor, objective } = dnd;
  const defeated = objective?.kind === 'defeat' || dnd.encounter_outcome === 'defeat';
  const companionHpPct =
    typeof comp.hp === 'number' && typeof comp.max_hp === 'number' && comp.max_hp > 0
      ? Math.max(0, Math.min(100, (comp.hp / comp.max_hp) * 100))
      : 0;
  const companionLowHp =
    typeof comp.hp === 'number' &&
    typeof comp.max_hp === 'number' &&
    comp.hp > 0 &&
    comp.hp / Math.max(1, comp.max_hp) <= 0.4;
  const companionDown = Boolean(typeof comp.hp === 'number' && comp.hp <= 0 && !comp.dead);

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
      className={`${styles.companionRow} ${
        layout === 'sidebar' ? styles.companionSidebar : ''
      } ${companionDown ? styles.companionRowDanger : ''} ${
        collapsedOnCompact ? styles.compactCollapsed : ''
      }`}
      data-testid="dnd-companion-bar"
      aria-label="同行战友状态"
    >
      <div className={styles.companionPrimary}>
        <div className={styles.companionLead}>
          <span className={styles.companionWho}>
            <Users size={12} aria-hidden="true" />
            <strong>{comp.name}</strong>
            <span className={styles.companionRole}>{comp.role_label || comp.class_name}</span>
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
                  className={companionDown ? styles.companionDownBadge : styles.companionHpWrap}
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
                    className={styles.actionBtn}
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
                  className={styles.actionBtn}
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
}
