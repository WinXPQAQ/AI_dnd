import { useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookMarked,
  BookOpen,
  Compass,
  FlaskConical,
  FlameKindling,
  FolderOpen,
  Library,
  PlusCircle,
  Shield,
  SlidersHorizontal,
  Sparkles,
  Swords,
  TrainFront,
  Users,
} from 'lucide-react';
import type { ArchiveInfo, CharacterPresetInfo, ReaderMeta, StoryInfo } from '../types';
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
  onOpenSoftAdjudicationDemo?: () => void;
}

type RoleFilterKey = 'all' | 'martial' | 'arcane' | 'divine' | 'support';

const ROLE_FILTERS: {
  id: RoleFilterKey;
  label: string;
  classIds: string[] | null;
}[] = [
  { id: 'all', label: '全部', classIds: null },
  { id: 'martial', label: '武者前排', classIds: ['fighter', 'barbarian', 'paladin', 'monk'] },
  { id: 'arcane', label: '奥术施法', classIds: ['wizard', 'sorcerer', 'warlock'] },
  { id: 'divine', label: '神术与自然', classIds: ['cleric', 'druid', 'ranger'] },
  { id: 'support', label: '灵巧支援', classIds: ['rogue', 'bard'] },
];

function shortStoryTitle(title: string): string {
  const idx = title.indexOf('·');
  return (idx > 0 ? title.slice(0, idx) : title).trim();
}

function storyTierLabel(story: StoryInfo): string {
  if (/Tier-2/i.test(story.title) || story.id === 'ashen_crypt_dnd5e') return 'Tier-2';
  if (story.engine === 'dnd5e') return 'Tier-1';
  if (story.engine === 'open_trpg') return '开放跑团';
  return '叙事模组';
}

function shortPresetTagline(preset: CharacterPresetInfo): string {
  const cleaned = preset.summary.replace(/^\d+\s*级[^\s·]*\s*·\s*/, '');
  const parenIdx = cleaned.indexOf('（');
  if (parenIdx > 0) return cleaned.slice(0, parenIdx).trim();
  return cleaned;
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
  onOpenSoftAdjudicationDemo,
}: LandingViewProps) {
  const [roleFilter, setRoleFilter] = useState<RoleFilterKey>('all');

  const isNightTrain = storyTheme === 'night_train';
  const isEmberRoad = storyTheme === 'ember_road';
  const isDndTheme = Boolean(storyTheme && storyTheme.startsWith('dnd_'));
  const effectiveThemeAttr =
    storyTheme && storyTheme !== 'emberlight' && storyTheme !== 'tidepost'
      ? storyTheme
      : undefined;
  const activeStory = stories.find((s) => s.id === selectedStoryId) ?? stories[0];
  const presets = useMemo(() => activeStory?.character_presets ?? [], [activeStory]);
  const activePreset =
    presets.find((p) => p.id === selectedClassId) ?? presets[0] ?? null;
  const companions = useMemo(() => activeStory?.companion_presets ?? [], [activeStory]);
  const activeCompanion =
    selectedCompanionId ? companions.find((c) => c.id === selectedCompanionId) ?? null : null;
  const isDndDeck = presets.length > 1;

  const filteredPresets = useMemo(() => {
    const activeFilter = ROLE_FILTERS.find((f) => f.id === roleFilter);
    if (!activeFilter?.classIds) return presets;
    const allowed = new Set(activeFilter.classIds);
    return presets.filter((p) => allowed.has(p.id));
  }, [presets, roleFilter]);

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
  const showCoverArt = Boolean(reader?.cover) && !isNightTrain && !isEmberRoad && !isDndTheme;

  const launchStoryShort = activeStory ? shortStoryTitle(activeStory.title) : place;

  return (
    <div
      className={`${styles.landing} ${isDndDeck ? styles.landingWithStickyBar : ''}`}
      data-story-theme={effectiveThemeAttr}
    >
      <header className={`${styles.landingHead} ${devMode ? styles.landingHeadDev : ''}`}>
        <span className={styles.brand}>
          {isNightTrain ? (
            <TrainFront className={styles.brandIcon} size={22} />
          ) : (
            <FlameKindling className={styles.brandIcon} size={22} />
          )}
          <span className={styles.brandTitle}>{place}</span>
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
        <div className={`${styles.hero} ${!showCoverArt ? styles.heroWide : ''}`}>
          {showCoverArt && (
            <div
              className={styles.coverArt}
              style={{ backgroundImage: `url(${reader?.cover})` }}
              aria-hidden="true"
            />
          )}
          <div className={`${styles.coverCopy} ${!showCoverArt ? styles.coverCopyFull : ''}`}>
            {stories.length > 1 && (
              <div
                className={styles.moduleBar}
                role="tablist"
                aria-label="选择冒险模组"
                data-testid="landing-module-bar"
              >
                <span className={styles.moduleBarLabel}>
                  <Compass size={14} aria-hidden="true" />
                  模组
                </span>
                <div className={styles.moduleTabs}>
                  {stories.map((story) => {
                    const selected = story.id === activeStory?.id;
                    const tier = storyTierLabel(story);
                    const isTier2 = tier === 'Tier-2';
                    return (
                      <button
                        key={story.id}
                        type="button"
                        role="tab"
                        aria-selected={selected}
                        className={`${styles.moduleTab} ${selected ? styles.moduleTabActive : ''}`}
                        onClick={() => onSelectStory(story.id)}
                        data-testid={`landing-module-tab-${story.id}`}
                      >
                        <span className={styles.moduleTabTitle}>{shortStoryTitle(story.title)}</span>
                        <span
                          className={`${styles.moduleTier} ${isTier2 ? styles.moduleTierHigh : ''}`}
                        >
                          {tier}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className={styles.heroBannerRow}>
              <div className={styles.heroTitleBlock}>
                <p className={styles.coverGenre}>
                  {isNightTrain ? <TrainFront size={15} /> : <BookOpen size={15} />}
                  {isNightTrain
                    ? '深夜悬疑 · 封闭车厢多 Agent 叙事'
                    : isDndTheme || isEmberRoad
                      ? 'D&D 5e SRD 5.2.1 · 战术格网与确定性推演'
                      : '多 Agent 中文文字冒险'}
                </p>
                <h1 className={isDndDeck ? styles.heroTitleCompact : ''}>{heroTitle}</h1>
              </div>
              <p className={`${styles.premise} ${isDndDeck ? styles.premiseCompact : ''}`}>
                {heroPremise}
              </p>
            </div>

            {presets.length > 1 && (
              <div className={styles.presetSection}>
                <div className={styles.sectionToolbar}>
                  <span className={styles.sectionLabel}>
                    <Swords size={14} aria-hidden="true" />
                    选择职业（{presets.length} 职业）
                  </span>
                  <div
                    className={styles.roleFilterBar}
                    role="tablist"
                    aria-label="按战斗定位筛选职业"
                    data-testid="class-role-filter"
                  >
                    {ROLE_FILTERS.map((filter) => {
                      const count = filter.classIds
                        ? presets.filter((p) => filter.classIds!.includes(p.id)).length
                        : presets.length;
                      if (count === 0) return null;
                      const active = roleFilter === filter.id;
                      return (
                        <button
                          key={filter.id}
                          type="button"
                          role="tab"
                          aria-selected={active}
                          className={`${styles.roleFilterBtn} ${active ? styles.roleFilterBtnActive : ''}`}
                          onClick={() => setRoleFilter(filter.id)}
                          data-testid={`class-filter-${filter.id}`}
                        >
                          {filter.label}
                          <span className={styles.roleFilterCount}>{count}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div
                  className={styles.presetPicker}
                  role="radiogroup"
                  aria-label="选择开局职业角色"
                  data-testid="class-preset-picker"
                >
                  {filteredPresets.map((preset) => {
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
                        <span className={styles.presetTagline}>{shortPresetTagline(preset)}</span>
                        <span className={styles.presetSummary}>{preset.summary}</span>
                      </button>
                    );
                  })}
                </div>

                {activePreset && (
                  <div className={styles.activePresetSpotlight} data-testid="active-class-spotlight">
                    <Sparkles size={13} className={styles.spotlightIcon} aria-hidden="true" />
                    <strong>
                      {activePreset.name} · {activePreset.class_name}
                    </strong>
                    <span className={styles.spotlightText}>{activePreset.summary}</span>
                  </div>
                )}
              </div>
            )}

            {companions.length > 0 && (
              <div className={styles.companionSection}>
                <div className={styles.companionHeader}>
                  <span className={styles.companionTitle}>
                    <Users size={14} aria-hidden="true" />
                    同行战友（可选 · 默认单人独行）
                  </span>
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
                    <span className={styles.companionSummary}>
                      不带同行战友，原汁原味单人探索与战斗。
                    </span>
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
                          <span className={styles.companionBadge}>
                            {comp.role_label || comp.class_name}
                          </span>
                        </span>
                        <span className={styles.companionSummary}>{comp.summary}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {!isDndDeck && (
              <div className={styles.heroActions}>
                <button
                  type="button"
                  className={styles.coverButton}
                  disabled={loading || busy}
                  onClick={() =>
                    onStartNew(activeStory?.id, activePreset?.id, activeCompanion?.id ?? null)
                  }
                  data-testid="landing-start-new-btn"
                >
                  <PlusCircle size={18} />
                  {loading
                    ? '正在读取存档'
                    : busy
                      ? '正在翻开'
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
            )}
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
              模组一览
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
                          ? `D&D 5e · ${storyTierLabel(story)}`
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

        {onOpenSoftAdjudicationDemo && (
          <footer className={styles.previewFooter}>
            <span className={styles.previewFooterNote}>
              <Shield size={13} aria-hidden="true" />
              SRD 5.2.1 规则轨 · 实验室预览通道
            </span>
            <button
              type="button"
              className={styles.previewFooterBtn}
              onClick={onOpenSoftAdjudicationDemo}
              data-testid="open-soft-adjudication-demo"
            >
              <FlaskConical size={14} aria-hidden="true" />
              软裁决原型（M28 预览）
              <ArrowRight size={13} aria-hidden="true" />
            </button>
          </footer>
        )}
      </main>

      {isDndDeck && (
        <div
          className={styles.stickyLaunchBar}
          role="region"
          aria-label="出发确认栏"
          data-testid="landing-sticky-launch-bar"
        >
          <div className={styles.stickyLaunchInner}>
            <div className={styles.launchSummary}>
              <span className={styles.launchModule}>{launchStoryShort}</span>
              <span className={styles.launchSep} aria-hidden="true">
                ·
              </span>
              {activePreset && (
                <span className={styles.launchHero}>
                  {activePreset.name}（{activePreset.class_name}）
                </span>
              )}
              <span className={styles.launchSep} aria-hidden="true">
                ·
              </span>
              <span className={styles.launchCompanion}>
                {activeCompanion ? `战友 ${activeCompanion.name}` : '单人独行'}
              </span>
            </div>
            <div className={styles.launchActions}>
              {activeSessionSummary && onReturnToGame && (
                <button
                  type="button"
                  className={styles.launchContinueBtn}
                  disabled={busy}
                  onClick={onReturnToGame}
                >
                  继续对局
                </button>
              )}
              <button
                type="button"
                className={styles.launchStartBtn}
                disabled={loading || busy}
                onClick={() =>
                  onStartNew(activeStory?.id, activePreset?.id, activeCompanion?.id ?? null)
                }
                data-testid="landing-start-new-btn"
              >
                <PlusCircle size={17} aria-hidden="true" />
                <span>{loading ? '正在读取' : busy ? '正在出发' : '新建存档并出发'}</span>
                <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
