import { BookMarked, ChevronRight } from 'lucide-react';
import type { ArchiveInfo } from '../types';
import { cleanArchiveName } from '../utils/storyPresentation';
import styles from './ArchivesList.module.css';

interface ArchivesListProps {
  items: ArchiveInfo[];
  loading: boolean;
  error: string;
  currentId?: string | null;
  storyTitleById?: Record<string, string>;
  busy: boolean;
  open: (id: string, storyId?: string) => void;
  refresh: () => void;
}

export function ArchivesList({
  items,
  loading,
  error,
  currentId,
  storyTitleById,
  busy,
  open,
  refresh,
}: ArchivesListProps) {
  if (loading && !items.length) return <p className={styles.quiet}>正在读取存档…</p>;
  if (error) {
    return (
      <p role="alert" className={styles.errorText}>
        {error}{' '}
        <button type="button" className={styles.linkBtn} onClick={refresh}>
          重试
        </button>
      </p>
    );
  }
  if (!items.length) return <p className={styles.quiet}>开始冒险后，每个回合都会自动存档。</p>;

  const hasMultipleStories =
    Boolean(storyTitleById) && new Set(items.map((item) => item.story_id).filter(Boolean)).size > 1;

  return (
    <ul className={styles.archives}>
      {items.map((item) => {
        const storyTitle = item.story_id && storyTitleById ? storyTitleById[item.story_id] : undefined;
        return (
          <li key={`${item.story_id || 'default'}:${item.id}`}>
            <button type="button" disabled={busy} onClick={() => open(item.id, item.story_id)}>
              <BookMarked size={17} aria-hidden="true" className={styles.icon} />
              <span className={styles.archiveName}>
                {cleanArchiveName(item.name)}
                {hasMultipleStories && storyTitle && (
                  <small className={styles.storyBadge}>{storyTitle}</small>
                )}
                {item.id === currentId && <small className={styles.currentBadge}>当前</small>}
              </span>
              <span className={styles.archiveDate}>{item.created_at_display}</span>
              <ChevronRight size={16} aria-hidden="true" className={styles.chevron} />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
