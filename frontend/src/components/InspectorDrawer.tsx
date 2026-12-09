import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  GitCompare,
  Layers,
  Loader2,
  MapPin,
  Play,
  ScanEye,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
  X,
} from 'lucide-react';
import { ApiNotAvailableError, readableError, replayTurn } from '../api/client';
import type {
  DialogueLine,
  DirectorCueTrace,
  ModelPreset,
  NarratorMode,
  NpcWindowTrace,
  ReplayResponse,
  TurnTrace,
  WorldView,
} from '../types';
import styles from './InspectorDrawer.module.css';

type InspectorTab = 'world' | 'dm' | 'npc';

interface InspectorDrawerProps {
  open: boolean;
  onClose: () => void;
  traces: TurnTrace[];
  tracesSupported: boolean;
  selectedTurn: number | null;
  onSelectTurn: (turn: number) => void;
  world: WorldView;
  messages: DialogueLine[];
  turnCounter: number;
  presets: ModelPreset[];
}

function extractTurnEntries(messages: DialogueLine[], targetTurn: number): DialogueLine[] {
  let current = 0;
  const collected: DialogueLine[] = [];
  for (const line of messages) {
    if (line.kind === 'player') {
      current += 1;
      if (current > targetTurn) break;
      continue;
    }
    if (current === targetTurn) {
      collected.push(line);
    }
  }
  return collected;
}

function gateMeta(status: DirectorCueTrace['gate_status']) {
  switch (status) {
    case 'accepted':
      return { label: '门禁放行 · accepted', className: styles.badgePass };
    case 'filtered':
      return { label: '部分过滤 · filtered', className: styles.badgeWarn };
    case 'blocked':
      return { label: '拦截拒发 · blocked', className: styles.badgeBlock };
  }
}

function guardrailMeta(status: NpcWindowTrace['guardrail']['status']) {
  switch (status) {
    case 'passed':
      return { label: '合规通过 · passed', className: styles.badgePass };
    case 'retried':
      return { label: '纠错重试 · retried', className: styles.badgeWarn };
    case 'fallback':
      return { label: '安全回退 · fallback', className: styles.badgeBlock };
  }
}

function intentSourceLabel(source: TurnTrace['dm']['intent_source']) {
  switch (source) {
    case 'rule':
      return '规则直判 · rule';
    case 'llm':
      return 'LLM 推理 · llm';
    case 'hybrid':
      return '混合决策 · hybrid';
  }
}

export function InspectorDrawer({
  open,
  onClose,
  traces,
  tracesSupported,
  selectedTurn,
  onSelectTurn,
  world,
  messages,
  turnCounter,
  presets,
}: InspectorDrawerProps) {
  const [tab, setTab] = useState<InspectorTab>('world');
  const [replayExpanded, setReplayExpanded] = useState(false);
  const [presetId, setPresetId] = useState(presets[0]?.id || 'ollama_gemma3_27b');
  const [customModel, setCustomModel] = useState(presets[0]?.model || 'gemma3:27b');
  const [customBaseUrl, setCustomBaseUrl] = useState(
    presets[0]?.base_url || 'http://127.0.0.1:11434/v1',
  );
  const [replayNarratorMode, setReplayNarratorMode] = useState<NarratorMode>('llm');
  const [replayText, setReplayText] = useState('');
  const [replaying, setReplaying] = useState(false);
  const [replayError, setReplayError] = useState('');
  const [replayResult, setReplayResult] = useState<ReplayResponse | null>(null);

  const availableTurns = useMemo(() => {
    if (traces.length > 0) return traces.map((t) => t.turn);
    if (turnCounter > 0) return Array.from({ length: turnCounter }, (_, i) => i + 1);
    return [];
  }, [traces, turnCounter]);

  const effectiveTurn = useMemo(() => {
    if (selectedTurn && availableTurns.includes(selectedTurn)) return selectedTurn;
    return availableTurns.at(-1) ?? null;
  }, [selectedTurn, availableTurns]);

  const activeTrace = useMemo(
    () => traces.find((t) => t.turn === effectiveTurn) ?? null,
    [traces, effectiveTurn],
  );

  const originalEntries = useMemo(
    () => (effectiveTurn ? extractTurnEntries(messages, effectiveTurn) : []),
    [messages, effectiveTurn],
  );

  useEffect(() => {
    setReplayResult(null);
    setReplayError('');
    setReplayText(activeTrace?.player_text || '');
  }, [effectiveTurn, activeTrace?.player_text]);

  if (!open) return null;

  const handlePresetChange = (id: string) => {
    setPresetId(id);
    const found = presets.find((p) => p.id === id);
    if (found) {
      setCustomBaseUrl(found.base_url);
      setCustomModel(found.model);
    }
  };

  const handleRunReplay = async () => {
    if (!effectiveTurn) return;
    setReplaying(true);
    setReplayError('');
    try {
      const response = await replayTurn({
        turn: effectiveTurn,
        ...(replayText.trim() && replayText.trim() !== activeTrace?.player_text
          ? { player_text: replayText.trim() }
          : {}),
        override_config: {
          narrator_mode: replayNarratorMode,
          roles: {
            dm: { base_url: customBaseUrl.trim(), model: customModel.trim() },
            narrator: { base_url: customBaseUrl.trim(), model: customModel.trim() },
            npc: { base_url: customBaseUrl.trim(), model: customModel.trim() },
          },
        },
      });
      setReplayResult(response);
    } catch (err) {
      if (err instanceof ApiNotAvailableError) {
        setReplayError('等待后端单回合重放接口上线（POST /api/turn/replay）。');
      } else {
        setReplayError(readableError(err));
      }
    } finally {
      setReplaying(false);
    }
  };

  const totalOrigLatency = activeTrace
    ? activeTrace.dm.latency_ms +
      (activeTrace.narrator.latency_ms ?? 0) +
      activeTrace.npcs.reduce((sum, n) => sum + n.latency_ms, 0)
    : null;

  const totalReplayLatency = replayResult?.trace
    ? replayResult.trace.dm.latency_ms +
      (replayResult.trace.narrator.latency_ms ?? 0) +
      replayResult.trace.npcs.reduce((sum, n) => sum + n.latency_ms, 0)
    : null;

  return (
    <aside className={styles.drawer} aria-label="导演调试抽屉">
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className={styles.eyebrow}>
            <ScanEye size={14} />
            导演透视 · Inspector
          </span>
          <h2>多 Agent 账本与上下文审查</h2>
        </div>
        <button type="button" className={styles.closeBtn} aria-label="关闭导演透视" onClick={onClose}>
          <X size={18} />
        </button>
      </header>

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
      </div>

      {activeTrace && (
        <div className={styles.playerStrip}>
          <span>玩家输入</span>
          <p>{activeTrace.player_text}</p>
        </div>
      )}

      {/* 3 Core Tabs */}
      <nav className={styles.tabs} role="tablist" aria-label="透视维度">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'world'}
          className={`${styles.tabBtn} ${tab === 'world' ? styles.tabActive : ''}`}
          onClick={() => setTab('world')}
        >
          <Layers size={14} />
          WorldState 账本
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'dm'}
          className={`${styles.tabBtn} ${tab === 'dm' ? styles.tabActive : ''}`}
          onClick={() => setTab('dm')}
        >
          <Cpu size={14} />
          DM 导演决策
          {activeTrace && (
            <em className={styles.countDot}>{activeTrace.dm.director_cues.length}</em>
          )}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'npc'}
          className={`${styles.tabBtn} ${tab === 'npc' ? styles.tabActive : ''}`}
          onClick={() => setTab('npc')}
        >
          <UserCheck size={14} />
          NPC 独立窗口
          {activeTrace && <em className={styles.countDot}>{activeTrace.npcs.length}</em>}
        </button>
      </nav>

      {/* Main Scrollable Inspection Area */}
      <div className={styles.body}>
        {!activeTrace && (
          <div className={styles.fallbackNotice}>
            <AlertTriangle size={15} />
            <div>
              <strong>
                {tracesSupported ? '该回合暂无 Trace 数据' : '等待后端 TurnTrace 上线'}
              </strong>
              <p>
                {tracesSupported
                  ? '发送新行动后，将实时记录 WorldState 账本、DM Cue 门禁与 NPC 独立上下文快照。'
                  : '当前后端尚未返回结构化 TurnTrace，下方展示基于 WorldView 推导的基础账本状态。'}
              </p>
            </div>
          </div>
        )}

        {/* TAB 1: WorldState Ledger */}
        {tab === 'world' && (
          <div className={styles.panel}>
            {activeTrace ? (
              <>
                <div className={styles.metricRow}>
                  <div className={styles.metricCard}>
                    <span>
                      <Clock size={12} /> 时间推进
                    </span>
                    <strong>
                      {activeTrace.world_diff.time_from && activeTrace.world_diff.time_to
                        ? `${activeTrace.world_diff.time_from} → ${activeTrace.world_diff.time_to}`
                        : world.time}
                    </strong>
                    {typeof activeTrace.world_diff.time_delta_min === 'number' && (
                      <small>+{activeTrace.world_diff.time_delta_min} 分钟</small>
                    )}
                  </div>
                  <div className={styles.metricCard}>
                    <span>
                      <MapPin size={12} /> 地点变动
                    </span>
                    <strong>
                      {activeTrace.world_diff.location_from &&
                      activeTrace.world_diff.location_to &&
                      activeTrace.world_diff.location_from !== activeTrace.world_diff.location_to
                        ? `${activeTrace.world_diff.location_from} → ${activeTrace.world_diff.location_to}`
                        : activeTrace.world_diff.location_to || world.location.name}
                    </strong>
                    <small>
                      {activeTrace.world_diff.location_from === activeTrace.world_diff.location_to
                        ? '原地停留'
                        : '位置已落账'}
                    </small>
                  </div>
                </div>

                {/* Delta chips if any */}
                {!!(
                  activeTrace.world_diff.items_added?.length ||
                  activeTrace.world_diff.items_removed?.length ||
                  activeTrace.world_diff.clues_added?.length ||
                  activeTrace.world_diff.npcs_entered?.length ||
                  activeTrace.world_diff.npcs_left?.length
                ) && (
                  <section className={styles.card}>
                    <h3>要素变更</h3>
                    <div className={styles.tagWrap}>
                      {activeTrace.world_diff.items_added?.map((item) => (
                        <span key={`ia-${item}`} className={styles.tagItem}>
                          + 物品：{item}
                        </span>
                      ))}
                      {activeTrace.world_diff.items_removed?.map((item) => (
                        <span key={`ir-${item}`} className={styles.tagMuted}>
                          − 物品：{item}
                        </span>
                      ))}
                      {activeTrace.world_diff.clues_added?.map((clue) => (
                        <span key={`ca-${clue}`} className={styles.tagClue}>
                          + 线索：{clue}
                        </span>
                      ))}
                      {activeTrace.world_diff.npcs_entered?.map((npc) => (
                        <span key={`ne-${npc}`} className={styles.tagSage}>
                          → {npc}到场
                        </span>
                      ))}
                      {activeTrace.world_diff.npcs_left?.map((npc) => (
                        <span key={`nl-${npc}`} className={styles.tagMuted}>
                          ← {npc}离开
                        </span>
                      ))}
                    </div>
                  </section>
                )}

                <section className={styles.card}>
                  <div className={styles.cardHead}>
                    <h3>
                      <CheckCircle2 size={14} className={styles.iconSage} />
                      已落账事实（committed_facts）
                    </h3>
                    <span className={styles.monoCount}>
                      {activeTrace.world_diff.committed_facts.length} 条
                    </span>
                  </div>
                  {activeTrace.world_diff.committed_facts.length > 0 ? (
                    <ul className={styles.factList}>
                      {activeTrace.world_diff.committed_facts.map((fact, idx) => (
                        <li key={idx}>{fact}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className={styles.quiet}>本回合无新增状态事实。</p>
                  )}
                </section>

                <section className={styles.card}>
                  <div className={styles.cardHead}>
                    <h3>
                      <ShieldAlert size={14} className={styles.iconRust} />
                      拦截的非法动作（rejected_actions）
                    </h3>
                    <span className={styles.monoCount}>
                      {activeTrace.world_diff.rejected_actions.length} 条
                    </span>
                  </div>
                  {activeTrace.world_diff.rejected_actions.length > 0 ? (
                    <ul className={styles.rejectedList}>
                      {activeTrace.world_diff.rejected_actions.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className={styles.quiet}>本回合所有提案均符合世界物理与规则约束。</p>
                  )}
                </section>

                <section className={styles.card}>
                  <div className={styles.cardHead}>
                    <h3>
                      <Sparkles size={14} className={styles.iconAmber} />
                      Narrator 说书人输入/输出
                    </h3>
                    <span className={styles.monoMeta}>
                      {activeTrace.narrator.mode === 'llm'
                        ? `${activeTrace.narrator.model || 'LLM'} · ${activeTrace.narrator.latency_ms ?? 0}ms`
                        : 'template 零延迟'}
                    </span>
                  </div>
                  <p className={styles.subLabel}>
                    仅读 {activeTrace.narrator.input_facts.length} 条公开落账事实（天然隔离剧透）
                  </p>
                  <blockquote className={styles.quote}>{activeTrace.narrator.output_text}</blockquote>
                </section>
              </>
            ) : (
              /* Fallback Derived Ledger from WorldView */
              <>
                <div className={styles.metricRow}>
                  <div className={styles.metricCard}>
                    <span>
                      <Clock size={12} /> 当前时刻
                    </span>
                    <strong>{world.time}</strong>
                    <small>
                      第 {world.day} 日 · 阶段 {world.phase}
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
                <section className={styles.card}>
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
                <section className={styles.card}>
                  <h3>在场人物 ({world.npcs.length})</h3>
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
                <section className={styles.card}>
                  <h3>已记线索 ({world.clues.length})</h3>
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
              </>
            )}
          </div>
        )}

        {/* TAB 2: DM Director Decision & Cue Gate */}
        {tab === 'dm' && (
          <div className={styles.panel}>
            {activeTrace ? (
              <>
                <div className={styles.dmHeaderCard}>
                  <div>
                    <span className={styles.subLabel}>DM 路由模型</span>
                    <strong className={styles.monoStrong}>{activeTrace.dm.model}</strong>
                  </div>
                  <div className={styles.dmMetaBadges}>
                    <span className={styles.sourceBadge}>
                      {intentSourceLabel(activeTrace.dm.intent_source)}
                    </span>
                    <span className={styles.latencyBadge}>{activeTrace.dm.latency_ms} ms</span>
                  </div>
                </div>

                <section className={styles.card}>
                  <div className={styles.cardHead}>
                    <h3>动作提案步骤（proposed_steps）</h3>
                    <span className={styles.monoCount}>
                      {activeTrace.dm.proposed_steps.length} 步
                    </span>
                  </div>
                  {activeTrace.dm.proposed_steps.length > 0 ? (
                    <ol className={styles.stepList}>
                      {activeTrace.dm.proposed_steps.map((step, idx) => (
                        <li key={idx}>{step}</li>
                      ))}
                    </ol>
                  ) : (
                    <p className={styles.quiet}>无结构化提案步骤。</p>
                  )}
                </section>

                <section className={styles.card}>
                  <div className={styles.cardHead}>
                    <h3>
                      <ShieldCheck size={14} className={styles.iconSage} />
                      DirectorCue 下发与知情门禁审查
                    </h3>
                    <span className={styles.monoCount}>
                      {activeTrace.dm.director_cues.length} 份
                    </span>
                  </div>
                  {activeTrace.dm.director_cues.length > 0 ? (
                    <div className={styles.cueStack}>
                      {activeTrace.dm.director_cues.map((cue, idx) => {
                        const gate = gateMeta(cue.gate_status);
                        return (
                          <div
                            key={`${cue.npc_id}-${idx}`}
                            className={`${styles.cueCard} ${
                              cue.gate_status === 'blocked'
                                ? styles.cueBlocked
                                : cue.gate_status === 'filtered'
                                  ? styles.cueFiltered
                                  : ''
                            }`}
                          >
                            <div className={styles.cueTop}>
                              <strong>
                                {cue.npc_name || cue.npc_id}
                                <code className={styles.inlineCode}>{cue.npc_id}</code>
                              </strong>
                              <span className={`${styles.statusStamp} ${gate.className}`}>
                                {gate.label}
                              </span>
                            </div>

                            <div className={styles.cueDetails}>
                              {cue.pacing && (
                                <div>
                                  <span>节奏 pacing</span>
                                  <code>{cue.pacing}</code>
                                </div>
                              )}
                              {cue.mood_nudge && (
                                <div>
                                  <span>情绪 mood</span>
                                  <p>{cue.mood_nudge}</p>
                                </div>
                              )}
                              {cue.agenda_hint && (
                                <div>
                                  <span>动机 agenda</span>
                                  <code>{cue.agenda_hint}</code>
                                </div>
                              )}
                            </div>

                            {!!cue.focus_fact_ids?.length && (
                              <div className={styles.cueFacts}>
                                <span>允许聚焦事实 focus_fact_ids</span>
                                <div className={styles.tagWrap}>
                                  {cue.focus_fact_ids.map((fid) => (
                                    <code key={fid} className={styles.factChipPass}>
                                      {fid}
                                    </code>
                                  ))}
                                </div>
                              </div>
                            )}

                            {!!cue.blocked_fact_ids?.length && (
                              <div className={styles.blockedBox}>
                                <div className={styles.blockedTitle}>
                                  <ShieldAlert size={13} />
                                  已拦截越权事实（该 NPC 尚不知情）
                                </div>
                                <div className={styles.tagWrap}>
                                  {cue.blocked_fact_ids.map((fid) => (
                                    <code key={fid} className={styles.factChipBlock}>
                                      {fid}
                                    </code>
                                  ))}
                                </div>
                                {cue.gate_reason && <p>{cue.gate_reason}</p>}
                              </div>
                            )}

                            {!cue.blocked_fact_ids?.length && cue.gate_reason && (
                              <p className={styles.gateNote}>{cue.gate_reason}</p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <p className={styles.quiet}>本回合未向 NPC 下发 DirectorCue。</p>
                  )}
                </section>
              </>
            ) : (
              <p className={styles.quiet}>等待后端返回 TurnTrace 中的 DM 决策与 DirectorCue 门禁日志。</p>
            )}
          </div>
        )}

        {/* TAB 3: NPC Isolated Context Windows */}
        {tab === 'npc' && (
          <div className={styles.panel}>
            {activeTrace ? (
              activeTrace.npcs.length > 0 ? (
                <>
                  <p className={styles.isolationHint}>
                    每位 NPC 均在独立上下文窗口中推理，仅接收各自合法知情事实与私有记忆，物理杜绝角色串台。
                  </p>
                  {activeTrace.npcs.map((npc) => {
                    const guard = guardrailMeta(npc.guardrail.status);
                    return (
                      <section key={npc.npc_id} className={styles.npcCard}>
                        <div className={styles.npcCardHead}>
                          <div>
                            <h3>
                              <Bot size={15} />
                              {npc.npc_name}
                              <code className={styles.inlineCode}>{npc.npc_id}</code>
                            </h3>
                            <span className={styles.monoMeta}>
                              {npc.model} · {npc.latency_ms} ms
                            </span>
                          </div>
                          <span className={`${styles.statusStamp} ${guard.className}`}>
                            {guard.label}
                          </span>
                        </div>

                        {npc.guardrail.reason && (
                          <p className={styles.guardNote}>门禁说明：{npc.guardrail.reason}</p>
                        )}

                        {npc.received_cue && (
                          <div className={styles.npcSubBox}>
                            <span className={styles.subLabel}>实收 DirectorCue（临时提示，不入长期记忆）</span>
                            <p className={styles.cueInline}>
                              pacing: <code>{npc.received_cue.pacing || 'normal'}</code>
                              {npc.received_cue.mood_nudge ? ` · ${npc.received_cue.mood_nudge}` : ''}
                              {npc.received_cue.agenda_hint ? ` · agenda=${npc.received_cue.agenda_hint}` : ''}
                            </p>
                          </div>
                        )}

                        <div className={styles.npcSubBox}>
                          <div className={styles.subRow}>
                            <span className={styles.subLabel}>
                              合法知晓事实（allowed_facts · {npc.context_summary.allowed_facts.length}）
                            </span>
                            {npc.context_summary.relationship && (
                              <span className={styles.relBadge}>
                                关系：{npc.context_summary.relationship}
                              </span>
                            )}
                          </div>
                          {npc.context_summary.allowed_facts.length > 0 ? (
                            <ul className={styles.compactList}>
                              {npc.context_summary.allowed_facts.map((f, i) => (
                                <li key={i}>{f}</li>
                              ))}
                            </ul>
                          ) : (
                            <p className={styles.quiet}>仅掌握初始公开背景。</p>
                          )}
                        </div>

                        <div className={styles.npcSubBox}>
                          <span className={styles.subLabel}>
                            近期私有记忆（memory_tail · 共 {npc.context_summary.memory_count} 条）
                          </span>
                          {npc.context_summary.memory_tail.length > 0 ? (
                            <ul className={styles.memoryList}>
                              {npc.context_summary.memory_tail.map((m, i) => (
                                <li key={i}>{m}</li>
                              ))}
                            </ul>
                          ) : (
                            <p className={styles.quiet}>暂无私有记忆。</p>
                          )}
                        </div>

                        <div className={styles.npcSubBox}>
                          <span className={styles.subLabel}>独立窗口原始输出（raw_output）</span>
                          <blockquote className={styles.quote}>{npc.raw_output}</blockquote>
                          {npc.proposed_action && (
                            <p className={styles.proposedAction}>
                              动作意向 proposed_action：<code>{npc.proposed_action}</code>
                            </p>
                          )}
                        </div>
                      </section>
                    );
                  })}
                </>
              ) : (
                <p className={styles.quiet}>本回合没有 NPC 发言。</p>
              )
            ) : (
              <p className={styles.quiet}>等待后端返回 NPC 独立上下文窗口追踪数据。</p>
            )}
          </div>
        )}

        {/* Single-Turn Dry-Run Model Replay Panel */}
        <section className={styles.replaySection}>
          <button
            type="button"
            className={styles.replayToggle}
            aria-expanded={replayExpanded}
            onClick={() => setReplayExpanded((v) => !v)}
          >
            <span className={styles.replayToggleTitle}>
              <GitCompare size={15} />
              单回合模型对比重放（干跑 A/B 盲测）
            </span>
            {replayExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>

          {replayExpanded && (
            <div className={styles.replayBody}>
              <p className={styles.replayHint}>
                基于第 {effectiveTurn ?? '—'} 回合前的世界快照干跑重算，不污染当前正式存档。
              </p>

              <div className={styles.replayControls}>
                <label className={styles.replayField}>
                  <span>对比模型预设</span>
                  <select
                    value={presetId}
                    onChange={(e) => handlePresetChange(e.target.value)}
                  >
                    {presets.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </label>

                <div className={styles.replayRow2}>
                  <label className={styles.replayField}>
                    <span>临时模型名</span>
                    <input
                      type="text"
                      value={customModel}
                      onChange={(e) => setCustomModel(e.target.value)}
                    />
                  </label>
                  <label className={styles.replayField}>
                    <span>旁白模式</span>
                    <select
                      value={replayNarratorMode}
                      onChange={(e) => setReplayNarratorMode(e.target.value as NarratorMode)}
                    >
                      <option value="llm">LLM 动态润色</option>
                      <option value="template">模板零延迟</option>
                    </select>
                  </label>
                </div>

                <label className={styles.replayField}>
                  <span>重放输入（留空或保持原句）</span>
                  <input
                    type="text"
                    value={replayText}
                    placeholder="复用该回合原始玩家行动…"
                    onChange={(e) => setReplayText(e.target.value)}
                  />
                </label>

                <button
                  type="button"
                  className={styles.replayBtn}
                  disabled={!effectiveTurn || replaying}
                  onClick={() => void handleRunReplay()}
                >
                  {replaying ? (
                    <>
                      <Loader2 size={14} className={styles.spin} />
                      正在干跑重放…
                    </>
                  ) : (
                    <>
                      <Play size={14} />
                      干跑重放第 {effectiveTurn ?? '—'} 回合
                    </>
                  )}
                </button>
              </div>

              {replayError && (
                <p className={styles.replayError} role="alert">
                  {replayError}
                </p>
              )}

              {replayResult && (
                <div className={styles.compareGrid}>
                  <div className={styles.compareCol}>
                    <div className={styles.compareHead}>
                      <strong>原回合输出</strong>
                      <span>
                        {activeTrace?.dm.model || '原配置'}
                        {totalOrigLatency !== null ? ` · ${totalOrigLatency}ms` : ''}
                      </span>
                    </div>
                    <div className={styles.compareLines}>
                      {originalEntries.length > 0 ? (
                        originalEntries.map((line, i) => (
                          <div key={i} className={styles.compareLine}>
                            {line.speaker && <em>{line.speaker}</em>}
                            <p>{line.text}</p>
                          </div>
                        ))
                      ) : (
                        <p className={styles.quiet}>未找到原回合段落</p>
                      )}
                    </div>
                  </div>

                  <div className={`${styles.compareCol} ${styles.compareColNew}`}>
                    <div className={styles.compareHead}>
                      <strong>重放输出（Dry-Run）</strong>
                      <span>
                        {customModel}
                        {totalReplayLatency !== null ? ` · ${totalReplayLatency}ms` : ''}
                      </span>
                    </div>
                    <div className={styles.compareLines}>
                      {replayResult.entries.map((line, i) => (
                        <div key={i} className={styles.compareLine}>
                          {line.speaker && <em>{line.speaker}</em>}
                          <p>{line.text}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </aside>
  );
}
