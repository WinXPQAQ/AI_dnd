import {
  ArrowLeft,
  ArrowRight,
  BookMarked,
  BookOpen,
  FlameKindling,
  FolderOpen,
  Library,
  PlusCircle,
  SlidersHorizontal,
  TrainFront,
} from 'lucide-react';
import type { ArchiveInfo, ReaderMeta, StoryInfo } from '../types';
import { ArchivesList } from './ArchivesList';
import styles from './LandingView.module.css';

interface LandingViewProps {
  reader?: ReaderMeta;
  storyTheme?: string;
  devMode: boolean;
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
  activeSessionSummary?: { title: string; location: string; time: string } | null;
  storyTitleById?: Record<string, string>;
  onReturnToGame?: () => void;
  selectedClassId?: string;
  onSelectClass?: (classId: string) => void;
  selectedCompanionId?: string | null;
  onSelectCompanion?: (companionId: string | null) => void;
  onStartNew: (storyId?: string, classId?: string, companionId?: string | null) => void;
  onOpenArchive: (id: string, storyId?: string) => void;
  onRefreshArchives: () => void;
  onOpenArchivesModal: () => void;
  onOpenModelsModal: () => void;
}

export function LandingView({
  reader,
  storyTheme,
  devMode,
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
  activeSessionSummary,
  storyTitleById,
  onReturnToGame,
  selectedClassId,
  onSelectClass,
  selectedCompanionId = null,
  onSelectCompanion,
  onStartNew,
  onOpenArchive,
  onRefreshArchives,
  onOpenArchivesModal,
  onOpenModelsModal,
}: LandingViewProps) {
  const isNightTrain = storyTheme === 'night_train';
  const isEmberRoad = storyTheme === 'ember_road';
  const effectiveThemeAttr =
    storyTheme && storyTheme !== 'emberlight' && storyTheme !== 'tidepost'
      ? storyTheme
      : undefined;
  const activeStory = stories.find((s) => s.id === selectedStoryId) ?? stories[0];
  const presets = activeStory?.character_presets ?? [];
  const activePreset =
    presets.find((p) => p.id === selectedClassId) ?? presets[0] ?? null;
  const companions = activeStory?.companion_presets ?? [];
  const activeCompanion =
    selectedCompanionId ? companions.find((c) => c.id === selectedCompanionId) ?? null : null;
  const place =
    stories.length > 1 && activeStory && activeStory.title !== reader?.title
      ? activeStory.title
      : reader?.place || activeStory?.title || '冒险';
  const heroTitle =
    stories.length > 1 && activeStory
      ? activeStory.title
      : reader?.cover_title || reader?.title || '单人文字冒险';
  const heroPremise =
    stories.length > 1 && activeStory
      ? activeStory.summary
      : reader?.premise || '用自己的话推进一场强世界状态约束的多角色中文文字冒险。';
  const showCoverArt = Boolean(reader?.cover) && !isNightTrain && !isEmberRoad;

  return (
    <div className={styles.landing} data-story-theme={effectiveThemeAttr}>
      <header className={`${styles.landingHead} ${devMode ? styles.landingHeadDev : ''}`}>
        <span className={styles.brand}>
          {isNightTrain ? (
            <TrainFront className={styles.brandIcon} size={23} />
          ) : (
            <FlameKindling className={styles.brandIcon} size={23} />
          )}
          <span>{place}</span>
          {devMode && (
            <span className={styles.devBadge} data-testid="dev-mode-badge" title="当前为开发者模式视图">
              DEV
            </span>
          )}
        </span>
        <div className={styles.headActions}>
          {activeSessionSummary && onReturnToGame && (
            <button
              type="button"
              className={styles.returnBtn}
              onClick={onReturnToGame}
              disabled={busy}
              data-testid="landing-return-game-btn"
            >
              <ArrowLeft size={16} />
              返回当前对局
            </button>
          )}
          {devMode && (
            <button type="button" className={styles.textBtn} onClick={onOpenModelsModal}>
              <SlidersHorizontal size={16} />
              模型状态
            </button>
          )}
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
          {showCoverArt && (
            <div
              className={styles.coverArt}
              style={{ backgroundImage: `url(${reader?.cover})` }}
              aria-hidden="true"
            />
          )}
          <div className={styles.coverCopy}>
            <p className={styles.coverGenre}>
              {isNightTrain ? <TrainFront size={16} /> : <BookOpen size={16} />}
              {isNightTrain
                ? '深夜悬疑 · 封闭车厢多 Agent 叙事'
                : isEmberRoad
                  ? '寒雾山路 · 探索与战况推演'
                  : '多 Agent 中文文字冒险'}
            </p>
            <h1>{heroTitle}</h1>
            <p className={styles.premise}>{heroPremise}</p>
            {presets.length > 1 && (
              <div
                className={styles.presetPicker}
                role="radiogroup"
                aria-label="选择开局职业角色"
                data-testid="class-preset-picker"
              >
                {presets.map((preset) => {
                  const chosen = preset.id === activePreset?.id;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      role="radio"
                      aria-checked={chosen}
                      className={`${styles.presetCard} ${chosen ? styles.presetCardActive : ''}`}
                      onClick={() => onSelectClass?.(preset.id)}
                      data-testid={`class-preset-${preset.id}`}
                    >
                      <span className={styles.presetHead}>
                        <strong>{preset.name}</strong>
                        <span className={styles.presetClass}>{preset.class_name}</span>
                      </span>
                      <span className={styles.presetSummary}>{preset.summary}</span>
                    </button>
                  );
                })}
              </div>
            )}
            {companions.length > 0 && (
              <div className={styles.companionSection}>
                <div className={styles.companionHeader}>
                  <span className={styles.companionTitle}>同行战友（可选 · 默认单人独行）</span>
                </div>
                <div
                  className={styles.companionPicker}
                  role="radiogroup"
                  aria-label="选择同行战友"
                  data-testid="companion-preset-picker"
                >
                  <button
                    type="button"
                    role="radio"
                    aria-checked={!activeCompanion}
                    className={`${styles.companionCard} ${!activeCompanion ? styles.companionCardActive : ''}`}
                    onClick={() => onSelectCompanion?.(null)}
                    data-testid="companion-preset-none"
                  >
                    <span className={styles.presetHead}>
                      <strong>单人独行</strong>
                      <span className={styles.companionBadge}>经典单人</span>
                    </span>
                    <span className={styles.presetSummary}>不带同行战友，保持原汁原味单人探索与战斗体验。</span>
                  </button>
                  {companions.map((comp) => {
                    const chosen = activeCompanion?.id === comp.id;
                    return (
                      <button
                        key={comp.id}
                        type="button"
                        role="radio"
                        aria-checked={chosen}
                        className={`${styles.companionCard} ${chosen ? styles.companionCardActive : ''}`}
                        onClick={() => onSelectCompanion?.(comp.id)}
                        data-testid={`companion-preset-${comp.id}`}
                      >
                        <span className={styles.presetHead}>
                          <strong>{comp.name}</strong>
                          <span className={styles.companionBadge}>{comp.role_label || comp.class_name}</span>
                        </span>
                        <span className={styles.presetSummary}>{comp.summary}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
            <div className={styles.heroActions}>
              <button
                type="button"
                className={styles.coverButton}
                disabled={loading || busy}
                onClick={() => onStartNew(activeStory?.id, activePreset?.id, activeCompanion?.id ?? null)}
                data-testid="landing-start-new-btn"
              >
                <PlusCircle size={18} />
                {loading
                  ? '正在读取存档'
                  : busy
                    ? '正在翻开'
                    : activePreset && presets.length > 1
                      ? `新建存档 · ${activePreset.name}（${activePreset.class_name}）${activeCompanion ? ` + ${activeCompanion.name}` : ''}`
                      : `新建存档 · ${stories.length > 1 && activeStory ? activeStory.title : place}`}
                <ArrowRight size={18} />
              </button>
              {activeSessionSummary && onReturnToGame && (
                <button
                  type="button"
                  className={styles.continueButton}
                  disabled={busy}
                  onClick={onReturnToGame}
                >
                  继续当前对局（{activeSessionSummary.location} · {activeSessionSummary.time}）
                </button>
              )}
            </div>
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
                        {story.engine === 'dnd5e'
                          ? 'D&D 5e 规则轨'
                          : story.engine === 'open_trpg'
                            ? '开放跑团轨'
                            : story.engine === 'scenario_world'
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
            storyTitleById={storyTitleById}
            busy={busy || loading}
            open={onOpenArchive}
            refresh={onRefreshArchives}
          />
        </section>
      </main>
    </div>
  );
}
