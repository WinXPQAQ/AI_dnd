import type { SoftAdjudicationFeedback } from '../types/softAdjudication';

export function isSocialSoftRuling(feedback: SoftAdjudicationFeedback): boolean {
  const name = (feedback.spell_name ?? '').trim();
  return (
    feedback.action_kind === 'social' ||
    feedback.spell_level == null ||
    name === '交涉' ||
    name === '自由交涉'
  );
}

export function formatSoftRulingTitle(feedback: SoftAdjudicationFeedback): string {
  const rawName = (feedback.spell_name ?? '').trim();
  if (isSocialSoftRuling(feedback)) {
    return !rawName || rawName === '交涉' ? '自由交涉' : rawName;
  }
  return feedback.ruling === 'concentration_broken'
    ? `《${rawName}》专注中断`
    : `《${rawName}》`;
}
