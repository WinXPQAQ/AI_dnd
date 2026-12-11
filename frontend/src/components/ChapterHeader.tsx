import { BookOpen } from 'lucide-react';
import styles from './ChapterHeader.module.css';

interface ChapterHeaderProps {
  kicker: string;
  title: string;
  subtitle?: string;
}

/**
 * Universal book-page chapter masthead shared across all AIDND stories
 * (e.g. 《灰炬驿路》「洛岑的手记 / 雾进了山口」, 《血钥匙》, and Story 3).
 */
export function ChapterHeader({ kicker, title, subtitle }: ChapterHeaderProps) {
  return (
    <header className={styles.chapterHeading} data-testid="chapter-header">
      <p className={styles.kicker}>
        <BookOpen size={14} />
        <span>{kicker}</span>
      </p>
      <h2 className={styles.title}>{title}</h2>
      {subtitle && <p className={styles.subtitle}>{subtitle}</p>}
    </header>
  );
}
