import { BookMarked, ChevronRight } from 'lucide-react';
import type { ArchiveInfo } from '../types';
import styles from './ArchivesList.module.css';

interface ArchivesListProps {
  items: ArchiveInfo[];
  loading: boolean;
  error: string;
  currentId?: string | null;
  busy: boolean;
  open: (id: string) => void;
  refresh: () => void;
}

export function ArchivesList({
  items,
  loading,
  error,
  currentId,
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

  return (
    <ul className={styles.archives}>
      {items.map((item) => (
        <li key={item.id}>
          <button type="button" disabled={busy} onClick={() => open(item.id)}>
            <BookMarked size={17} aria-hidden="true" className={styles.icon} />
            <span className={styles.archiveName}>
              {item.name}
              {item.id === currentId && <small className={styles.currentBadge}>当前</small>}
            </span>
            <span className={styles.archiveDate}>{item.created_at_display}</span>
            <ChevronRight size={16} aria-hidden="true" className={styles.chevron} />
          </button>
        </li>
      ))}
    </ul>
  );
}
