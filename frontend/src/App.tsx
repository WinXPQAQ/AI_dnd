import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  ArrowRight,
  Compass,
  FlameKindling,
  FolderOpen,
  Home,
  PlusCircle,
  ScanEye,
  ScrollText,
  SlidersHorizontal,
  TrainFront,
  Volume2,
  VolumeX,
  Wrench,
} from 'lucide-react';
import { useDebugToken } from './hooks/useDebugToken';
import { useDevMode } from './hooks/useDevMode';
import { useGameEngine } from './hooks/useGameEngine';
import { useModelConfig } from './hooks/useModelConfig';
import type {
  ModelRoleKey,
  ObservedModelsMap,
  TraceModelCallItem,
  TurnActionInput,
} from './types';
import { buildMastheadModelBadge } from './utils/modelDisplay';
import { cleanStoryTitle, filterFlagshipStories } from './utils/storyPresentation';
import { resolveStoryTheme } from './utils/storyTheme';
import { buildSuggestedActions, heldOilName } from './utils/suggestedActions';
import {
  isTabletopAudioEnabled,
  playCrit,
  playDiceRoll,
  playFumble,
  playPendingAlert,
  setTabletopAudioEnabled,
} from './utils/tabletopAudio';
import { getEmberFogHeightPercent } from './utils/timePressure';
import { ActionComposer } from './components/ActionComposer';
import { ArchivesList } from './components/ArchivesList';
import { InspectorDrawer } from './components/InspectorDrawer';
import { LandingView } from './components/LandingView';
import { Modal } from './components/Modal';
import { ModelConfigModal } from './components/ModelConfigModal';
import { NotebookSidebar } from './components/NotebookSidebar';
import { DndStatusHud } from './components/dnd5e/DndStatusHud';
import { PendingReactionBanner } from './components/dnd5e/PendingReactionBanner';
import { SoftAdjudicationDemo } from './components/dnd5e/SoftAdjudicationDemo';
import { SceneStatusBar } from './components/SceneStatusBar';
import { StoryTranscript } from './components/StoryTranscript';
import styles from './App.module.css';

function archiveName(place: string) {
  return (
    place +
    ' · ' +
    new Intl.DateTimeFormat('zh-CN', {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(new Date())
  );
}

function GameApp() {
  const {
    session,
    messages,
    loading,
    busy,
    statusText,
    error,
    archiveChanged,
    archives,
    archiveError,
    archivesLoading,
    refreshArchives,
    stories,
    selectedStoryId,
    setSelectedStoryId,
    turnDiffs,
    sseTraces,
    startSession,
    sendTurn,
  } = useGameEngine();

  const { debugToken, setDebugToken, clearDebugToken } = useDebugToken();
  const { devMode, toggleDevMode } = useDevMode();
  const modelConfig = useModelConfig();

  const [observedModels, setObservedModels] = useState<ObservedModelsMap>({});
  const [modal, setModal] = useState<'archive' | 'notes' | 'models' | null>(null);
  const [showMainMenu, setShowMainMenu] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [selectedInspectTurn, setSelectedInspectTurn] = useState<number | null>(null);
  const [customName, setCustomName] = useState('');
  const [selectedClassId, setSelectedClassId] = useState<string>('wizard');
  const [selectedCompanionId, setSelectedCompanionId] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [nearBottom, setNearBottom] = useState(true);
  const [audioEnabled, setAudioEnabled] = useState(() => isTabletopAudioEnabled());
  const [viewportWidth, setViewportWidth] = useState(() =>
    typeof window === 'undefined' ? 1440 : window.innerWidth,
  );
  const prevMsgCountRef = useRef<number | null>(null);
  const prevPendingIdRef = useRef<string | null>(null);

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const scrollRef = useRef<HTMLDivElement>(null);
  const endingRef = useRef<HTMLParagraphElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const follow = useRef(true);
  // A long D&D finale can exceed the available space below the tactical map.
  const latestTop = useCallback((node: HTMLDivElement) => {
    const bottom = node.scrollHeight - node.clientHeight;
    return endingRef.current ? Math.min(bottom, Math.max(0, endingRef.current.offsetTop - 12)) : bottom;
  }, []);
  const syncedModelTokenRef = useRef<string>('');

  const { refresh: refreshModelConfig } = modelConfig;

  useEffect(() => {
    const trimmed = debugToken.trim();
    if (!trimmed) {
      syncedModelTokenRef.current = '';
      return;
    }
    if (syncedModelTokenRef.current === trimmed) return;
    syncedModelTokenRef.current = trimmed;
    void refreshModelConfig(trimmed);
  }, [debugToken, refreshModelConfig]);

  const world = session?.world_view;
  const reader = session?.reader;
  const visibleStories = useMemo(() => filterFlagshipStories(stories), [stories]);
  const effectiveSelectedStoryId = useMemo(() => {
    if (visibleStories.some((s) => s.id === selectedStoryId)) return selectedStoryId;
    return visibleStories[0]?.id || selectedStoryId;
  }, [visibleStories, selectedStoryId]);
  const activeLandingStory =
    visibleStories.find((s) => s.id === effectiveSelectedStoryId) ?? visibleStories[0];
  const place = cleanStoryTitle(reader?.place || activeLandingStory?.title || '冒险', activeLandingStory?.id);
  const storyTitleById = useMemo(
    () =>
      Object.fromEntries(
        stories.map((story) => [story.id, cleanStoryTitle(story.title, story.id)]),
      ),
    [stories],
  );
  const inGameView = Boolean(world && session?.session_id && !showMainMenu);
  let storyTheme: string | undefined;
  if (inGameView && world && session?.session_id) {
    storyTheme = resolveStoryTheme(reader?.theme, session.story_id);
  } else if (activeLandingStory) {
    const sameAsSession = !session?.story_id || activeLandingStory.id === session.story_id;
    storyTheme = resolveStoryTheme(
      activeLandingStory.theme || (sameAsSession ? reader?.theme : undefined),
      activeLandingStory.id,
    );
  } else {
    storyTheme = resolveStoryTheme(reader?.theme, session?.story_id);
  }

  useEffect(() => {
    if (storyTheme) {
      document.documentElement.dataset.storyTheme = storyTheme;
    } else {
      delete document.documentElement.dataset.storyTheme;
    }
    return () => {
      delete document.documentElement.dataset.storyTheme;
    };
  }, [storyTheme]);

  const activeInspectorOpen = devMode && inspectorOpen;
  const activeModal = !devMode && modal === 'models' ? null : modal;
  const desktopSidebarVisible =
    viewportWidth >= 1080 && (!activeInspectorOpen || viewportWidth >= 1620);

  const suggestions = useMemo(() => buildSuggestedActions(world), [world]);

  const handleObservedModelCalls = useCallback((calls: TraceModelCallItem[]) => {
    setObservedModels((prev) => {
      const next: ObservedModelsMap = { ...prev };
      let changed = false;
      for (const call of calls) {
        if (
          (call.role === 'dm' || call.role === 'npc' || call.role === 'narrator') &&
          call.model
        ) {
          const roleKey = call.role as ModelRoleKey;
          if (next[roleKey] !== call.model) {
            next[roleKey] = call.model;
            changed = true;
          }
        }
      }
      return changed ? next : prev;
    });
  }, []);

  const effectiveObservedModels = useMemo<ObservedModelsMap>(() => {
    const merged: ObservedModelsMap = { ...observedModels };
    for (const trace of Object.values(sseTraces)) {
      for (const call of trace.model_calls) {
        if (
          (call.role === 'dm' || call.role === 'npc' || call.role === 'narrator') &&
          call.model
        ) {
          merged[call.role as ModelRoleKey] = call.model;
        }
      }
    }
    return merged;
  }, [observedModels, sseTraces]);

  const isOpenTrpg = world?.mode === 'open_trpg';
  const mastheadModelBadge = useMemo(
    () => buildMastheadModelBadge(modelConfig.data, effectiveObservedModels, isOpenTrpg),
    [modelConfig.data, effectiveObservedModels, isOpenTrpg],
  );

  useEffect(() => {
    if (world?.title) {
      document.title = `${cleanStoryTitle(world.title, session?.story_id)} · 暗夜冒险剧场`;
    } else if (activeLandingStory) {
      document.title = `${cleanStoryTitle(activeLandingStory.title, activeLandingStory.id)} · 暗夜冒险剧场`;
    } else if (reader) {
      document.title = `${cleanStoryTitle(reader.title)} · 暗夜冒险剧场`;
    }
  }, [world?.title, session?.story_id, activeLandingStory, reader]);

  useEffect(() => {
    if (follow.current && scrollRef.current) {
      scrollRef.current.scrollTop = latestTop(scrollRef.current);
    }
  }, [messages, session?.session_id, turnDiffs, latestTop]);

  const toggleAudio = useCallback(() => {
    setAudioEnabled((prev) => setTabletopAudioEnabled(!prev));
  }, []);

  // Subtle procedural tabletop SFX for newly arriving dice rolls and reaction windows
  useEffect(() => {
    if (prevMsgCountRef.current === null) {
      prevMsgCountRef.current = messages.length;
      return;
    }
    if (messages.length > prevMsgCountRef.current) {
      const added = messages.slice(prevMsgCountRef.current);
      const rolls = added.flatMap((line) => line.rolls ?? []);
      if (rolls.length > 0) {
        if (rolls.some((r) => r.outcome === 'crit')) {
          playCrit();
        } else if (rolls.some((r) => r.outcome === 'fumble')) {
          playFumble();
        } else {
          playDiceRoll();
        }
      }
    }
    prevMsgCountRef.current = messages.length;
  }, [messages]);

  const activePendingId = world?.dnd5e?.pending?.pending_id ?? null;
  useEffect(() => {
    if (activePendingId && activePendingId !== prevPendingIdRef.current) {
      playPendingAlert();
    }
    prevPendingIdRef.current = activePendingId;
  }, [activePendingId]);

  const openArchives = () => {
    setModal('archive');
    void refreshArchives();
  };

  const openMainMenu = () => {
    if (busy) return;
    setModal(null);
    setInspectorOpen(false);
    setShowMainMenu(true);
    void refreshArchives();
  };

  const replaceDraftAction = (text: string) => {
    setModal(null);
    setDraft(text);
    requestAnimationFrame(() => {
      const el = inputRef.current;
      if (!el) return;
      el.focus();
      const len = el.value.length;
      el.setSelectionRange(len, len);
    });
  };

  const prefillAction = (text: string) => {
    setModal(null);
    setDraft((current) => {
      const trimmed = current.trim();
      if (!trimmed) return text;
      if (trimmed.includes(text)) return current;
      return `${trimmed}\n${text}`;
    });
    requestAnimationFrame(() => {
      const el = inputRef.current;
      if (!el) return;
      el.focus();
      const len = el.value.length;
      el.setSelectionRange(len, len);
    });
  };

  const executeAction = async (input: TurnActionInput) => {
    if (busy || archiveChanged) return;
    if ('player_text' in input && !input.player_text.trim()) return;
    if ('action_id' in input && !input.action_id.trim()) return;

    setModal(null);
    if ('player_text' in input) {
      setDraft('');
    }
    follow.current = true;
    setNearBottom(true);
    const ok = await sendTurn(input);
    if (!ok && 'player_text' in input) {
      setDraft(input.player_text.trim());
    }
  };

  const selectArchiveOrStart = async (
    dialogueId?: string,
    storyIdOverride?: string,
    classIdOverride?: string,
    companionIdOverride?: string | null,
  ) => {
    const targetStoryId = storyIdOverride || effectiveSelectedStoryId || undefined;
    const activeStory =
      visibleStories.find((s) => s.id === targetStoryId) ??
      stories.find((s) => s.id === targetStoryId);
    const presets = activeStory?.character_presets ?? [];
    const companions = activeStory?.companion_presets ?? [];
    const targetClassId =
      !dialogueId && presets.length > 0
        ? classIdOverride || (presets.some((p) => p.id === selectedClassId) ? selectedClassId : presets[0].id)
        : undefined;
    const rawCompanionId =
      companionIdOverride !== undefined ? companionIdOverride : selectedCompanionId;
    const targetCompanionId =
      !dialogueId && companions.length > 0 && rawCompanionId && companions.some((c) => c.id === rawCompanionId)
        ? rawCompanionId
        : undefined;
    const chosenPreset = targetClassId ? presets.find((p) => p.id === targetClassId) : undefined;
    const chosenCompanion = targetCompanionId
      ? companions.find((c) => c.id === targetCompanionId)
      : undefined;
    const cleanBaseTitle = cleanStoryTitle(activeStory?.title || place, activeStory?.id);
    const defaultLabel =
      chosenPreset && (chosenPreset.id !== 'wizard' || chosenCompanion)
        ? `${cleanBaseTitle} · ${chosenPreset.class_name}${chosenPreset.name}${chosenCompanion ? `+${chosenCompanion.name}` : ''}`
        : cleanBaseTitle;
    const ok = await startSession(
      dialogueId
        ? {
            dialogue_id: dialogueId,
            ...(storyIdOverride ? { story_id: storyIdOverride } : {}),
          }
        : {
            session_name: customName.trim() || archiveName(defaultLabel),
            ...(targetStoryId ? { story_id: targetStoryId } : {}),
            ...(targetClassId ? { class_id: targetClassId } : {}),
            ...(targetCompanionId ? { companion_id: targetCompanionId } : {}),
          },
    );
    if (ok) {
      setDraft('');
      setCustomName('');
      setModal(null);
      setShowMainMenu(false);
      setSelectedInspectTurn(null);
      follow.current = true;
      setNearBottom(true);
      requestAnimationFrame(() => {
        if (scrollRef.current) scrollRef.current.scrollTop = latestTop(scrollRef.current);
      });
    }
  };

  const submitDraft = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!draft.trim() || busy || archiveChanged) return;
    const action = draft;
    setDraft('');
    follow.current = true;
    setNearBottom(true);
    if (!(await sendTurn({ player_text: action }))) setDraft(action);
  };

  const handleInspectTurn = (turn: number) => {
    setSelectedInspectTurn(turn);
    setInspectorOpen(true);
  };

  const archiveDialog = activeModal === 'archive' && (
    <Modal title="存档与剧本" close={() => setModal(null)}>
      <form
        className={styles.newArchiveTop}
        onSubmit={(e) => {
          e.preventDefault();
          void selectArchiveOrStart();
        }}
      >
        <div className={styles.newArchiveHead}>
          <label htmlFor="archive-name">新建存档 / 切换剧本</label>
          {inGameView && (
            <button
              type="button"
              className={styles.menuShortcutBtn}
              onClick={openMainMenu}
              disabled={busy || loading}
            >
              <Home size={13} />
              回到主菜单
            </button>
          )}
        </div>
        {visibleStories.length > 1 && (
          <div className={styles.storySelectRow}>
            <span>选择篇章</span>
            <select
              aria-label="选择篇章"
              value={effectiveSelectedStoryId || visibleStories[0]?.id || ''}
              onChange={(e) => setSelectedStoryId(e.target.value)}
            >
              {visibleStories.map((story) => (
                <option key={story.id} value={story.id}>
                  {cleanStoryTitle(story.title, story.id)}
                </option>
              ))}
            </select>
          </div>
        )}
        {(() => {
          const modalStory = visibleStories.find(
            (s) => s.id === (effectiveSelectedStoryId || visibleStories[0]?.id),
          );
          const presets = modalStory?.character_presets ?? [];
          if (presets.length <= 1) return null;
          const activeId = presets.some((p) => p.id === selectedClassId) ? selectedClassId : presets[0].id;
          return (
            <>
              <div className={styles.storySelectRow}>
                <span>选择职业</span>
                <select
                  aria-label="选择职业"
                  value={activeId}
                  onChange={(e) => setSelectedClassId(e.target.value)}
                  data-testid="modal-class-select"
                >
                  {presets.map((preset) => (
                    <option key={preset.id} value={preset.id}>
                      {preset.name}（{preset.class_name}）
                    </option>
                  ))}
                </select>
              </div>
              {(modalStory?.companion_presets?.length ?? 0) > 0 && (
                <div className={styles.storySelectRow}>
                  <span>同行战友</span>
                  <select
                    aria-label="同行战友"
                    value={selectedCompanionId ?? ''}
                    onChange={(e) => setSelectedCompanionId(e.target.value || null)}
                    data-testid="modal-companion-select"
                  >
                    <option value="">单人独行（无战友）</option>
                    {modalStory!.companion_presets!.map((comp) => (
                      <option key={comp.id} value={comp.id}>
                        {comp.name}（{comp.role_label || comp.class_name}）
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </>
          );
        })()}
        <div className={styles.newArchiveRow}>
          <input
            id="archive-name"
            value={customName}
            maxLength={64}
            onChange={(e) => setCustomName(e.target.value)}
            placeholder="存档名称（可选）"
            autoComplete="off"
          />
          <button className={styles.primary} disabled={busy || loading}>
            <PlusCircle size={15} />
            新建开始
            <ArrowRight size={14} />
          </button>
        </div>
      </form>
      <div className={styles.archivesSection}>
        <div className={styles.archivesSectionHead}>已有存档</div>
        <div className={styles.archivesScroll}>
          <ArchivesList
            items={archives}
            loading={archivesLoading}
            error={archiveError}
            currentId={session?.session_id}
            storyTitleById={storyTitleById}
            busy={busy || loading}
            open={(id, storyId) => {
              void selectArchiveOrStart(id, storyId);
            }}
            refresh={refreshArchives}
          />
        </div>
      </div>
      {devMode && (
        <div className={styles.devToggleRow}>
          <div className={styles.devToggleInfo}>
            <span className={styles.devToggleTitle}>
              <Wrench size={13} />
              开发者工具
            </span>
            <span className={styles.devToggleHint}>
              模型路由与导演透视（快捷键 Ctrl+Shift+D）
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={devMode}
            className={`${styles.devToggleBtn} ${devMode ? styles.devToggleBtnOn : ''}`}
            onClick={toggleDevMode}
          >
            {devMode ? '已开启' : '已关闭'}
          </button>
        </div>
      )}
      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}
    </Modal>
  );

  const modelsDialog = activeModal === 'models' && (
    <ModelConfigModal
      data={modelConfig.data}
      status={modelConfig.status}
      loading={modelConfig.loading}
      saving={modelConfig.saving}
      probingRole={modelConfig.probingRole}
      probeResults={modelConfig.probeResults}
      statusMessage={modelConfig.statusMessage}
      errorMessage={modelConfig.errorMessage}
      observedModels={effectiveObservedModels}
      debugToken={debugToken}
      onSaveDebugToken={setDebugToken}
      onClearDebugToken={clearDebugToken}
      onRefresh={modelConfig.refresh}
      onSave={modelConfig.save}
      onProbe={modelConfig.probe}
      onClose={() => setModal(null)}
    />
  );

  if (!inGameView || !world || !session?.session_id) {
    const activeSessionSummary =
      world && session?.session_id
        ? {
            title: cleanStoryTitle(world.title, session.story_id),
            location: world.location.name,
            time: world.time,
          }
        : null;
    return (
      <>
        <LandingView
          reader={reader}
          storyTheme={storyTheme}
          devMode={devMode}
          stories={visibleStories}
          selectedStoryId={effectiveSelectedStoryId}
          onSelectStory={setSelectedStoryId}
          loading={loading}
          busy={busy}
          error={error}
          archives={archives}
          archivesLoading={archivesLoading}
          archiveError={archiveError}
          currentSessionId={session?.session_id}
          activeSessionSummary={activeSessionSummary}
          storyTitleById={storyTitleById}
          onReturnToGame={activeSessionSummary ? () => setShowMainMenu(false) : undefined}
          selectedClassId={selectedClassId}
          onSelectClass={setSelectedClassId}
          selectedCompanionId={selectedCompanionId}
          onSelectCompanion={setSelectedCompanionId}
          onStartNew={(storyId, classId, companionId) => {
            void selectArchiveOrStart(undefined, storyId, classId, companionId);
          }}
          onOpenArchive={(id, storyId) => {
            void selectArchiveOrStart(id, storyId);
          }}
          onRefreshArchives={refreshArchives}
          onOpenArchivesModal={openArchives}
          onOpenModelsModal={() => setModal('models')}
        />
        {archiveDialog}
        {modelsDialog}
      </>
    );
  }

  const effectiveThemeAttr = storyTheme;
  const isDeadlineStage = Boolean(!world.finished && world.deadline_choice);
  const inCombat = Boolean(!world.finished && world.combat?.encounter);
  const emberFogHeight = effectiveThemeAttr === 'ember_road' ? getEmberFogHeightPercent(world) : 0;
  const notebookTitle =
    reader?.notebook_title ||
    (effectiveThemeAttr === 'ember_road' ? '驿路手记' : '现场手记');

  return (
    <div className={styles.reader} data-story-theme={effectiveThemeAttr}>
      {isDeadlineStage && (
        <div
          className={styles.searchlightSweep}
          data-testid="deadline-searchlight-sweep"
          aria-hidden="true"
        />
      )}
      <header className={`${styles.masthead} ${devMode ? styles.mastheadDev : ''}`}>
        <div className={styles.mastheadBrand}>
          <h1 className={effectiveThemeAttr === 'night_train' ? styles.emergencyLampTitle : ''}>
            {effectiveThemeAttr === 'night_train' ? (
              <TrainFront size={22} className={styles.nightTrainIcon} />
            ) : (
              <FlameKindling size={22} />
            )}
            <span>{cleanStoryTitle(world.title, session.story_id)}</span>
            {effectiveThemeAttr === 'night_train' && (
              <span className={styles.emergencyDot} aria-hidden="true" />
            )}
          </h1>
          {devMode && (
            <span className={styles.devBadge} data-testid="dev-mode-badge" title="当前为开发者模式视图">
              DEV
            </span>
          )}
          {devMode && (
            <button
              type="button"
              className={`${styles.modelPill} ${mastheadModelBadge.isDual ? styles.modelPillDual : ''}`}
              title={mastheadModelBadge.title}
              aria-label={mastheadModelBadge.ariaLabel}
              onClick={() => setModal('models')}
            >
              {mastheadModelBadge.isDual ? (
                <>
                  <span className={styles.pillRole}>DM</span>
                  <span className={styles.pillCode}>{mastheadModelBadge.dmShort}</span>
                  <span className={styles.pillSep} aria-hidden="true">
                    ·
                  </span>
                  <span className={styles.pillRole}>NPC</span>
                  <span className={styles.pillCode}>{mastheadModelBadge.npcShort}</span>
                </>
              ) : (
                <span className={styles.pillSingle}>{mastheadModelBadge.singleText}</span>
              )}
            </button>
          )}
        </div>

        <nav className={styles.nav} aria-label="工作台操作">
          <button
            type="button"
            onClick={openMainMenu}
            disabled={busy}
            data-testid="back-to-menu-btn"
            title="回到主菜单，切换剧本或新建存档"
          >
            <Home size={16} />
            主菜单
          </button>
          <button
            type="button"
            className={`${styles.notesBtn} ${activeInspectorOpen ? styles.showNotesOnDesktop : ''}`}
            onClick={() => setModal('notes')}
          >
            <Compass size={16} />
            手记
          </button>
          {devMode && (
            <>
              <button type="button" onClick={() => setModal('models')}>
                <SlidersHorizontal size={16} />
                模型
              </button>
              <button
                type="button"
                className={activeInspectorOpen ? styles.navActive : ''}
                aria-pressed={activeInspectorOpen}
                onClick={() => setInspectorOpen((v) => !v)}
              >
                <ScanEye size={16} />
                导演透视
              </button>
            </>
          )}
          <button
            type="button"
            className={`${styles.audioBtn} ${audioEnabled ? styles.audioBtnOn : ''}`}
            onClick={toggleAudio}
            aria-pressed={audioEnabled}
            data-testid="audio-toggle-btn"
            title={audioEnabled ? '桌游声效已开启（点击静音）' : '桌游声效已静音（点击开启合成音效）'}
          >
            {audioEnabled ? <Volume2 size={16} aria-hidden="true" /> : <VolumeX size={16} aria-hidden="true" />}
            <span className={styles.audioLabel}>{audioEnabled ? '音效开' : '静音'}</span>
          </button>
          <button type="button" onClick={openArchives} disabled={busy}>
            <FolderOpen size={16} />
            存档
          </button>
        </nav>
      </header>

      <div
        className={`${styles.readerLayout} ${activeInspectorOpen ? styles.layoutWithInspector : ''}`}
      >
        <main className={`${styles.story} ${inCombat ? styles.storyInCombat : ''}`}>
          <SceneStatusBar
            playerName={session.player_name || '旅人'}
            world={world}
            busy={busy}
            onPrefillNpc={prefillAction}
          />
          {world.mode === 'dnd5e' && world.dnd5e && (
            <DndStatusHud
              dnd={world.dnd5e}
              locationName={world.location.name}
              busy={busy || Boolean(world.dnd5e.pending)}
              dockedInSidebar={desktopSidebarVisible}
              oilName={heldOilName(world.inventory)}
              hasThievesTools={world.inventory.some((item) => item.name.includes('盗贼工具'))}
              hasHealingPotion={world.inventory.some(
                (item) =>
                  item.id === 'healing_potion' ||
                  (item.name.includes('治疗药水') && !item.name.includes('强效')),
              )}
              hasGreaterHealingPotion={world.inventory.some(
                (item) =>
                  item.id === 'greater_healing_potion' || item.name.includes('强效治疗药水'),
              )}
              onPrefillCommand={world.finished ? undefined : replaceDraftAction}
              onEndTurn={() => {
                void executeAction({
                  action_id: 'dnd5e_end_turn',
                  display_text: '结束本回合',
                });
              }}
            />
          )}
          <div className={styles.readingViewport}>
            {emberFogHeight > 0 && (
              <div
                className={styles.emberFogVeil}
                style={{ height: `${emberFogHeight}%` }}
                data-testid="ember-fog-veil"
                aria-hidden="true"
              />
            )}
            <StoryTranscript
              scrollRef={scrollRef}
              endingRef={endingRef}
              onScroll={() => {
                if (!scrollRef.current) return;
                const node = scrollRef.current;
                follow.current = latestTop(node) - node.scrollTop < 75;
                setNearBottom(follow.current);
              }}
              nearBottom={nearBottom}
              onJumpLatest={() => {
                if (scrollRef.current) {
                  scrollRef.current.scrollTop = latestTop(scrollRef.current);
                }
              }}
              playerName={session.player_name || '旅人'}
              reader={reader}
              world={world}
              messages={messages}
              busy={busy}
              statusText={statusText}
              turnDiffs={turnDiffs}
              devMode={devMode}
              selectedInspectTurn={selectedInspectTurn}
              inspectorOpen={activeInspectorOpen}
              onInspectTurn={handleInspectTurn}
              onPrefillCommand={world.finished ? undefined : replaceDraftAction}
            />
          </div>

          {world.mode === 'dnd5e' && world.dnd5e?.pending && (
            <PendingReactionBanner
              pending={world.dnd5e.pending}
              busy={busy}
              onSelectOption={(opt) => {
                void executeAction({
                  action_id: `dnd5e_pending:${world.dnd5e!.pending!.pending_id}:${opt.option_id}`,
                  display_text: opt.label,
                });
              }}
            />
          )}

          <ActionComposer
            inputRef={inputRef}
            draft={draft}
            onDraftChange={setDraft}
            onSubmit={submitDraft}
            onPrefillSuggestion={prefillAction}
            onExecuteAction={(input) => {
              void executeAction(input);
            }}
            suggestions={suggestions}
            busy={busy || Boolean(world.mode === 'dnd5e' && world.dnd5e?.pending)}
            error={error}
            archiveChanged={archiveChanged}
            onReloadArchive={() => {
              if (session.session_id) void selectArchiveOrStart(session.session_id);
            }}
            onRestart={() => {
              void selectArchiveOrStart();
            }}
            world={world}
            reader={reader}
          />
        </main>

        <aside
          className={`${styles.sidebar} ${activeInspectorOpen ? styles.sidebarHiddenWhenInspect : ''} ${
            isDeadlineStage ? styles.sidebarDimmed : ''
          }`}
          aria-label={notebookTitle}
          data-deadline-dimmed={isDeadlineStage ? 'true' : undefined}
        >
          <div className={styles.sideTitle}>
            <ScrollText size={16} />
            {notebookTitle}
          </div>
          <NotebookSidebar
            world={world}
            busy={busy}
            storyTheme={effectiveThemeAttr}
            showDockedHudCards={desktopSidebarVisible}
            onReplaceCommand={world.finished ? undefined : replaceDraftAction}
            onPrefillAction={prefillAction}
            onExecuteAction={(input) => {
              void executeAction(input);
            }}
          />
        </aside>

        {activeInspectorOpen && (
          <div className={styles.inspectorSlot}>
            <InspectorDrawer
              open={activeInspectorOpen}
              onClose={() => setInspectorOpen(false)}
              sessionId={session.session_id}
              selectedTurn={selectedInspectTurn}
              onSelectTurn={setSelectedInspectTurn}
              world={world}
              messages={messages}
              turnCounter={session.turn_counter}
              sseTraces={sseTraces}
              debugToken={debugToken}
              onSaveDebugToken={setDebugToken}
              onClearDebugToken={clearDebugToken}
              onObservedModelCalls={handleObservedModelCalls}
              modelConfigData={modelConfig.data}
              modelConfigLoading={modelConfig.loading}
              onRefreshModelConfig={modelConfig.refresh}
            />
          </div>
        )}
      </div>

      {activeModal === 'notes' && (
        <Modal title={notebookTitle} close={() => setModal(null)}>
          <NotebookSidebar
            world={world}
            busy={busy}
            storyTheme={effectiveThemeAttr}
            showDockedHudCards={false}
            onReplaceCommand={world.finished ? undefined : replaceDraftAction}
            onPrefillAction={prefillAction}
            onExecuteAction={(input) => {
              void executeAction(input);
            }}
          />
        </Modal>
      )}
      {archiveDialog}
      {modelsDialog}
    </div>
  );
}

function App() {
  const [softDemoOpen, setSoftDemoOpen] = useState(() => {
    if (typeof window === 'undefined') return false;
    return new URLSearchParams(window.location.search).get('demo') === 'soft-adjudication';
  });

  const exitSoftAdjudicationDemo = useCallback(() => {
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      url.searchParams.delete('demo');
      window.history.replaceState({}, '', url.toString());
    }
    setSoftDemoOpen(false);
  }, []);

  if (softDemoOpen) {
    return <SoftAdjudicationDemo onExit={exitSoftAdjudicationDemo} />;
  }

  return <GameApp />;
}

export default App;
