import type { FormEvent, RefObject } from 'react';
import {
  ArrowRight,
  CalendarClock,
  Check,
  Compass,
  Eye,
  Feather,
  MessageSquare,
  Package,
  Send,
} from 'lucide-react';
import type { ReaderMeta, SuggestedAction, WorldView } from '../types';
import styles from './ActionComposer.module.css';

interface ActionComposerProps {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  draft: string;
  onDraftChange: (value: string) => void;
  onSubmit: (event?: FormEvent) => void;
  onExecuteSuggestion: (text: string) => void;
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
    case 'move':
      return <Compass size={12} />;
    case 'talk':
      return <MessageSquare size={12} />;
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
  onExecuteSuggestion,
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
          {suggestions.length > 0 && (
            <div className={styles.suggestionsBar} aria-label="快捷情境建议">
              {suggestions.map((item, idx) => (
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
                    onClick={() => onExecuteSuggestion(item.text)}
                  >
                    <ArrowRight size={11} />
                  </button>
                </div>
              ))}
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
                placeholder="写下你想说的话，或要做的事…（Enter 发送，Shift+Enter 换行）"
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
