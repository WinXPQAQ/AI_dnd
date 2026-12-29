import {
  ArrowRight,
  CheckCircle2,
  Flame,
  Handshake,
  ShieldOff,
  Sparkles,
  Unlink,
} from 'lucide-react';
import type { SoftAdjudicationFeedback, SoftFollowUpHint } from '../../types/softAdjudication';
import { formatSoftRulingTitle, isSocialSoftRuling } from '../../utils/softRulingFormat';
import styles from './SoftRulingCard.module.css';

interface SoftRulingCardProps {
  feedback: SoftAdjudicationFeedback;
  onSelectFollowUp?: (hint: SoftFollowUpHint) => void;
  followUpDone?: boolean;
}

function rulingMeta(ruling: SoftAdjudicationFeedback['ruling'], isSocial: boolean) {
  if (isSocial) {
    switch (ruling) {
      case 'accept':
        return { badge: '周旋见效', icon: <Handshake size={13} aria-hidden="true" /> };
      case 'partial':
        return { badge: '势头渐起', icon: <Flame size={13} aria-hidden="true" /> };
      case 'bounded_refusal':
        return { badge: '未能奏效', icon: <Unlink size={13} aria-hidden="true" /> };
      case 'concentration_broken':
        return { badge: '态势中断', icon: <Flame size={13} aria-hidden="true" /> };
      case 'resisted':
        return { badge: '未能奏效', icon: <ShieldOff size={13} aria-hidden="true" /> };
    }
  }
  switch (ruling) {
    case 'accept':
      return { badge: '法术奏效', icon: <Sparkles size={13} aria-hidden="true" /> };
    case 'partial':
      return { badge: '险中见效', icon: <Flame size={13} aria-hidden="true" /> };
    case 'bounded_refusal':
      return { badge: '法术丝线崩断', icon: <Unlink size={13} aria-hidden="true" /> };
    case 'concentration_broken':
      return { badge: '专注中断 · 联动清场', icon: <Flame size={13} aria-hidden="true" /> };
    case 'resisted':
      return { badge: '目标抵御 / 免疫', icon: <ShieldOff size={13} aria-hidden="true" /> };
  }
}

export function SoftRulingCard({
  feedback,
  onSelectFollowUp,
  followUpDone = false,
}: SoftRulingCardProps) {
  const isSocial = isSocialSoftRuling(feedback);
  const meta = rulingMeta(feedback.ruling, isSocial);
  const levelLabel = isSocial
    ? '开放行动'
    : feedback.spell_level === 0
      ? '戏法'
      : `${feedback.spell_level} 环法术`;
  const headingTitle = formatSoftRulingTitle(feedback);
  const intentPrefix = isSocial ? '行动意图' : '施法意图';

  return (
    <article
      className={`${styles.card} ${styles[`outcome_${feedback.ruling}`]}`}
      data-testid="dnd-soft-ruling-card"
      data-ruling={feedback.ruling}
      data-action-kind={isSocial ? 'social' : 'spell'}
    >
      <header className={styles.head}>
        <div className={styles.spellTitle}>
          <strong className={styles.spellName}>{headingTitle}</strong>
          <span
            className={`${styles.spellLevel} ${isSocial ? styles.socialActionTag : ''}`}
          >
            {levelLabel}
          </span>
        </div>
        <span className={`${styles.rulingBadge} ${styles[`badge_${feedback.ruling}`]}`}>
          {meta.icon}
          {meta.badge}
        </span>
      </header>

      <p className={styles.intentLine}>
        <span className={styles.intentPrefix}>{intentPrefix}</span>
        <span>「{feedback.player_intent}」</span>
      </p>

      <p className={styles.narrative}>{feedback.narrative_result}</p>

      {feedback.bound_tag && (
        <div className={styles.boundTagStrip} data-testid="soft-ruling-bound-tag">
          <span className={styles.boundTagPrefix}>新增态势</span>
          <span className={`${styles.boundTagPill} ${styles[`tag_${feedback.bound_tag.kind}`]}`}>
            {feedback.bound_tag.concentration && <span aria-hidden="true">★</span>}
            <span>{feedback.bound_tag.label}</span>
            {feedback.bound_tag.remaining_label && (
              <span className={styles.boundTagRemain}>{feedback.bound_tag.remaining_label}</span>
            )}
          </span>
        </div>
      )}

      {feedback.follow_up_hint && (
        <div className={styles.followUpRow}>
          <button
            type="button"
            className={`${styles.followUpBtn} ${followUpDone ? styles.followUpBtnDone : ''}`}
            disabled={!onSelectFollowUp || followUpDone}
            onClick={() => onSelectFollowUp?.(feedback.follow_up_hint!)}
            data-testid="soft-ruling-followup-btn"
          >
            <span>{followUpDone ? `已衔接：${feedback.follow_up_hint.label}` : feedback.follow_up_hint.label}</span>
            {!followUpDone && <ArrowRight size={14} aria-hidden="true" />}
          </button>
        </div>
      )}

      <footer className={styles.settlement}>
        <span className={styles.costSummary}>{feedback.cost_summary}</span>
        {feedback.save_summary && (
          <span className={styles.saveSummary}>{feedback.save_summary}</span>
        )}
        {feedback.state_cleanup_note && (
          <span className={styles.cleanupNote} data-testid="soft-ruling-cleanup-note">
            <CheckCircle2 size={13} aria-hidden="true" />
            <span>{feedback.state_cleanup_note}</span>
          </span>
        )}
      </footer>
    </article>
  );
}
