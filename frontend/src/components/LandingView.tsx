import {
  ArrowRight,
  BookMarked,
  BookOpen,
  FlameKindling,
  FolderOpen,
  Library,
  SlidersHorizontal,
} from 'lucide-react';
import type { ArchiveInfo, ReaderMeta, StoryInfo } from '../types';
import { ArchivesList } from './ArchivesList';
import styles from './LandingView.module.css';

interface LandingViewProps {
  reader?: ReaderMeta;
  stories: StoryInfo[];
  selectedStoryId: string;
  onSelectStory: (storyId: string) => void;
  loading: boolean;
  busy: boolean;
  error: string;
  archives: ArchiveInfo[];
  archivesLoading: boolean;
  archiveError: string;
  currentSessionId?: string | null;
  onStartNew: (storyId?: string) => void;
  onOpenArchive: (id: string) => void;
  onRefreshArchives: () => void;
  onOpenArchivesModal: () => void;
  onOpenModelsModal: () => void;
}

export function LandingView({
  reader,
  stories,
  selectedStoryId,
  onSelectStory,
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
  const activeStory = stories.find((s) => s.id === selectedStoryId) ?? stories[0];
  const place = reader?.place || activeStory?.title || '冒险';
  const heroTitle =
    stories.length > 1 && activeStory
      ? activeStory.title
      : reader?.cover_title || reader?.title || '单人文字冒险';
  const heroPremise =
    stories.length > 1 && activeStory
      ? activeStory.summary
      : reader?.premise || '用自己的话推进一场强世界状态约束的多角色中文文字冒险。';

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
              onClick={() => onStartNew(activeStory?.id)}
            >
              {loading
                ? '正在读取存档'
                : busy
                  ? '正在翻开'
                  : `进入${stories.length > 1 && activeStory ? activeStory.title : place}`}
              <ArrowRight size={19} />
            </button>
          </div>
        </div>

        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}

        {stories.length > 0 && (
          <section className={styles.storyShelf} aria-label="剧本列表">
            <h2>
              <Library size={19} />
              剧本目录
            </h2>
            <div className={styles.storyGrid}>
              {stories.map((story) => {
                const selected = story.id === activeStory?.id;
                return (
                  <button
                    key={story.id}
                    type="button"
                    className={`${styles.storyCard} ${selected ? styles.storyCardActive : ''}`}
                    onClick={() => onSelectStory(story.id)}
                    aria-pressed={selected}
                  >
                    <div className={styles.storyCardHead}>
                      <strong>{story.title}</strong>
                      <span className={styles.engineBadge}>
                        {story.engine === 'scenario_world'
                          ? '通用世界轨'
                          : story.engine === 'emberlight'
                            ? '灰烬灯节轨'
                            : story.engine}
                      </span>
                    </div>
                    <p>{story.summary}</p>
                  </button>
                );
              })}
            </div>
          </section>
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
