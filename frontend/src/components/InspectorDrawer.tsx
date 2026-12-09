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
  KeyRound,
  Layers,
  Loader2,
  MapPin,
  RefreshCw,
  ScanEye,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { ApiAuthError, ApiNotAvailableError, fetchTurnTrace, readableError } from '../api/client';
import type {
  TraceCueItem,
  TraceEventItem,
  TraceModelCallItem,
  TurnTraceV1,
  WorldView,
} from '../types';
import { createSampleV1Trace } from '../utils/defaultPresets';
import styles from './InspectorDrawer.module.css';

type SectionFilter = 'all' | 'events' | 'cues' | 'model_calls';
type FetchStatus = 'idle' | 'loading' | 'live' | 'auth_error' | 'unavailable' | 'error';

interface InspectorDrawerProps {
  open: boolean;
  onClose: () => void;
  sessionId: string | null;
  selectedTurn: number | null;
  onSelectTurn: (turn: number) => void;
  world: WorldView;
  turnCounter: number;
  sseTraces: Record<number, TurnTraceV1>;
  debugToken: string;
  onSaveDebugToken: (token: string) => void;
  onClearDebugToken: () => void;
  onObservedModelCalls: (calls: TraceModelCallItem[]) => void;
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
  turnCounter,
  sseTraces,
  debugToken,
  onSaveDebugToken,
  onClearDebugToken,
  onObservedModelCalls,
}: InspectorDrawerProps) {
  const [tokenInput, setTokenInput] = useState(debugToken);
  const [filter, setFilter] = useState<SectionFilter>('all');
  const [sampleMode, setSampleMode] = useState(false);

  const [traceCache, setTraceCache] = useState<Record<string, TurnTraceV1>>({});
  const [fetchStatus, setFetchStatus] = useState<FetchStatus>('idle');
  const [fetchMessage, setFetchMessage] = useState('');
  const requestSeq = useRef(0);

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
    if (!sessionId || !effectiveTurn) {
      setFetchStatus('idle');
      setFetchMessage('');
      return;
    }
    void loadTrace(sessionId, effectiveTurn, debugToken);
  }, [open, sessionId, effectiveTurn, debugToken, loadTrace]);

  if (!open) return null;

  const canShowSampleToggle = !liveTrace;
  const showingSample = canShowSampleToggle && sampleMode;
  const displayedTrace: TurnTraceV1 | null = liveTrace
    ? liveTrace
    : showingSample
      ? createSampleV1Trace(sessionId, effectiveTurn ?? turnCounter)
      : null;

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
    setFetchStatus('idle');
    setFetchMessage('');
  };

  const totalDurationMs = displayedTrace
    ? displayedTrace.model_calls.reduce((sum, item) => sum + (item.duration_ms || 0), 0)
    : 0;

  const rejectedCount = displayedTrace
    ? displayedTrace.cues.filter((c) => c.decision === 'rejected').length
    : 0;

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
        <>
          <div className={styles.metaStrip}>
            <div className={styles.metaCell}>
              <span>来源</span>
              <strong className={showingSample ? styles.metaSample : styles.metaLive}>
                {showingSample
                  ? 'v1 契约样例'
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
          </div>

          <nav className={styles.filterTabs} role="tablist" aria-label="Trace 契约分段">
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
              <em className={styles.countDot}>{displayedTrace.events.length}</em>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={filter === 'cues'}
              className={`${styles.filterBtn} ${filter === 'cues' ? styles.filterActive : ''}`}
              onClick={() => setFilter('cues')}
            >
              cues
              <em
                className={`${styles.countDot} ${rejectedCount > 0 ? styles.countDotAlert : ''}`}
              >
                {displayedTrace.cues.length}
              </em>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={filter === 'model_calls'}
              className={`${styles.filterBtn} ${filter === 'model_calls' ? styles.filterActive : ''}`}
              onClick={() => setFilter('model_calls')}
            >
              model_calls
              <em className={styles.countDot}>{displayedTrace.model_calls.length}</em>
            </button>
          </nav>
        </>
      )}

      {/* Main Scrollable Body */}
      <div className={styles.body}>
        {displayedTrace ? (
          <>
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
                                <span className={styles.pacingPill}>source: {call.intent_source}</span>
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
