import { useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookMarked,
  BookOpen,
  ChevronUp,
  Compass,
  FlameKindling,
  FolderOpen,
  Info,
  PlusCircle,
  SlidersHorizontal,
  Sparkles,
  Swords,
  TrainFront,
  Users,
} from 'lucide-react';
import type { ArchiveInfo, ReaderMeta, StoryInfo } from '../types';
import {
  cleanStoryTitle,
  getClassPresentation,
  getCompanionPresentation,
  getStoryPresentation,
  parsePresetSpecs,
} from '../utils/storyPresentation';
import { ArchivesList } from './ArchivesList';
import { Modal } from './Modal';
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

type RoleFilterKey = 'all' | 'martial' | 'arcane' | 'divine' | 'support';

const ROLE_FILTERS: {
  id: RoleFilterKey;
  label: string;
  classIds: string[] | null;
}[] = [
  { id: 'all', label: '全部', classIds: null },
  { id: 'martial', label: '武者前排', classIds: ['fighter', 'barbarian', 'paladin', 'monk'] },
  { id: 'arcane', label: '奥术施法', classIds: ['wizard', 'sorcerer', 'warlock'] },
  { id: 'divine', label: '神术自然', classIds: ['cleric', 'druid', 'ranger'] },
  { id: 'support', label: '灵巧支援', classIds: ['rogue', 'bard'] },
];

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
  const [roleFilter, setRoleFilter] = useState<RoleFilterKey>('all');
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [companionModalOpen, setCompanionModalOpen] = useState(false);

  const isNightTrain = storyTheme === 'night_train';
  const effectiveThemeAttr =
    storyTheme && storyTheme !== 'emberlight' && storyTheme !== 'tidepost'
      ? storyTheme
      : undefined;

  const activeStory = stories.find((s) => s.id === selectedStoryId) ?? stories[0];
  const presentation = useMemo(() => getStoryPresentation(activeStory), [activeStory]);
  const presets = useMemo(() => activeStory?.character_presets ?? [], [activeStory]);
  const activePreset = presets.find((p) => p.id === selectedClassId) ?? presets[0] ?? null;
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

  const activeClassCopy = useMemo(
    () => (activePreset ? getClassPresentation(activePreset) : null),
    [activePreset],
  );
  const activePresetSpecs = useMemo(
    () => (activePreset ? parsePresetSpecs(activePreset.summary) : null),
    [activePreset],
  );
  const activeCompanionCopy = useMemo(
    () => (activeCompanion ? getCompanionPresentation(activeCompanion) : null),
    [activeCompanion],
  );
  const activeCompanionSpecs = useMemo(
    () => (activeCompanion ? parsePresetSpecs(activeCompanion.summary) : null),
    [activeCompanion],
  );

  const brandTitle = activeStory
    ? presentation.cleanTitle
    : cleanStoryTitle(reader?.place || reader?.title || '暗夜冒险剧场');

  return (
    <div
      className={`${styles.landing} ${isDndDeck ? styles.landingWithStickyBar : ''}`}
      data-story-theme={effectiveThemeAttr}
    >
      <header className={`${styles.landingHead} ${devMode ? styles.landingHeadDev : ''}`}>
        <span className={styles.brand}>
          {isNightTrain ? (
            <TrainFront className={styles.brandIcon} size={20} />
          ) : (
            <FlameKindling className={styles.brandIcon} size={20} />
          )}
          <span className={styles.brandTitle}>{brandTitle}</span>
          {devMode && (
            <span
              className={styles.devBadge}
              data-testid="dev-mode-badge"
              title="当前为开发者模式视图"
            >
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
              <ArrowLeft size={15} />
              返回当前对局
            </button>
          )}
          {devMode && (
            <button type="button" className={styles.textBtn} onClick={onOpenModelsModal}>
              <SlidersHorizontal size={15} />
              模型状态
            </button>
          )}
          <button
            type="button"
            className={styles.textBtn}
            onClick={onOpenArchivesModal}
            disabled={loading || busy}
          >
            <FolderOpen size={16} />
            冒险存档
          </button>
        </div>
      </header>

      <main className={styles.landingBody}>
        <div className={`${styles.hero} ${styles.heroWide}`}>
          <div className={`${styles.coverCopy} ${styles.coverCopyFull}`}>
            {stories.length > 1 && (
              <div
                className={styles.moduleBar}
                role="tablist"
                aria-label="选择冒险篇章"
                data-testid="landing-module-bar"
              >
                <span className={styles.moduleBarLabel}>
                  <Compass size={14} aria-hidden="true" />
                  篇章
                </span>
                <div className={styles.moduleTabs}>
                  {stories.map((story) => {
                    const selected = story.id === activeStory?.id;
                    const info = getStoryPresentation(story);
                    const isHighChallenge = story.id === 'ashen_crypt_dnd5e';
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
                        <span className={styles.moduleTabTitle}>{info.cleanTitle}</span>
                        <span
                          className={`${styles.moduleMood} ${
                            isHighChallenge ? styles.moduleMoodHigh : ''
                          }`}
                        >
                          {info.difficultyLabel}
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
                  <BookOpen size={14} aria-hidden="true" />
                  <span>{presentation.eyebrow}</span>
                </p>
                <div className={styles.titleLine}>
                  <h1 className={styles.heroTitleCompact}>{presentation.cleanTitle}</h1>
                  <span className={styles.moodPill}>{presentation.moodTag}</span>
                </div>
              </div>
              <p className={styles.premiseCompact}>{presentation.hook}</p>
            </div>

            {presets.length > 1 && (
              <div className={styles.presetSection}>
                <div className={styles.sectionToolbar}>
                  <span className={styles.sectionLabel}>
                    <Swords size={14} aria-hidden="true" />
                    选择你的冒险者（{presets.length} 位）
                  </span>
                  <div
                    className={styles.roleFilterBar}
                    role="tablist"
                    aria-label="按战斗定位筛选角色"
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
                          className={`${styles.roleFilterBtn} ${
                            active ? styles.roleFilterBtnActive : ''
                          }`}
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
                  aria-label="选择开局角色"
                  data-testid="class-preset-picker"
                >
                  {filteredPresets.map((preset) => {
                    const chosen = preset.id === activePreset?.id;
                    const copy = getClassPresentation(preset);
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
                          <strong className={styles.presetName}>{preset.name}</strong>
                          <span className={styles.presetClass}>{preset.class_name}</span>
                        </span>
                        <span className={styles.presetRoleMeta}>{copy.roleLabel}</span>
                        <span className={styles.presetOneLiner}>{copy.oneLiner}</span>
                      </button>
                    );
                  })}
                </div>

                {activePreset && activeClassCopy && (
                  <div
                    className={styles.activePresetSpotlight}
                    data-testid="active-class-spotlight"
                  >
                    <div className={styles.spotlightInfo}>
                      <Sparkles size={14} className={styles.spotlightIcon} aria-hidden="true" />
                      <strong className={styles.spotlightName}>
                        {activePreset.name} · {activePreset.class_name}
                      </strong>
                      <span className={styles.spotlightText}>{activeClassCopy.flavorNote}</span>
                    </div>
                    <button
                      type="button"
                      className={styles.detailsBtn}
                      onClick={() => setDetailsOpen(true)}
                      data-testid="landing-character-details-btn"
                    >
                      <Info size={14} aria-hidden="true" />
                      查看角色详情
                    </button>
                  </div>
                )}
              </div>
            )}

            {companions.length > 0 && (
              <div className={styles.companionSection}>
                <div className={styles.companionHeader}>
                  <span className={styles.companionTitle}>
                    <Users size={14} aria-hidden="true" />
                    同行战友（可选 · 旅途中会开口呼应）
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
                    className={`${styles.companionCard} ${
                      !activeCompanion ? styles.companionCardActive : ''
                    }`}
                    onClick={() => onSelectCompanion?.(null)}
                    data-testid="companion-preset-none"
                  >
                    <span className={styles.presetHead}>
                      <strong>单人独行</strong>
                      <span className={styles.companionBadge}>独闯险境</span>
                    </span>
                    <span className={styles.companionSummary}>
                      独自踏入幽暗深处，所有抉择皆由你一人承担。
                    </span>
                  </button>
                  {companions.map((comp) => {
                    const chosen = activeCompanion?.id === comp.id;
                    const copy = getCompanionPresentation(comp);
                    return (
                      <button
                        key={comp.id}
                        type="button"
                        role="radio"
                        aria-checked={chosen}
                        className={`${styles.companionCard} ${
                          chosen ? styles.companionCardActive : ''
                        }`}
                        onClick={() => onSelectCompanion?.(comp.id)}
                        data-testid={`companion-preset-${comp.id}`}
                      >
                        <span className={styles.presetHead}>
                          <strong>{comp.name}</strong>
                          <span className={styles.companionBadge}>
                            {comp.role_label || comp.class_name}
                          </span>
                        </span>
                        <span className={styles.companionSummary}>{copy.oneLiner}</span>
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
                  <PlusCircle size={17} />
                  {loading ? '正在读取' : busy ? '正在翻开' : `翻开冒险 · ${presentation.cleanTitle}`}
                  <ArrowRight size={17} />
                </button>
                {activeSessionSummary && onReturnToGame && (
                  <button
                    type="button"
                    className={styles.continueButton}
                    disabled={busy}
                    onClick={onReturnToGame}
                  >
                    继续当前对局（{activeSessionSummary.location}）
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

        <section className={styles.bookshelf}>
          <h2>
            <BookMarked size={18} />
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

      {isDndDeck && (
        <div
          className={styles.stickyLaunchBar}
          role="region"
          aria-label="出发确认栏"
          data-testid="landing-sticky-launch-bar"
        >
          <div className={styles.stickyLaunchInner}>
            <div className={styles.launchSummary}>
              <span className={styles.launchModule}>{presentation.cleanTitle}</span>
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
              {companions.length > 0 ? (
                <button
                  type="button"
                  className={`${styles.launchCompanionBtn} ${
                    !activeCompanion ? styles.launchCompanionBtnPrompt : ''
                  }`}
                  onClick={() => setCompanionModalOpen(true)}
                  disabled={loading || busy}
                  aria-haspopup="dialog"
                  aria-expanded={companionModalOpen}
                  data-testid="landing-launch-companion-btn"
                >
                  <Users size={13} aria-hidden="true" />
                  <span>
                    {activeCompanion
                      ? `战友 ${activeCompanion.name}`
                      : '单人独行 · 选战友'}
                  </span>
                  <ChevronUp size={13} aria-hidden="true" />
                </button>
              ) : (
                <span className={styles.launchCompanion}>单人独行</span>
              )}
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
                <BookOpen size={16} aria-hidden="true" />
                <span>{loading ? '正在读取' : busy ? '正在翻开' : '翻开冒险'}</span>
                <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}

      {detailsOpen && activePreset && activeClassCopy && activePresetSpecs && (
        <Modal
          title={`${activePreset.name} · ${activePreset.class_name}`}
          subtitle={`${activeClassCopy.roleLabel} · ${presentation.cleanTitle}`}
          close={() => setDetailsOpen(false)}
        >
          <div className={styles.detailModalBody} data-testid="landing-character-details-modal">
            <section className={styles.detailBlock}>
              <h3 className={styles.detailBlockTitle}>
                <Swords size={14} aria-hidden="true" />
                角色定位与风格
              </h3>
              <p className={styles.detailFlavor}>{activeClassCopy.flavorNote}</p>
              {activePresetSpecs.headline && (
                <p className={styles.detailHeadline}>{activePresetSpecs.headline}</p>
              )}
              {activePresetSpecs.traits.length > 0 && (
                <div className={styles.detailChipList} aria-label="角色装备、法术与特长">
                  {activePresetSpecs.traits.map((trait, idx) => (
                    <span key={`${trait}-${idx}`} className={styles.detailChip}>
                      {trait}
                    </span>
                  ))}
                </div>
              )}
            </section>

            <section className={styles.detailBlock}>
              <h3 className={styles.detailBlockTitle}>
                <Users size={14} aria-hidden="true" />
                {activeCompanion
                  ? `同行战友 · ${activeCompanion.name}（${activeCompanion.role_label || activeCompanion.class_name}）`
                  : '同行战友 · 当前单人独行'}
              </h3>
              {activeCompanion && activeCompanionCopy && activeCompanionSpecs ? (
                <>
                  <p className={styles.detailFlavor}>{activeCompanionCopy.flavorNote}</p>
                  {activeCompanionSpecs.traits.length > 0 && (
                    <div className={styles.detailChipList} aria-label="战友装备与能力">
                      {activeCompanionSpecs.traits.map((trait, idx) => (
                        <span key={`${trait}-${idx}`} className={styles.detailChipCompanion}>
                          {trait}
                        </span>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className={styles.detailFlavor}>
                  你当前选择独自踏入险境；也可以在下方战友栏中邀请一位志同道合的伙伴并肩作战。
                </p>
              )}
            </section>

            <div className={styles.detailModalFoot}>
              <button
                type="button"
                className={styles.detailSecondaryBtn}
                onClick={() => setDetailsOpen(false)}
              >
                返回挑选
              </button>
              <button
                type="button"
                className={styles.launchStartBtn}
                disabled={loading || busy}
                onClick={() => {
                  setDetailsOpen(false);
                  onStartNew(activeStory?.id, activePreset.id, activeCompanion?.id ?? null);
                }}
              >
                <BookOpen size={15} aria-hidden="true" />
                <span>以此阵容翻开冒险</span>
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            </div>
          </div>
        </Modal>
      )}

      {companionModalOpen && companions.length > 0 && (
        <Modal
          title="选择同行战友"
          subtitle="旅途中会随时开口呼应并与你并肩作战"
          close={() => setCompanionModalOpen(false)}
        >
          <div
            className={styles.companionModalList}
            role="radiogroup"
            aria-label="快速选择同行战友"
            data-testid="landing-companion-modal"
          >
            <button
              type="button"
              role="radio"
              aria-checked={!activeCompanion}
              className={`${styles.companionModalOption} ${
                !activeCompanion ? styles.companionModalOptionActive : ''
              }`}
              onClick={() => {
                onSelectCompanion?.(null);
                setCompanionModalOpen(false);
              }}
              data-testid="landing-companion-modal-none"
            >
              <span className={styles.presetHead}>
                <strong>单人独行</strong>
                <span className={styles.companionBadge}>独闯险境</span>
              </span>
              <span className={styles.companionModalDesc}>
                独自踏入幽暗深处，所有抉择皆由你一人承担。
              </span>
            </button>
            {companions.map((comp) => {
              const chosen = activeCompanion?.id === comp.id;
              const copy = getCompanionPresentation(comp);
              return (
                <button
                  key={comp.id}
                  type="button"
                  role="radio"
                  aria-checked={chosen}
                  className={`${styles.companionModalOption} ${
                    chosen ? styles.companionModalOptionActive : ''
                  }`}
                  onClick={() => {
                    onSelectCompanion?.(comp.id);
                    setCompanionModalOpen(false);
                  }}
                  data-testid={`landing-companion-modal-${comp.id}`}
                >
                  <span className={styles.presetHead}>
                    <strong>{comp.name}</strong>
                    <span className={styles.companionBadge}>
                      {comp.role_label || comp.class_name}
                    </span>
                  </span>
                  <span className={styles.companionModalDesc}>{copy.oneLiner}</span>
                </button>
              );
            })}
          </div>
        </Modal>
      )}
    </div>
  );
}
