import {
  ArrowRight,
  BookMarked,
  BookOpen,
  FlameKindling,
  FolderOpen,
  SlidersHorizontal,
} from 'lucide-react';
import type { ArchiveInfo, ReaderMeta } from '../types';
import { ArchivesList } from './ArchivesList';
import styles from './LandingView.module.css';

interface LandingViewProps {
  reader?: ReaderMeta;
  loading: boolean;
  busy: boolean;
  error: string;
  archives: ArchiveInfo[];
  archivesLoading: boolean;
  archiveError: string;
  currentSessionId?: string | null;
  onStartNew: () => void;
  onOpenArchive: (id: string) => void;
  onRefreshArchives: () => void;
  onOpenArchivesModal: () => void;
  onOpenModelsModal: () => void;
}

export function LandingView({
  reader,
  loading,
  busy,
  error,
  archives,
  archivesLoading,
  archiveError,
  currentSessionId,
  onStartNew,
  onOpenArchive,
  onRefreshArchives,
  onOpenArchivesModal,
  onOpenModelsModal,
}: LandingViewProps) {
  const place = reader?.place || '冒险';
  const heroTitle = reader?.cover_title || reader?.title || '单人文字冒险';
  const heroPremise =
    reader?.premise || '用自己的话推进一场强世界状态约束的多角色中文文字冒险。';

  return (
    <div className={styles.landing}>
      <header className={styles.landingHead}>
        <span className={styles.brand}>
          <FlameKindling className={styles.brandIcon} size={23} />
          {place}
        </span>
        <div className={styles.headActions}>
          <button type="button" className={styles.textBtn} onClick={onOpenModelsModal}>
            <SlidersHorizontal size={16} />
            模型状态
          </button>
          <button
            type="button"
            className={styles.textBtn}
            onClick={onOpenArchivesModal}
            disabled={loading || busy}
          >
            <FolderOpen size={17} />
            冒险存档
          </button>
        </div>
      </header>

      <main className={styles.landingBody}>
        <div className={styles.hero}>
          {reader?.cover && (
            <div
              className={styles.coverArt}
              style={{ backgroundImage: `url(${reader.cover})` }}
              aria-hidden="true"
            />
          )}
          <div className={styles.coverCopy}>
            <p className={styles.coverGenre}>
              <BookOpen size={16} />
              多 Agent 中文文字冒险
            </p>
            <h1>{heroTitle}</h1>
            <p className={styles.premise}>{heroPremise}</p>
            <button
              type="button"
              className={styles.coverButton}
              disabled={loading || busy}
              onClick={onStartNew}
            >
              {loading ? '正在读取存档' : busy ? '正在翻开' : `进入${place}`}
              <ArrowRight size={19} />
            </button>
          </div>
        </div>

        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}

        <section className={styles.bookshelf}>
          <h2>
            <BookMarked size={19} />
            续读存档
          </h2>
          <ArchivesList
            items={archives}
            loading={archivesLoading}
            error={archiveError}
            currentId={currentSessionId}
            busy={busy || loading}
            open={onOpenArchive}
            refresh={onRefreshArchives}
          />
        </section>
      </main>
    </div>
  );
}
