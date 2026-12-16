import { ShieldAlert } from 'lucide-react';
import type { DndPendingOption, DndPendingWindow } from '../../types/dnd5e';
import styles from './PendingReactionBanner.module.css';

interface PendingReactionBannerProps {
  pending: DndPendingWindow;
  busy: boolean;
  onSelectOption: (option: DndPendingOption) => void;
}

// Keep the damage type and cost together when a phone needs two rows.
function optionLabel({ command_kind, label }: DndPendingOption) {
  const start = label.indexOf('（');
  if (command_kind !== 'deflect_redirect' || start < 0) return label;
  return <>{label.slice(0, start)}<span className={styles.detail}>{label.slice(start)}</span></>;
}

export function PendingReactionBanner({
  pending,
  busy,
  onSelectOption,
}: PendingReactionBannerProps) {
  return (
    <section
      className={styles.banner}
      role="region"
      aria-label="反应裁决窗口"
      data-testid="dnd-pending-reaction-banner"
      data-multi-redirect={
        pending.options.filter((option) => option.command_kind === 'deflect_redirect').length > 2 || undefined
      }
    >
      <div className={styles.head}>
        <span className={styles.badge}>
          <ShieldAlert size={14} aria-hidden="true" />
          {pending.options.some((o) => o.command_kind === 'counterspell')
            ? '反制法术 · COUNTERSPELL'
            : pending.options.some((o) => o.command_kind === 'cunning_strike')
              ? '诡诈打击 · CUNNING STRIKE'
              : pending.options.some((o) => o.command_kind === 'alert_initiative_swap')
              ? '警觉先攻交换 · ALERT'
              : pending.options.some((o) => o.command_kind === 'stunning_strike')
                ? '震慑击 · STUNNING STRIKE'
                : pending.options.some((o) => o.command_kind === 'uncanny_dodge')
                  ? '直觉闪避 · UNCANNY DODGE'
                  : pending.options.some((o) => o.command_kind.startsWith('cutting_words'))
                    ? '尖刻嘲弄 · CUTTING WORDS'
                    : pending.kind === 'reaction'
                      ? '反应窗口 · REACTION'
                      : pending.options.some((o) => o.command_kind === 'divine_smite')
                        ? '至圣斩决策 · DIVINE SMITE'
                        : '待决选择'}
        </span>
        <span className={styles.hint}>请先结清本窗口再继续其他行动</span>
      </div>
      <p className={styles.prompt}>{pending.prompt}</p>
      <div className={styles.actions}>
        {pending.options.map((opt) => (
          <button
            key={opt.option_id}
            type="button"
            className={styles.optionBtn}
            disabled={busy}
            onClick={() => onSelectOption(opt)}
            data-testid={`dnd-pending-opt-${opt.option_id}`}
          >
            {optionLabel(opt)}
          </button>
        ))}
      </div>
    </section>
  );
}
