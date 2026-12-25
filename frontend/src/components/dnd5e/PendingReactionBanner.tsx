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
  return (
    <>
      {label.slice(0, start)}
      <span className={styles.detail}>{label.slice(start)}</span>
    </>
  );
}

function resolveReactionPresentation(pending: DndPendingWindow): {
  title: string;
  tone: string;
} {
  const opts = pending.options;
  if (opts.some((o) => o.command_kind === 'counterspell')) {
    return { title: '反制法术', tone: 'arcane' };
  }
  if (opts.some((o) => o.command_kind === 'cleave')) {
    return { title: '武器顺劈', tone: 'cleave' };
  }
  if (opts.some((o) => o.command_kind === 'cunning_strike')) {
    return { title: '诡诈打击', tone: 'stealth' };
  }
  if (opts.some((o) => o.command_kind === 'alert_initiative_swap')) {
    return { title: '警觉 · 先攻交换', tone: 'alert' };
  }
  if (opts.some((o) => o.command_kind === 'stunning_strike')) {
    return { title: '震慑击', tone: 'ki' };
  }
  if (opts.some((o) => o.command_kind === 'uncanny_dodge')) {
    return { title: '直觉闪避', tone: 'frost' };
  }
  if (opts.some((o) => o.command_kind.startsWith('cutting_words'))) {
    return { title: '尖刻嘲弄', tone: 'bard' };
  }
  if (opts.some((o) => o.command_kind === 'divine_smite')) {
    return { title: '至圣斩', tone: 'radiant' };
  }
  if (pending.kind === 'reaction') {
    return { title: '反应窗口', tone: 'reaction' };
  }
  return { title: '待决选择', tone: 'decision' };
}

export function PendingReactionBanner({
  pending,
  busy,
  onSelectOption,
}: PendingReactionBannerProps) {
  // Only display the destinations that were issued with this window.
  const isWithdrawal = (opt: DndPendingOption) =>
    opt.command_kind === 'cunning_strike' && opt.option_id.startsWith('cunning_strike_withdraw:');
  const withdrawals = pending.options.filter(isWithdrawal);
  const { title, tone } = resolveReactionPresentation(pending);

  const button = (opt: DndPendingOption) => (
    <button
      key={opt.option_id}
      type="button"
      className={styles.optionBtn}
      disabled={busy}
      onClick={() => onSelectOption(opt)}
      data-testid={`dnd-pending-opt-${opt.option_id}`}
      aria-label={isWithdrawal(opt) ? opt.label : undefined}
    >
      {isWithdrawal(opt) ? opt.label.replace(/^撤退至（(.*)）（少掷 1d6）$/, '$1') : optionLabel(opt)}
    </button>
  );

  return (
    <section
      className={styles.banner}
      role="region"
      aria-label="反应裁决窗口"
      data-testid="dnd-pending-reaction-banner"
      data-reaction-tone={tone}
      data-multi-redirect={
        pending.options.filter((option) => option.command_kind === 'deflect_redirect').length > 2 || undefined
      }
    >
      <div className={styles.head}>
        <span className={styles.badge}>
          <ShieldAlert size={14} aria-hidden="true" />
          {title}
        </span>
        <span className={styles.hint}>请先结清本窗口再继续其他行动</span>
      </div>
      <p className={styles.prompt}>{pending.prompt}</p>
      <div className={styles.actions}>
        {pending.options.filter((opt) => !isWithdrawal(opt)).map(button)}
      </div>
      {withdrawals.length > 0 && (
        <>
          <p className={styles.withdrawTitle}>撤退至下列一格（少掷 1d6） · {withdrawals.length} 个落点</p>
          <div
            key={pending.pending_id}
            className={styles.destinations}
            role="group"
            aria-label="撤退落点"
            data-testid="dnd-withdraw-destinations"
          >
            {withdrawals.map(button)}
          </div>
        </>
      )}
    </section>
  );
}
