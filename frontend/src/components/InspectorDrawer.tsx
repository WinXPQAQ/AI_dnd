import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  Cpu,
  Eye,
  GitCompareArrows,
  KeyRound,
  Layers,
  Loader2,
  MapPin,
  Play,
  RefreshCw,
  ScanEye,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import {
  ApiAuthError,
  ApiHttpError,
  ApiNotAvailableError,
  fetchTurnTrace,
  readableError,
  replayTurn,
} from '../api/client';
import { resolveRolePresetId } from '../hooks/useModelConfig';
import type {
  DevModelsResponse,
  DialogueLine,
  ModelRoleKey,
  NarratorMode,
  TraceCueItem,
  TraceEventItem,
  TraceModelCallItem,
  TurnReplayResult,
  TurnTraceV1,
  WorldView,
} from '../types';
import { createSampleV1Trace } from '../utils/defaultPresets';
import { summarizeTraceRoleModels } from '../utils/modelDisplay';
import styles from './InspectorDrawer.module.css';

type SectionFilter = 'all' | 'events' | 'cues' | 'model_calls' | 'replay';
type FetchStatus = 'idle' | 'loading' | 'live' | 'auth_error' | 'unavailable' | 'error';

interface InspectorDrawerProps {
  open: boolean;
  onClose: () => void;
  sessionId: string | null;
  selectedTurn: number | null;
  onSelectTurn: (turn: number) => void;
  world: WorldView;
  messages: DialogueLine[];
  turnCounter: number;
  sseTraces: Record<number, TurnTraceV1>;
  debugToken: string;
  onSaveDebugToken: (token: string) => void;
  onClearDebugToken: () => void;
  onObservedModelCalls: (calls: TraceModelCallItem[]) => void;
  modelConfigData: DevModelsResponse | null;
  modelConfigLoading: boolean;
  onRefreshModelConfig: (debugToken: string) => Promise<DevModelsResponse | null>;
}

const KNOWN_EVENT_LABELS: Record<string, string> = {
  dm_steps: 'DM 裁定步骤',
  speaker_authorized: '授权发言者',
  fact_committed: '已落账事实',
  fact_witnessed: '目击事实落账',
  fact_relayed: '转述事实记录',
  fact_verified: '核验事实确认',
  world_clock_advanced: '世界时钟推进',
  location_changed: '位置变更',
  item_transferred: '物品流转',
  npc_entered: '人物入场',
  npc_left: '人物离场',
  action_rejected: '动作被规则驳回',
  dm_tool_call: 'DM 工具调用',
  npc_autonomous_action: 'NPC 自主行动',
  clock_delta_adjudicated: 'DM 时钟裁定',
};

const KNOWN_CUE_REASONS: Record<string, string> = {
  actor_unavailable: '角色不在场或不在本轮裁定许可的听众/发言者范围内',
  fact_unavailable: '引用了该 NPC 无权知晓或禁止向当前听众披露的事实',
  unsupported_cue: '不受支持的导演提示类型或结构',
};

function roleBadgeInfo(role: string) {
  switch (role) {
    case 'dm':
      return { label: 'DM 导演', className: styles.roleDm };
    case 'npc':
      return { label: 'NPC 独立窗口', className: styles.roleNpc };
    case 'narrator':
      return { label: 'NARRATOR 旁白', className: styles.roleNarrator };
    default:
      return { label: role.toUpperCase(), className: styles.roleOther };
  }
}

function extraEventFields(item: TraceEventItem): [string, string][] {
  const result: [string, string][] = [];
  for (const [key, value] of Object.entries(item)) {
    if (key === 'kind' || key === 'actor_id' || value === undefined) continue;
    const formatted =
      typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
        ? String(value)
        : JSON.stringify(value);
    result.push([key, formatted]);
  }
  return result;
}

const REPLAY_ROLE_LABELS: { key: ModelRoleKey; label: string }[] = [
  { key: 'dm', label: 'DM 导演' },
  { key: 'npc', label: 'NPC 对白' },
  { key: 'narrator', label: '旁白 Narrator' },
];

interface ExtractedTurnContent {
  playerText: string;
  narrationLines: DialogueLine[];
  npcLines: DialogueLine[];
}

function extractTurnContent(messages: DialogueLine[], turn: number | null): ExtractedTurnContent {
  if (!turn || turn < 1) {
    return { playerText: '', narrationLines: [], npcLines: [] };
  }
  let current = 0;
  let playerText = '';
  const narrationLines: DialogueLine[] = [];
  const npcLines: DialogueLine[] = [];

  for (const line of messages) {
    if (line.kind === 'player') {
      current += 1;
      if (current === turn) {
        playerText = line.text;
      } else if (current > turn) {
        break;
      }
      continue;
    }
    if (current === turn) {
      if (line.kind === 'dm') {
        narrationLines.push(line);
      } else if (line.kind === 'npc') {
        npcLines.push(line);
      }
    }
  }
  return { playerText, narrationLines, npcLines };
}

interface TraceMetricsSummary {
  modelsLabel: string;
  totalDurationMs: number;
  firstTextMs: number | null;
  cuesTotal: number;
  cuesRejected: number;
  guardrailLabel: string;
  guardrailAlert: boolean;
}

function turnDurationMs(trace: TurnTraceV1) {
  // Public model calls can omit off-scene work and retries.
  return trace.budget?.turn_ms ?? trace.model_calls.reduce((sum, c) => sum + (c.duration_ms || 0), 0);
}

function summarizeTraceMetrics(trace: TurnTraceV1 | null): TraceMetricsSummary | null {
  if (!trace) return null;
  const calls = trace.model_calls;
  const totalDurationMs = turnDurationMs(trace);

  const activeModels = calls
    .filter((c) => c.model && c.model !== 'rule-engine')
    .map((c) => `${c.role}:${c.model}`);
  const uniqueModels = Array.from(new Set(activeModels));
  const modelsLabel =
    uniqueModels.length > 0
      ? uniqueModels.join(' / ')
      : calls.length > 0
        ? calls.map((c) => `${c.role}:${c.model}`).join(' / ')
        : 'rule-engine';

  const firstTextCandidates = calls
    .map((c) => c.first_text_ms)
    .filter((v): v is number => typeof v === 'number');
  const firstTextMs =
    firstTextCandidates.length > 0 ? Math.min(...firstTextCandidates) : null;

  const cuesTotal = trace.cues.length;
  const cuesRejected = trace.cues.filter((c) => c.decision === 'rejected').length;

  const guardrailStatuses = calls
    .map((c) => c.guardrail_status)
    .filter((s): s is string => Boolean(s));
  const guardrailAlert = guardrailStatuses.some(
    (s) => s !== 'passed' && s !== 'pass' && s !== 'ok' && s !== 'clean',
  );
  const guardrailLabel =
    guardrailStatuses.length > 0
      ? Array.from(new Set(guardrailStatuses)).join(' / ')
      : '无 NPC 护栏';

  return {
    modelsLabel,
    totalDurationMs,
    firstTextMs,
    cuesTotal,
    cuesRejected,
    guardrailLabel,
    guardrailAlert,
  };
}

function formatDeltaMs(baseMs: number | null | undefined, nextMs: number | null | undefined): string {
  if (typeof baseMs !== 'number' || typeof nextMs !== 'number') return '';
  const diff = nextMs - baseMs;
  if (diff === 0) return ' (±0 ms)';
  return diff > 0 ? ` (+${diff} ms)` : ` (${diff} ms)`;
}

function cueReasonText(reason?: string): string {
  if (!reason) return '未提供具体拒绝原因';
  return KNOWN_CUE_REASONS[reason] || reason;
}

export function InspectorDrawer({
  open,
  onClose,
  sessionId,
  selectedTurn,
  onSelectTurn,
  world,
  messages,
  turnCounter,
  sseTraces,
  debugToken,
  onSaveDebugToken,
  onClearDebugToken,
  onObservedModelCalls,
  modelConfigData,
  modelConfigLoading,
  onRefreshModelConfig,
}: InspectorDrawerProps) {
  const [tokenInput, setTokenInput] = useState(debugToken);
  const [filter, setFilter] = useState<SectionFilter>('all');
  const [sampleMode, setSampleMode] = useState(false);

  const [traceCache, setTraceCache] = useState<Record<string, TurnTraceV1>>({});
  const [fetchStatus, setFetchStatus] = useState<FetchStatus>('idle');
  const [fetchMessage, setFetchMessage] = useState('');
  const requestSeq = useRef(0);
  const tokenInputRef = useRef<HTMLInputElement>(null);

  // Replay panel state
  const [replayCustomText, setReplayCustomText] = useState('');
  const [replayNarratorMode, setReplayNarratorMode] = useState<NarratorMode>('template');
  const [replayRoles, setReplayRoles] = useState<Record<ModelRoleKey, string>>({
    dm: '',
    npc: '',
    narrator: '',
  });
  const [replayConfigDirty, setReplayConfigDirty] = useState(false);
  const [replayRunning, setReplayRunning] = useState(false);
  const [replayError, setReplayError] = useState('');
  const [replayResults, setReplayResults] = useState<
    Record<string, { result: TurnReplayResult; customUsed: boolean; narratorMode: NarratorMode }>
  >({});
  const fetchedModelsForToken = useRef<string | null>(null);

  useEffect(() => {
    setTokenInput(debugToken);
  }, [debugToken]);

  const availableTurns = useMemo(() => {
    if (turnCounter > 0) return Array.from({ length: turnCounter }, (_, i) => i + 1);
    return [];
  }, [turnCounter]);

  const effectiveTurn = useMemo(() => {
    if (selectedTurn && availableTurns.includes(selectedTurn)) return selectedTurn;
    return availableTurns.at(-1) ?? null;
  }, [selectedTurn, availableTurns]);

  const cacheKey = sessionId && effectiveTurn ? `${sessionId}:${effectiveTurn}` : '';
  const liveTrace =
    (cacheKey ? traceCache[cacheKey] ?? null : null) ||
    (effectiveTurn ? sseTraces[effectiveTurn] ?? null : null);

  const loadTrace = useCallback(
    async (sid: string, turn: number, token: string, force = false) => {
      const key = `${sid}:${turn}`;
      if (!force && traceCache[key]) {
        setFetchStatus('live');
        setFetchMessage('');
        setSampleMode(false);
        return;
      }

      const seq = ++requestSeq.current;
      setFetchStatus('loading');
      setFetchMessage('');
      try {
        const result = await fetchTurnTrace(sid, turn, token);
        if (seq !== requestSeq.current) return;
        setTraceCache((prev) => ({ ...prev, [key]: result }));
        setFetchStatus('live');
        setFetchMessage('');
        setSampleMode(false);
        if (result.model_calls.length > 0) {
          onObservedModelCalls(result.model_calls);
        }
      } catch (err) {
        if (seq !== requestSeq.current) return;
        if (err instanceof ApiAuthError) {
          setFetchStatus('auth_error');
          setFetchMessage(err.message);
        } else if (err instanceof ApiNotAvailableError) {
          setFetchStatus('unavailable');
          setFetchMessage(
            '当前后端尚未开启 Trace 接口（/api/session/traces 或 /api/dev/sessions/{session_id}/turns/{turn_counter}/trace）。',
          );
        } else {
          setFetchStatus('error');
          setFetchMessage(readableError(err));
        }
      }
    },
    [onObservedModelCalls, traceCache],
  );

  useEffect(() => {
    if (!open) return;
    if (!sessionId || !effectiveTurn || !debugToken.trim()) {
      setFetchStatus('idle');
      setFetchMessage('');
      return;
    }
    void loadTrace(sessionId, effectiveTurn, debugToken);
  }, [open, sessionId, effectiveTurn, debugToken, loadTrace]);

  // Auto-load server whitelist model presets when entering Replay tab with a valid token
  useEffect(() => {
    if (!open || filter !== 'replay') return;
    const cleaned = debugToken.trim();
    if (!cleaned || modelConfigData || modelConfigLoading) return;
    if (fetchedModelsForToken.current === cleaned) return;
    fetchedModelsForToken.current = cleaned;
    void onRefreshModelConfig(cleaned);
  }, [open, filter, debugToken, modelConfigData, modelConfigLoading, onRefreshModelConfig]);

  // Initialize replay dropdowns from loaded server presets unless user already customized them
  useEffect(() => {
    if (!modelConfigData || replayConfigDirty) return;
    setReplayNarratorMode(modelConfigData.narrator_mode);
    setReplayRoles({
      dm: resolveRolePresetId(modelConfigData, 'dm'),
      npc: resolveRolePresetId(modelConfigData, 'npc'),
      narrator: resolveRolePresetId(modelConfigData, 'narrator'),
    });
  }, [modelConfigData, replayConfigDirty]);

  // Clear custom prompt input & error when switching turn or archive
  useEffect(() => {
    setReplayCustomText('');
    setReplayError('');
  }, [sessionId, effectiveTurn]);

  const originalTurn = useMemo(
    () => extractTurnContent(messages, effectiveTurn),
    [messages, effectiveTurn],
  );

  if (!open) return null;

  const hasDebugToken = Boolean(debugToken.trim());
  const canShowSampleToggle = !liveTrace;
  const showingSample = canShowSampleToggle && sampleMode;
  const displayedTrace: TurnTraceV1 | null = liveTrace
    ? liveTrace
    : showingSample
      ? createSampleV1Trace(sessionId, effectiveTurn ?? turnCounter)
      : null;

  const showFilterTabs = Boolean(displayedTrace || availableTurns.length > 0);
  const currentReplayEntry = cacheKey ? replayResults[cacheKey] ?? null : null;
  const originalMetrics = summarizeTraceMetrics(liveTrace);
  const replayMetrics = summarizeTraceMetrics(currentReplayEntry?.result.trace ?? null);

  const handleRunReplay = async () => {
    if (!sessionId || !effectiveTurn || !hasDebugToken || replayRunning) return;
    setReplayRunning(true);
    setReplayError('');
    const rolesOverride: Partial<Record<ModelRoleKey, { preset_id: string }>> = {};
    for (const roleKey of ['dm', 'npc', 'narrator'] as ModelRoleKey[]) {
      const presetId = replayRoles[roleKey]?.trim();
      if (presetId) {
        rolesOverride[roleKey] = { preset_id: presetId };
      }
    }
    const trimmedCustom = replayCustomText.trim();
    try {
      const result = await replayTurn(
        {
          turn: effectiveTurn,
          session_id: sessionId,
          ...(trimmedCustom ? { player_text: trimmedCustom } : {}),
          override_config: {
            narrator_mode: replayNarratorMode,
            ...(Object.keys(rolesOverride).length > 0 ? { roles: rolesOverride } : {}),
          },
        },
        debugToken,
      );
      setReplayResults((prev) => ({
        ...prev,
        [`${sessionId}:${effectiveTurn}`]: {
          result,
          customUsed: Boolean(trimmedCustom),
          narratorMode: replayNarratorMode,
        },
      }));
    } catch (err) {
      if (err instanceof ApiAuthError) {
        setReplayError(`调试凭证无效或已失效（HTTP ${err.status}）：${err.message}`);
      } else if (err instanceof ApiHttpError && err.status === 409) {
        setReplayError(`存档状态冲突（HTTP 409）：${err.message}`);
      } else if (err instanceof ApiHttpError && err.status === 400) {
        setReplayError(`重放请求校验未通过（HTTP 400）：${err.message}`);
      } else if (err instanceof ApiNotAvailableError) {
        setReplayError('当前后端尚未部署 POST /api/turn/replay 接口。');
      } else {
        setReplayError(readableError(err));
      }
    } finally {
      setReplayRunning(false);
    }
  };

  const handleTokenSubmit = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = tokenInput.trim();
    if (cleaned === debugToken) {
      if (cleaned && sessionId && effectiveTurn) {
        void loadTrace(sessionId, effectiveTurn, cleaned, true);
      }
      return;
    }
    onSaveDebugToken(cleaned);
  };

  const handleClearToken = () => {
    setTokenInput('');
    onClearDebugToken();
    setTraceCache({});
    setReplayResults({});
    setReplayError('');
    fetchedModelsForToken.current = null;
    setFetchStatus('idle');
    setFetchMessage('');
  };

  const totalDurationMs = displayedTrace ? turnDurationMs(displayedTrace) : 0;

  const rejectedCount = displayedTrace
    ? displayedTrace.cues.filter((c) => c.decision === 'rejected').length
    : 0;

  const traceRoleSummary = displayedTrace
    ? summarizeTraceRoleModels(displayedTrace.model_calls)
    : null;

  return (
    <aside className={styles.drawer} aria-label="导演透视抽屉">
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className={styles.eyebrow}>
            <ScanEye size={14} />
            导演透视 · Trace v1
          </span>
          <h2>受控回合账本与请求投影</h2>
        </div>
        <button
          type="button"
          className={styles.closeBtn}
          aria-label="关闭导演透视"
          onClick={onClose}
        >
          <X size={18} />
        </button>
      </header>

      {/* Debug Token Bar (sessionStorage only, never hardcoded) */}
      <form className={styles.tokenBar} onSubmit={handleTokenSubmit}>
        <label className={styles.tokenLabel} htmlFor="inspector-debug-token">
          <KeyRound size={12} />
          <span>调试凭证</span>
        </label>
        <input
          ref={tokenInputRef}
          id="inspector-debug-token"
          type="password"
          className={styles.tokenInput}
          value={tokenInput}
          onChange={(e) => setTokenInput(e.target.value)}
          placeholder="输入 X-Debug-Token（仅存当前会话）"
          autoComplete="off"
          spellCheck={false}
        />
        <button
          type="submit"
          className={styles.tokenApplyBtn}
          disabled={!tokenInput.trim() || fetchStatus === 'loading'}
        >
          {fetchStatus === 'loading' ? <Loader2 size={12} className={styles.spin} /> : '拉取'}
        </button>
        {(debugToken || tokenInput) && (
          <button
            type="button"
            className={styles.tokenClearBtn}
            title="一键清除浏览器 sessionStorage 中的调试凭证"
            aria-label="清除调试凭证"
            onClick={handleClearToken}
          >
            <Trash2 size={12} />
          </button>
        )}
      </form>

      {/* Turn Selector Bar */}
      <div className={styles.turnBar}>
        <span className={styles.turnBarLabel}>回合</span>
        {availableTurns.length > 0 ? (
          <div className={styles.turnPills} role="tablist" aria-label="选择透视回合">
            {availableTurns.map((t) => (
              <button
                key={t}
                type="button"
                className={`${styles.turnPill} ${t === effectiveTurn ? styles.turnPillActive : ''}`}
                onClick={() => onSelectTurn(t)}
              >
                #{t}
              </button>
            ))}
          </div>
        ) : (
          <span className={styles.turnEmpty}>尚未发生行动回合</span>
        )}
        <div className={styles.turnBarRight}>
          {liveTrace && sessionId && effectiveTurn && (
            <button
              type="button"
              className={styles.iconMiniBtn}
              title="重新拉取该回合 Trace"
              disabled={fetchStatus === 'loading'}
              onClick={() => void loadTrace(sessionId, effectiveTurn, debugToken, true)}
            >
              <RefreshCw size={12} className={fetchStatus === 'loading' ? styles.spin : ''} />
            </button>
          )}
          {canShowSampleToggle && (
            <button
              type="button"
              className={`${styles.sampleToggleBtn} ${showingSample ? styles.sampleToggleActive : ''}`}
              aria-pressed={showingSample}
              onClick={() => setSampleMode((v) => !v)}
            >
              <Eye size={12} />
              {showingSample ? '关闭 v1 样例' : '查看 v1 样例'}
            </button>
          )}
        </div>
      </div>

      {/* Status / Sample Banner */}
      {showingSample && (
        <div className={styles.sampleBanner} role="status">
          <AlertTriangle size={13} />
          <span>
            <strong>契约样例（非真实数据）</strong>：仅用于评审 v1 Trace 结构，填入有效调试凭证后自动切为服务端实时数据。
          </span>
        </div>
      )}

      {!showingSample && fetchStatus === 'auth_error' && (
        <div className={styles.authBanner} role="alert">
          <ShieldAlert size={14} />
          <div>
            <strong>凭证校验未通过</strong>
            <span>{fetchMessage}</span>
          </div>
        </div>
      )}

      {!showingSample && (fetchStatus === 'unavailable' || fetchStatus === 'error') && (
        <div className={styles.noticeBanner} role="status">
          <AlertTriangle size={14} />
          <div>
            <strong>{fetchStatus === 'unavailable' ? '受控调试接口未开启' : '拉取失败'}</strong>
            <span>{fetchMessage}</span>
          </div>
        </div>
      )}

      {/* Trace Metadata Strip + Section Filter */}
      {displayedTrace && (
        <div className={styles.metaStrip}>
          <div className={styles.metaCell}>
            <span>来源</span>
            <strong className={showingSample ? styles.metaSample : styles.metaLive}>
              {showingSample
                ? 'v1 契约样例'
                : displayedTrace.source_endpoint === '/api/dev/trace'
                  ? '实时 Trace · /api/dev/.../trace'
                  : displayedTrace.source_endpoint === '/api/session/traces'
                    ? '实时 Trace · /api/session/traces'
                    : displayedTrace.source_endpoint === 'sse_complete'
                      ? '实时 Trace · SSE complete'
                      : '受控实时 Trace'}
            </strong>
          </div>
          <div className={styles.metaCell}>
            <span>回合 / 总耗时</span>
            <strong className={styles.monoStrong}>
              #{displayedTrace.turn_counter} · {totalDurationMs} ms
            </strong>
          </div>
          {displayedTrace.request_id && (
            <div className={styles.metaCellWide}>
              <span>request_id</span>
              <code className={styles.reqCode}>{displayedTrace.request_id}</code>
            </div>
          )}
          {traceRoleSummary && traceRoleSummary.chips.length > 0 && (
            <div className={styles.metaModelRow} aria-label="本回合角色模型调用概览">
              {traceRoleSummary.isDualModel && (
                <span className={styles.metaDualBadge}>双模型混跑</span>
              )}
              {traceRoleSummary.chips.map((chip) => (
                <span
                  key={chip.role}
                  className={`${styles.metaModelChip} ${
                    chip.role === 'dm'
                      ? styles.metaModelDm
                      : chip.role === 'npc'
                        ? styles.metaModelNpc
                        : styles.metaModelNarrator
                  }`}
                  title={`${chip.label}: ${chip.model} · 共 ${chip.callCount} 次调用 · 耗时 ${chip.totalDurationMs} ms${chip.minFirstTextMs !== null ? ` · 最快首字 ${chip.minFirstTextMs} ms` : ''}`}
                >
                  <strong>{chip.label}:</strong>
                  <code>{chip.model}</code>
                  {chip.minFirstTextMs !== null && (
                    <em className={styles.metaTtft}>· TTFT {chip.minFirstTextMs}ms</em>
                  )}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {showFilterTabs && (
        <nav className={styles.filterTabs} role="tablist" aria-label="Trace 契约分段与重放对比">
          <button
            type="button"
            role="tab"
            aria-selected={filter === 'all'}
            className={`${styles.filterBtn} ${filter === 'all' ? styles.filterActive : ''}`}
            onClick={() => setFilter('all')}
          >
            全部
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filter === 'events'}
            className={`${styles.filterBtn} ${filter === 'events' ? styles.filterActive : ''}`}
            onClick={() => setFilter('events')}
          >
            events
            {displayedTrace && <em className={styles.countDot}>{displayedTrace.events.length}</em>}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filter === 'cues'}
            className={`${styles.filterBtn} ${filter === 'cues' ? styles.filterActive : ''}`}
            onClick={() => setFilter('cues')}
          >
            cues
            {displayedTrace && (
              <em
                className={`${styles.countDot} ${rejectedCount > 0 ? styles.countDotAlert : ''}`}
              >
                {displayedTrace.cues.length}
              </em>
            )}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filter === 'model_calls'}
            className={`${styles.filterBtn} ${filter === 'model_calls' ? styles.filterActive : ''}`}
            onClick={() => setFilter('model_calls')}
          >
            model_calls
            {displayedTrace && (
              <em className={styles.countDot}>{displayedTrace.model_calls.length}</em>
            )}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filter === 'replay'}
            className={`${styles.filterBtn} ${styles.filterReplayBtn} ${
              filter === 'replay' ? styles.filterActive : ''
            }`}
            onClick={() => setFilter('replay')}
          >
            <GitCompareArrows size={12} />
            重放对比
          </button>
        </nav>
      )}

      {/* Main Scrollable Body */}
      <div className={styles.body}>
        {filter === 'replay' ? (
          <div className={styles.replayPanel}>
            {!hasDebugToken ? (
              <div className={styles.emptyTraceBox}>
                <KeyRound size={16} />
                <div>
                  <strong>需要调试凭证才能执行干跑重放</strong>
                  <p>
                    单回合模型 A/B 对比重放对接服务端受控接口 <code>POST /api/turn/replay</code>
                    ，需先在顶部密码框输入 <code>X-Debug-Token</code>。重放仅在内存快照执行，绝不修改正式存档。
                  </p>
                  <button
                    type="button"
                    className={styles.focusTokenBtn}
                    onClick={() => tokenInputRef.current?.focus()}
                  >
                    <KeyRound size={12} />
                    输入顶部调试凭证
                  </button>
                </div>
              </div>
            ) : !effectiveTurn ? (
              <div className={styles.sectionCard}>
                <p className={styles.quiet}>
                  当前存档尚未发生行动回合。请先推进至少 1 个回合，再选择历史回合执行模型对比重放。
                </p>
              </div>
            ) : (
              <>
                {/* Replay Parameters Card */}
                <section className={styles.sectionCard} aria-label="干跑重放参数">
                  <div className={styles.cardHead}>
                    <h3>
                      <GitCompareArrows size={14} className={styles.iconRust} />
                      回合 #{effectiveTurn} 重放参数（Dry-Run）
                    </h3>
                    <button
                      type="button"
                      className={styles.iconMiniBtn}
                      title="刷新服务端白名单模型预设"
                      disabled={modelConfigLoading}
                      onClick={() => {
                        setReplayConfigDirty(false);
                        void onRefreshModelConfig(debugToken);
                      }}
                    >
                      <RefreshCw size={12} className={modelConfigLoading ? styles.spin : ''} />
                    </button>
                  </div>

                  <div className={styles.replayOrigPrompt}>
                    <span className={styles.subLabel}>原回合输入</span>
                    <p>{originalTurn.playerText || liveTrace?.player_text || '（复用存档快照行动）'}</p>
                  </div>

                  <div className={styles.replayField}>
                    <label className={styles.subLabel} htmlFor="replay-custom-text">
                      微调测试输入（留空则复用原行动）
                    </label>
                    <textarea
                      id="replay-custom-text"
                      className={styles.replayTextarea}
                      rows={2}
                      value={replayCustomText}
                      onChange={(e) => setReplayCustomText(e.target.value)}
                      placeholder="留空即严格复用原回合行动与绑定快捷意图；输入新文本可测试不同问法…"
                    />
                  </div>

                  <div className={styles.replayField}>
                    <span className={styles.subLabel}>旁白模式（narrator_mode）</span>
                    <div className={styles.modeSwitchRow} role="radiogroup" aria-label="重放旁白模式">
                      <button
                        type="button"
                        role="radio"
                        aria-checked={replayNarratorMode === 'template'}
                        className={`${styles.modeSwitchBtn} ${
                          replayNarratorMode === 'template' ? styles.modeSwitchActive : ''
                        }`}
                        onClick={() => {
                          setReplayNarratorMode('template');
                          setReplayConfigDirty(true);
                        }}
                      >
                        template · 模板旁白
                      </button>
                      <button
                        type="button"
                        role="radio"
                        aria-checked={replayNarratorMode === 'llm'}
                        className={`${styles.modeSwitchBtn} ${
                          replayNarratorMode === 'llm' ? styles.modeSwitchActive : ''
                        }`}
                        onClick={() => {
                          setReplayNarratorMode('llm');
                          setReplayConfigDirty(true);
                        }}
                      >
                        llm · 模型旁白
                      </button>
                    </div>
                  </div>

                  <div className={styles.replayField}>
                    <div className={styles.presetHeadRow}>
                      <span className={styles.subLabel}>角色白名单预设（仅传 preset_id）</span>
                      {modelConfigLoading && (
                        <span className={styles.monoCount}>读取预设中…</span>
                      )}
                    </div>
                    <div className={styles.roleSelectGrid}>
                      {REPLAY_ROLE_LABELS.map(({ key, label }) => (
                        <label key={key} className={styles.roleSelectItem}>
                          <span>{label}</span>
                          <select
                            aria-label={`${label}重放模型预设`}
                            value={replayRoles[key]}
                            disabled={modelConfigLoading}
                            onChange={(e) => {
                              const value = e.target.value;
                              setReplayRoles((prev) => ({ ...prev, [key]: value }));
                              setReplayConfigDirty(true);
                            }}
                          >
                            <option value="">保持当前会话默认</option>
                            {(modelConfigData?.presets ?? []).map((preset) => (
                              <option key={preset.preset_id} value={preset.preset_id}>
                                {preset.label}
                                {preset.model ? ` (${preset.model})` : ''}
                              </option>
                            ))}
                          </select>
                        </label>
                      ))}
                    </div>
                  </div>

                  <div className={styles.replayActionRow}>
                    <button
                      type="button"
                      className={styles.replaySubmitBtn}
                      disabled={replayRunning}
                      onClick={() => void handleRunReplay()}
                    >
                      {replayRunning ? (
                        <>
                          <Loader2 size={14} className={styles.spin} />
                          正在干跑推演（不改动存档）…
                        </>
                      ) : (
                        <>
                          <Play size={14} />
                          干跑重放（不修改存档）
                        </>
                      )}
                    </button>
                  </div>

                  {replayError && (
                    <div className={styles.replayErrorBox} role="alert">
                      <ShieldAlert size={14} />
                      <span>{replayError}</span>
                    </div>
                  )}
                </section>

                {/* A/B Comparison Result Section */}
                {currentReplayEntry && (
                  <section className={styles.compareSection} aria-label="A/B 重放对照结果">
                    <div className={styles.dryRunStamp} role="status">
                      <ShieldCheck size={15} />
                      <span>
                        干跑完成 · 正式存档未改动（dry_run）
                      </span>
                      <code>
                        #{currentReplayEntry.result.turn} · {currentReplayEntry.narratorMode}
                      </code>
                    </div>

                    {/* Metrics Comparison Table */}
                    <div className={styles.sectionCard}>
                      <div className={styles.cardHead}>
                        <h3>
                          <Activity size={14} className={styles.iconSage} />
                          性能与门禁指标对照
                        </h3>
                        <span className={styles.monoCount}>原回合 vs 重放</span>
                      </div>

                      <div className={styles.metricsTable}>
                        <div className={styles.metricsHeader}>
                          <span>指标</span>
                          <span>原回合实录</span>
                          <span>重放输出</span>
                        </div>
                        <div className={styles.metricsLine}>
                          <span className={styles.metricsKey}>模型</span>
                          <code className={styles.metricsVal}>
                            {originalMetrics?.modelsLabel ?? '—'}
                          </code>
                          <code className={styles.metricsVal}>
                            {replayMetrics?.modelsLabel ?? '—'}
                          </code>
                        </div>
                        <div className={styles.metricsLine}>
                          <span className={styles.metricsKey}>总耗时</span>
                          <strong className={styles.metricsNum}>
                            {originalMetrics ? `${originalMetrics.totalDurationMs} ms` : '—'}
                          </strong>
                          <strong className={styles.metricsNum}>
                            {replayMetrics ? `${replayMetrics.totalDurationMs} ms` : '—'}
                            <em className={styles.deltaNote}>
                              {formatDeltaMs(
                                originalMetrics?.totalDurationMs,
                                replayMetrics?.totalDurationMs,
                              )}
                            </em>
                          </strong>
                        </div>
                        <div className={styles.metricsLine}>
                          <span className={styles.metricsKey}>首字耗时</span>
                          <strong className={styles.metricsNum}>
                            {originalMetrics && originalMetrics.firstTextMs !== null
                              ? `${originalMetrics.firstTextMs} ms`
                              : 'null'}
                          </strong>
                          <strong className={styles.metricsNum}>
                            {replayMetrics && replayMetrics.firstTextMs !== null
                              ? `${replayMetrics.firstTextMs} ms`
                              : 'null'}
                          </strong>
                        </div>
                        <div className={styles.metricsLine}>
                          <span className={styles.metricsKey}>cues 拦截</span>
                          <span
                            className={
                              originalMetrics && originalMetrics.cuesRejected > 0
                                ? styles.metricsWarn
                                : styles.metricsNormal
                            }
                          >
                            {originalMetrics
                              ? `${originalMetrics.cuesRejected} / ${originalMetrics.cuesTotal}`
                              : '—'}
                          </span>
                          <span
                            className={
                              replayMetrics && replayMetrics.cuesRejected > 0
                                ? styles.metricsWarn
                                : styles.metricsNormal
                            }
                          >
                            {replayMetrics
                              ? `${replayMetrics.cuesRejected} / ${replayMetrics.cuesTotal}`
                              : '—'}
                          </span>
                        </div>
                        <div className={styles.metricsLine}>
                          <span className={styles.metricsKey}>guardrail</span>
                          <span
                            className={
                              originalMetrics?.guardrailAlert
                                ? styles.metricsWarn
                                : styles.metricsOk
                            }
                          >
                            {originalMetrics?.guardrailLabel ?? '—'}
                          </span>
                          <span
                            className={
                              replayMetrics?.guardrailAlert
                                ? styles.metricsWarn
                                : styles.metricsOk
                            }
                          >
                            {replayMetrics?.guardrailLabel ?? '—'}
                          </span>
                        </div>
                      </div>
                    </div>

                    {/* Side-by-side Text Comparison */}
                    <div className={styles.abGrid}>
                      <article className={styles.abCard}>
                        <header className={styles.abCardHead}>
                          <strong>原回合实录</strong>
                          <span className={styles.abTagOrig}>已存档</span>
                        </header>
                        <div className={styles.abBody}>
                          <div className={styles.abBlock}>
                            <span className={styles.abBlockLabel}>旁白 / 裁定</span>
                            {originalTurn.narrationLines.length > 0 ? (
                              originalTurn.narrationLines.map((line, i) => (
                                <p key={`orig-dm-${i}`} className={styles.abNarration}>
                                  {line.text}
                                </p>
                              ))
                            ) : (
                              <p className={styles.quiet}>本回合无独立旁白段落。</p>
                            )}
                          </div>
                          <div className={styles.abBlock}>
                            <span className={styles.abBlockLabel}>NPC 台词</span>
                            {originalTurn.npcLines.length > 0 ? (
                              originalTurn.npcLines.map((line, i) => (
                                <div key={`orig-npc-${i}`} className={styles.abNpcQuote}>
                                  <strong>{line.speaker || 'NPC'}</strong>
                                  <p>{line.text}</p>
                                </div>
                              ))
                            ) : (
                              <p className={styles.quiet}>本回合无 NPC 发言。</p>
                            )}
                          </div>
                        </div>
                      </article>

                      <article className={`${styles.abCard} ${styles.abCardReplay}`}>
                        <header className={styles.abCardHead}>
                          <strong>重放输出</strong>
                          <div className={styles.abTagGroup}>
                            {currentReplayEntry.customUsed && (
                              <span className={styles.abTagCustom}>已微调输入</span>
                            )}
                            <span className={styles.abTagReplay}>Dry-Run</span>
                          </div>
                        </header>
                        <div className={styles.abBody}>
                          {currentReplayEntry.customUsed && (
                            <p className={styles.abCustomInputNote}>
                              测试输入：{currentReplayEntry.result.player_text}
                            </p>
                          )}
                          <div className={styles.abBlock}>
                            <span className={styles.abBlockLabel}>旁白 / 裁定</span>
                            {currentReplayEntry.result.narration ? (
                              <p className={styles.abNarration}>
                                {currentReplayEntry.result.narration}
                              </p>
                            ) : (
                              <p className={styles.quiet}>重放未输出独立旁白段落。</p>
                            )}
                          </div>
                          <div className={styles.abBlock}>
                            <span className={styles.abBlockLabel}>NPC 台词</span>
                            {currentReplayEntry.result.npc_lines.length > 0 ? (
                              currentReplayEntry.result.npc_lines.map((line, i) => (
                                <div key={`rep-npc-${i}`} className={styles.abNpcQuote}>
                                  <strong>{line.speaker}</strong>
                                  <p>{line.text}</p>
                                </div>
                              ))
                            ) : (
                              <p className={styles.quiet}>重放无 NPC 发言。</p>
                            )}
                          </div>
                        </div>
                      </article>
                    </div>

                    {/* Replay Model Calls Breakdown */}
                    {currentReplayEntry.result.trace.model_calls.length > 0 && (
                      <div className={styles.sectionCard}>
                        <div className={styles.cardHead}>
                          <h3>
                            <Cpu size={14} className={styles.iconAmber} />
                            重放模型调用明细
                          </h3>
                          <span className={styles.monoCount}>
                            {currentReplayEntry.result.trace.model_calls.length} 次
                          </span>
                        </div>
                        <div className={styles.replayCallsList}>
                          {currentReplayEntry.result.trace.model_calls.map((call, idx) => {
                            const roleInfo = roleBadgeInfo(call.role);
                            return (
                              <div
                                key={`rep-call-${call.role}-${idx}`}
                                className={styles.replayCallRow}
                              >
                                <div className={styles.callIdentity}>
                                  <span className={`${styles.rolePill} ${roleInfo.className}`}>
                                    {roleInfo.label}
                                  </span>
                                  {call.actor_name && (
                                    <code className={styles.actorPill}>{call.actor_name}</code>
                                  )}
                                  <code className={styles.modelTag}>{call.model}</code>
                                </div>
                                <div className={styles.replayCallStats}>
                                  <span>{call.duration_ms} ms</span>
                                  <span>
                                    TTFT:{' '}
                                    {call.first_text_ms === null ? 'null' : `${call.first_text_ms} ms`}
                                  </span>
                                  {call.guardrail_status && (
                                    <span>guardrail: {call.guardrail_status}</span>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </section>
                )}
              </>
            )}
          </div>
        ) : displayedTrace ? (
          <>
            {/* 0. OPEN TRPG TOOL CALLS, CLOCK DELTA, REQUEST BUDGET & AUTONOMOUS NPC ACTIONS */}
            {(filter === 'all' || filter === 'events' || filter === 'model_calls') &&
              (Boolean(displayedTrace.tool_calls?.length) ||
                Boolean(displayedTrace.npc_actions?.length) ||
                displayedTrace.clock_delta != null ||
                displayedTrace.budget != null) && (
                <section
                  className={styles.sectionCard}
                  aria-label="开放跑团裁定明细"
                  data-testid="open-trpg-trace-card"
                >
                  <div className={styles.cardHead}>
                    <h3>
                      <Sparkles size={14} className={styles.iconRust} />
                      开放跑团裁定（DM 工具 &amp; NPC 自主行动）
                    </h3>
                    <div className={styles.openTraceHeaderBadges}>
                      {displayedTrace.budget != null && (
                        <span
                          className={`${styles.budgetPill} ${
                            displayedTrace.budget.degraded?.length ? styles.budgetPillWarn : ''
                          }`}
                          data-testid="trace-budget-summary"
                        >
                          <Cpu size={11} />
                          调用 {displayedTrace.budget.used}/{displayedTrace.budget.limit} ·{' '}
                          {displayedTrace.budget.model_ms}ms / 整轮 {displayedTrace.budget.turn_ms}ms
                          {displayedTrace.budget.degraded?.length
                            ? ` · 降级:${displayedTrace.budget.degraded.join(',')}`
                            : ''}
                        </span>
                      )}
                      {displayedTrace.clock_delta != null && (
                        <span className={styles.clockDeltaPill} data-testid="trace-clock-delta">
                          <Clock size={11} />
                          {displayedTrace.clock_delta.minutes === 0
                            ? '0 分钟'
                            : `+${displayedTrace.clock_delta.minutes} 分钟`}
                          {displayedTrace.clock_delta.reason
                            ? ` · ${displayedTrace.clock_delta.reason}`
                            : ''}
                        </span>
                      )}
                    </div>
                  </div>

                  {!!displayedTrace.budget?.attempts?.length && (
                    <div className={styles.openTraceBlock}>
                      <span className={styles.subLabel}>
                        匿名请求预算明细（{displayedTrace.budget.used}/{displayedTrace.budget.limit} 次，不暴露离屏身份）
                      </span>
                      <div className={styles.budgetAttemptList}>
                        {displayedTrace.budget.attempts.map((attempt, idx) => (
                          <span
                            key={`${attempt.phase}-${idx}`}
                            className={`${styles.budgetAttemptChip} ${
                              attempt.status === 'ok'
                                ? styles.budgetAttemptOk
                                : styles.budgetAttemptWarn
                            }`}
                          >
                            <code>{attempt.phase}</code>
                            <span>{attempt.status}</span>
                            <em>{attempt.duration_ms}ms</em>
                            {typeof attempt.prompt_tokens === 'number' ||
                            typeof attempt.completion_tokens === 'number' ? (
                              <em>
                                {attempt.prompt_tokens ?? '—'}→{attempt.completion_tokens ?? '—'} tok
                              </em>
                            ) : null}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {!!displayedTrace.tool_calls?.length && (
                    <div className={styles.openTraceBlock}>
                      <span className={styles.subLabel}>
                        DM 世界工具调用（{displayedTrace.tool_calls.length} 次）
                      </span>
                      <ul className={styles.openTraceList}>
                        {displayedTrace.tool_calls.map((call, idx) => (
                          <li
                            key={`${call.tool}-${idx}`}
                            className={`${styles.openTraceRow} ${
                              call.ok ? styles.openTraceOk : styles.openTraceFail
                            }`}
                          >
                            <div className={styles.openTraceTop}>
                              <code className={styles.eventKindBadge}>{call.tool}</code>
                              <span
                                className={`${styles.decisionBadge} ${
                                  call.ok ? styles.badgeAccepted : styles.badgeRejected
                                }`}
                              >
                                {call.ok ? '通过' : '驳回'}
                              </span>
                            </div>
                            {call.args && Object.keys(call.args).length > 0 && (
                              <div className={styles.extraFieldRow}>
                                {Object.entries(call.args).map(([k, v]) => (
                                  <span key={k} className={styles.kvChip}>
                                    <em>{k}</em>=
                                    {typeof v === 'string' ||
                                    typeof v === 'number' ||
                                    typeof v === 'boolean'
                                      ? String(v)
                                      : JSON.stringify(v)}
                                  </span>
                                ))}
                              </div>
                            )}
                            {call.reason && <p className={styles.openTraceReason}>{call.reason}</p>}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {!!displayedTrace.npc_actions?.length && (
                    <div className={styles.openTraceBlock}>
                      <span className={styles.subLabel}>
                        NPC 自主决策（{displayedTrace.npc_actions.length} 位）
                      </span>
                      <ul className={styles.openTraceList}>
                        {displayedTrace.npc_actions.map((act, idx) => {
                          const decisionLabel =
                            act.decision === 'speak'
                              ? '发言'
                              : act.decision === 'silent'
                                ? '沉默'
                                : act.decision === 'act'
                                  ? '行动'
                                  : act.decision;
                          return (
                            <li key={`${act.npc_id}-${idx}`} className={styles.openTraceRow}>
                              <div className={styles.openTraceTop}>
                                <span className={styles.cueNpc}>
                                  <Bot size={13} />
                                  <code className={styles.npcIdCode}>
                                    {act.name} ({act.npc_id})
                                  </code>
                                </span>
                                <span
                                  className={`${styles.decisionBadge} ${
                                    act.decision === 'silent'
                                      ? styles.badgeNeutral
                                      : styles.badgeAccepted
                                  }`}
                                >
                                  {decisionLabel}
                                </span>
                              </div>
                              {act.action && (
                                <p className={styles.openTraceAction}>{act.action}</p>
                              )}
                              {act.reason && (
                                <p className={styles.openTraceReason}>{act.reason}</p>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  )}
                </section>
              )}

            {/* 1. EVENTS */}
            {(filter === 'all' || filter === 'events') && (
              <section className={styles.sectionCard} aria-label="引擎事件 events">
                <div className={styles.cardHead}>
                  <h3>
                    <Layers size={14} className={styles.iconSage} />
                    引擎事件（events）
                  </h3>
                  <span className={styles.monoCount}>{displayedTrace.events.length} 条</span>
                </div>
                {displayedTrace.events.length > 0 ? (
                  <ul className={styles.eventList}>
                    {displayedTrace.events.map((ev, idx) => {
                      const friendly = KNOWN_EVENT_LABELS[ev.kind];
                      const extras = extraEventFields(ev);
                      return (
                        <li key={`${ev.kind}-${idx}`} className={styles.eventRow}>
                          <div className={styles.eventTop}>
                            <span className={styles.eventKindBadge}>{ev.kind}</span>
                            {friendly && <span className={styles.eventFriendly}>{friendly}</span>}
                            {ev.actor_id && (
                              <code className={styles.actorPill}>actor: {ev.actor_id}</code>
                            )}
                          </div>
                          {extras.length > 0 && (
                            <div className={styles.extraFieldRow}>
                              {extras.map(([k, v]) => (
                                <span key={k} className={styles.kvChip}>
                                  <em>{k}</em>={v}
                                </span>
                              ))}
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className={styles.quiet}>本回合无记录的引擎事件。</p>
                )}
              </section>
            )}

            {/* 2. CUES */}
            {(filter === 'all' || filter === 'cues') && (
              <section className={styles.sectionCard} aria-label="导演提示与门禁 cues">
                <div className={styles.cardHead}>
                  <h3>
                    <ShieldCheck size={14} className={styles.iconRust} />
                    导演提示门禁（cues）
                  </h3>
                  <span className={styles.monoCount}>
                    {displayedTrace.cues.length} 条
                    {rejectedCount > 0 ? ` · ${rejectedCount} 拦截` : ''}
                  </span>
                </div>
                {displayedTrace.cues.length > 0 ? (
                  <div className={styles.cueStack}>
                    {displayedTrace.cues.map((cue: TraceCueItem, idx: number) => {
                      const isRejected = cue.decision === 'rejected';
                      const isAccepted = cue.decision === 'accepted';
                      return (
                        <div
                          key={`${cue.npc_id}-${idx}`}
                          className={`${styles.cueCard} ${
                            isRejected
                              ? styles.cueRejected
                              : isAccepted
                                ? styles.cueAccepted
                                : ''
                          }`}
                        >
                          <div className={styles.cueTop}>
                            <div className={styles.cueNpc}>
                              <Bot size={14} />
                              <code className={styles.npcIdCode}>
                                {cue.npc_name ? `${cue.npc_name} (${cue.npc_id})` : cue.npc_id}
                              </code>
                              {cue.pacing && (
                                <span className={styles.pacingPill}>pacing: {cue.pacing}</span>
                              )}
                            </div>
                            <span
                              className={`${styles.decisionBadge} ${
                                isRejected
                                  ? styles.badgeRejected
                                  : isAccepted
                                    ? styles.badgeAccepted
                                    : styles.badgeNeutral
                              }`}
                            >
                              {isRejected ? (
                                <>
                                  <ShieldAlert size={11} />
                                  rejected
                                </>
                              ) : isAccepted ? (
                                <>
                                  <CheckCircle2 size={11} />
                                  accepted
                                </>
                              ) : (
                                cue.decision
                              )}
                            </span>
                          </div>

                          {!!cue.focus_fact_ids?.length && (
                            <div className={styles.factSection}>
                              <span className={styles.subLabel}>focus_fact_ids</span>
                              <div className={styles.tagWrap}>
                                {cue.focus_fact_ids.map((fid) => (
                                  <code
                                    key={fid}
                                    className={
                                      isRejected ? styles.factChipReject : styles.factChipPass
                                    }
                                  >
                                    {fid}
                                  </code>
                                ))}
                              </div>
                            </div>
                          )}

                          {!!cue.blocked_fact_ids?.length && (
                            <div className={styles.factSection}>
                              <span className={styles.subLabel}>blocked_fact_ids</span>
                              <div className={styles.tagWrap}>
                                {cue.blocked_fact_ids.map((fid) => (
                                  <code key={fid} className={styles.factChipReject}>
                                    {fid}
                                  </code>
                                ))}
                              </div>
                            </div>
                          )}

                          {isRejected && (
                            <div className={styles.rejectReasonBox}>
                              <div className={styles.rejectReasonHead}>
                                <ShieldAlert size={13} />
                                <span>已拒绝下发 · reason:</span>
                                <code>{cue.reason || 'unknown'}</code>
                              </div>
                              {cue.reason && KNOWN_CUE_REASONS[cue.reason] && (
                                <p>{KNOWN_CUE_REASONS[cue.reason]}</p>
                              )}
                            </div>
                          )}

                          {!isRejected && cue.reason && (
                            <p className={styles.cueMetaNote}>说明：{cueReasonText(cue.reason)}</p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <p className={styles.quiet}>本回合无导演提示记录。</p>
                )}
              </section>
            )}

            {/* 3. MODEL CALLS */}
            {(filter === 'all' || filter === 'model_calls') && (
              <section className={styles.sectionCard} aria-label="模型调用与投影 model_calls">
                <div className={styles.cardHead}>
                  <h3>
                    <Cpu size={14} className={styles.iconAmber} />
                    模型调用与请求投影（model_calls）
                  </h3>
                  <span className={styles.monoCount}>{displayedTrace.model_calls.length} 次</span>
                </div>
                {displayedTrace.model_calls.length > 0 ? (
                  <div className={styles.callStack}>
                    {displayedTrace.model_calls.map((call, idx) => {
                      const roleInfo = roleBadgeInfo(call.role);
                      return (
                        <div key={`${call.role}-${call.actor_id || idx}-${idx}`} className={styles.callCard}>
                          <div className={styles.callHead}>
                            <div className={styles.callIdentity}>
                              <span className={`${styles.rolePill} ${roleInfo.className}`}>
                                {roleInfo.label}
                              </span>
                              {call.actor_id && (
                                <code className={styles.actorPill}>
                                  {call.actor_name ? `${call.actor_name} (${call.actor_id})` : call.actor_id}
                                </code>
                              )}
                              {call.intent_source && (
                                <span className={styles.pacingPill}>
                                  {call.intent_source === 'dm_adjudicate'
                                    ? `DM 即兴裁决${call.adjudication_kind ? ` · ${call.adjudication_kind}` : ''}`
                                    : call.intent_source === 'gibberish'
                                      ? '乱码拦截 · gibberish'
                                      : `source: ${call.intent_source}`}
                                </span>
                              )}
                              {call.guardrail_status && (
                                <span className={styles.pacingPill}>
                                  guardrail: {call.guardrail_status}
                                </span>
                              )}
                              {typeof call.memory_count === 'number' && (
                                <span className={styles.pacingPill}>mem: {call.memory_count}</span>
                              )}
                            </div>
                            <code className={styles.modelTag}>{call.model}</code>
                          </div>

                          <div className={styles.callMetrics}>
                            <div className={styles.callMetricItem}>
                              <span>
                                <Clock size={11} /> 总耗时 duration_ms
                              </span>
                              <strong>{call.duration_ms} ms</strong>
                            </div>
                            <div className={styles.callMetricItem}>
                              <span>
                                <Activity size={11} /> 首字耗时 first_text_ms
                              </span>
                              <strong
                                className={
                                  call.first_text_ms === null ? styles.nullMetric : undefined
                                }
                              >
                                {call.first_text_ms === null ? 'null' : `${call.first_text_ms} ms`}
                              </strong>
                            </div>
                          </div>

                          <div className={styles.projectionBox}>
                            <div className={styles.projectionHead}>
                              <span>
                                <Sparkles size={11} />
                                请求投影 allowed_fact_ids
                              </span>
                              <span className={styles.monoCount}>
                                {call.allowed_fact_ids.length} 项
                              </span>
                            </div>
                            {call.allowed_fact_ids.length > 0 ? (
                              <div className={styles.tagWrap}>
                                {call.allowed_fact_ids.map((fid) => (
                                  <code key={fid} className={styles.factChipPass}>
                                    {fid}
                                  </code>
                                ))}
                              </div>
                            ) : (
                              <div className={styles.emptyProjection}>
                                <code>[]</code>
                                <span>空投影 · 该请求未注入额外私密事实（零串台校验）</span>
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <p className={styles.quiet}>本回合未记录模型调用。</p>
                )}
              </section>
            )}
          </>
        ) : (
          /* Fallback when no live trace yet and sample mode is OFF */
          <div className={styles.panel}>
            <div className={styles.emptyTraceBox}>
              <KeyRound size={16} />
              <div>
                <strong>受控 Trace 默认隐藏</strong>
                <p>
                  普通玩家响应仅包含玩家可见信息。在顶部输入服务端配置的 <code>X-Debug-Token</code>{' '}
                  即可拉取 <code>/api/session/traces</code> 或 <code>/api/dev/sessions/…/turns/…/trace</code>；若当前为 M0 后端，可点击右上角「查看 v1 样例」预览契约界面。
                </p>
              </div>
            </div>

            <div className={styles.metricRow}>
              <div className={styles.metricCard}>
                <span>
                  <Clock size={12} /> 当前时刻
                </span>
                <strong>{world.time}</strong>
                <small>
                  第 {world.day} 日 · {world.phase}
                </small>
              </div>
              <div className={styles.metricCard}>
                <span>
                  <MapPin size={12} /> 当前所在
                </span>
                <strong>{world.location.name}</strong>
                <small>连通 {world.location.connections.length} 处</small>
              </div>
            </div>

            <section className={styles.sectionCard}>
              <h3>当前在场人物 ({world.npcs.length})</h3>
              <div className={styles.tagWrap}>
                {world.npcs.length > 0 ? (
                  world.npcs.map((n) => (
                    <span key={n.id} className={styles.tagSage}>
                      {n.name}
                    </span>
                  ))
                ) : (
                  <span className={styles.quiet}>此刻无人</span>
                )}
              </div>
            </section>

            <section className={styles.sectionCard}>
              <h3>当前持有物品 ({world.inventory.length})</h3>
              <div className={styles.tagWrap}>
                {world.inventory.length > 0 ? (
                  world.inventory.map((i) => (
                    <span key={i.id} className={styles.tagItem}>
                      {i.name}
                    </span>
                  ))
                ) : (
                  <span className={styles.quiet}>无</span>
                )}
              </div>
            </section>

            <section className={styles.sectionCard}>
              <h3>玩家可见线索 ({world.clues.length})</h3>
              {world.clues.length > 0 ? (
                <ul className={styles.factList}>
                  {world.clues.map((c) => (
                    <li key={c.id}>{c.text}</li>
                  ))}
                </ul>
              ) : (
                <p className={styles.quiet}>暂无线索</p>
              )}
            </section>
          </div>
        )}
      </div>
    </aside>
  );
}
