import type { FormEvent, RefObject } from 'react';
import {
  ArrowRight,
  CalendarClock,
  Check,
  Clock,
  Compass,
  Eye,
  Feather,
  Hand,
  MessageSquare,
  Package,
  Send,
  Sparkles,
  Swords,
  Zap,
} from 'lucide-react';
import type { ReaderMeta, SuggestedAction, TurnActionInput, WorldView } from '../types';
import styles from './ActionComposer.module.css';

interface ActionComposerProps {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  draft: string;
  onDraftChange: (value: string) => void;
  onSubmit: (event?: FormEvent) => void;
  onExecuteAction: (input: TurnActionInput) => void;
  onPrefillSuggestion: (text: string) => void;
  suggestions: SuggestedAction[];
  busy: boolean;
  error: string;
  archiveChanged: boolean;
  onReloadArchive: () => void;
  onRestart: () => void;
  world: WorldView;
  reader?: ReaderMeta;
}

function suggestionIcon(kind?: SuggestedAction['kind']) {
  switch (kind) {
    case 'combat_attack':
      return <Swords size={12} />;
    case 'combat_upgrade':
      return <Sparkles size={12} />;
    case 'move':
      return <Compass size={12} />;
    case 'talk':
      return <MessageSquare size={12} />;
    case 'show':
      return <Hand size={12} />;
    case 'item':
      return <Package size={12} />;
    case 'appointment':
      return <CalendarClock size={12} />;
    case 'inspect':
    default:
      return <Eye size={12} />;
  }
}

export function ActionComposer({
  inputRef,
  draft,
  onDraftChange,
  onSubmit,
  onExecuteAction,
  onPrefillSuggestion,
  suggestions,
  busy,
  error,
  archiveChanged,
  onReloadArchive,
  onRestart,
  world,
  reader,
}: ActionComposerProps) {
  const hasBoundOptions = suggestions.some((item) => Boolean(item.actionId));
  const inCombat = Boolean(world.combat?.encounter);
  const deadlineChoice = !world.finished ? world.deadline_choice ?? null : null;

  const boundChipClass = (item: SuggestedAction) => {
    if (item.kind === 'combat_attack') {
      return `${styles.boundChip} ${styles.boundChipAttack}`;
    }
    if (item.kind === 'combat_upgrade') {
      return `${styles.boundChip} ${styles.boundChipUpgrade}`;
    }
    if (deadlineChoice && item.kind === 'appointment') {
      return `${styles.boundChip} ${styles.boundChipDeadline}`;
    }
    if (item.reachesDeadline) {
      return `${styles.boundChip} ${styles.boundChipReachesDeadline}`;
    }
    return styles.boundChip;
  };

  const boundChipTitle = (item: SuggestedAction) => {
    const mins = item.costMinutes != null && item.costMinutes > 0 ? item.costMinutes : null;
    if (mins !== null && item.reachesDeadline) {
      return `快捷直发：${item.label}（约耗时 ${mins} 分钟，此步将抵达截止时间）`;
    }
    if (mins !== null) {
      return `快捷直发：${item.label}（约耗时 ${mins} 分钟）`;
    }
    if (item.reachesDeadline) {
      return `快捷直发：${item.label}（此步将抵达截止时间）`;
    }
    return `快捷直发：${item.label}`;
  };

  return (
    <footer className={styles.composer}>
      {error && (
        <p className={styles.error} role="alert">
          {error}{' '}
          {archiveChanged && (
            <button
              type="button"
              className={styles.linkBtn}
              disabled={busy}
              onClick={onReloadArchive}
            >
              重读此局
            </button>
          )}
        </p>
      )}

      {world.finished ? (
        <div className={styles.completed}>
          <span>
            <Check size={16} />
            结局已存档
          </span>
          <button type="button" className={styles.primary} disabled={busy} onClick={onRestart}>
            {reader?.restart || '重新开始'} <ArrowRight size={16} />
          </button>
        </div>
      ) : (
        <div className={styles.composeInner}>
          {deadlineChoice && (
            <div
              className={styles.deadlineBanner}
              data-testid="deadline-choice-banner"
              role="region"
              aria-label={deadlineChoice.label}
            >
              <div className={styles.deadlineHeader}>
                <span className={styles.deadlineTitle}>
                  <Clock size={13} />
                  {deadlineChoice.label}
                </span>
                <span className={styles.deadlineTag}>时钟已冻结 · 最后抉择</span>
              </div>
              <p className={styles.deadlinePrompt}>{deadlineChoice.prompt}</p>
            </div>
          )}

          {suggestions.length > 0 && (
            <div
              className={styles.suggestionsBar}
              aria-label={
                deadlineChoice
                  ? '最终抉择行动选项'
                  : hasBoundOptions
                    ? '本回合快捷行动选项'
                    : '快捷情境建议'
              }
            >
              {suggestions.map((item, idx) =>
                item.actionId ? (
                  <button
                    key={`${item.actionId}-${idx}`}
                    type="button"
                    className={boundChipClass(item)}
                    disabled={busy || archiveChanged}
                    title={boundChipTitle(item)}
                    onClick={() =>
                      onExecuteAction({
                        action_id: item.actionId!,
                        display_text: item.label,
                      })
                    }
                  >
                    {suggestionIcon(item.kind)}
                    <span>{item.label}</span>
                    {((item.costMinutes != null && item.costMinutes > 0) ||
                      item.reachesDeadline) && (
                      <span
                        className={`${styles.costBadge} ${
                          item.reachesDeadline ? styles.costBadgeDanger : ''
                        }`}
                      >
                        {item.costMinutes != null && item.costMinutes > 0
                          ? item.reachesDeadline
                            ? `≈${item.costMinutes}分 · 触线`
                            : `≈${item.costMinutes}分`
                          : '触线'}
                      </span>
                    )}
                    <Zap size={10} className={styles.boundBolt} aria-hidden="true" />
                  </button>
                ) : (
                  <div key={`${item.label}-${idx}`} className={styles.suggestionChip}>
                    <button
                      type="button"
                      className={styles.suggestionMain}
                      disabled={busy || archiveChanged}
                      title={`填入：${item.text}`}
                      onClick={() => onPrefillSuggestion(item.text)}
                    >
                      {suggestionIcon(item.kind)}
                      <span>{item.label}</span>
                    </button>
                    <button
                      type="button"
                      className={styles.suggestionSend}
                      disabled={busy || archiveChanged}
                      aria-label={`直接执行：${item.label}`}
                      title={`直接执行：${item.text}`}
                      onClick={() => onExecuteAction({ player_text: item.text })}
                    >
                      <ArrowRight size={11} />
                    </button>
                  </div>
                ),
              )}
            </div>
          )}

          <form onSubmit={onSubmit}>
            <label htmlFor="action" className={styles.actionLabel}>
              <Feather size={14} />
              你的行动
            </label>
            <div className={styles.composeLine}>
              <textarea
                ref={inputRef}
                id="action"
                rows={2}
                value={draft}
                placeholder={
                  inCombat
                    ? '战斗进行中：点击上方攻击，或输入“攻击” / “查看属性”'
                    : deadlineChoice
                      ? '时钟已冻结：点选上方结案行动，或写下你的最终抉择…'
                      : '写下你想说的话，或要做的事…（Enter 发送，Shift+Enter 换行）'
                }
                onChange={(e) => onDraftChange(e.target.value)}
                readOnly={busy}
                onKeyDown={(e) => {
                  if (
                    e.key === 'Enter' &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing &&
                    e.nativeEvent.keyCode !== 229
                  ) {
                    e.preventDefault();
                    onSubmit();
                  }
                }}
              />
              <button
                className={styles.primary}
                type="submit"
                disabled={!draft.trim() || busy || archiveChanged}
              >
                <Send size={15} />
                行动
              </button>
            </div>
          </form>
        </div>
      )}
    </footer>
  );
}
