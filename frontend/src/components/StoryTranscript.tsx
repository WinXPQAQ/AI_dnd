import { Fragment, useState } from 'react';
import type { RefObject } from 'react';
import {
  ArrowDown,
  Award,
  Check,
  ChevronRight,
  Clock,
  CornerDownRight,
  Download,
  FlameKindling,
  Handshake,
  HelpCircle,
  MapPin,
  Package,
  ScanEye,
  Sparkles,
  Swords,
  Users,
} from 'lucide-react';
import type {
  DialogueLine,
  ReaderMeta,
  TurnDiffBadge,
  TurnDiffSummary,
  WorldView,
} from '../types';
import { DiceRollCard } from './dnd5e/DiceRollCard';
import { SoftRulingCard } from './dnd5e/SoftRulingCard';
import { ChapterHeader } from './ChapterHeader';
import { formatSoftRulingTitle } from '../utils/softRulingFormat';
import { cleanStoryTitle } from '../utils/storyPresentation';
import styles from './StoryTranscript.module.css';

type TranscriptFilterMode = 'all' | 'combat' | 'story';

interface StoryTranscriptProps {
  scrollRef: RefObject<HTMLDivElement | null>;
  endingRef: RefObject<HTMLParagraphElement | null>;
  onScroll: () => void;
  nearBottom: boolean;
  onJumpLatest: () => void;
  playerName: string;
  reader?: ReaderMeta;
  world: WorldView;
  messages: DialogueLine[];
  busy: boolean;
  statusText?: string;
  turnDiffs: Record<number, TurnDiffSummary>;
  devMode: boolean;
  selectedInspectTurn: number | null;
  inspectorOpen: boolean;
  onInspectTurn: (turn: number) => void;
  onPrefillCommand?: (text: string) => void;
}

function resolveNpcFaction(
  line: DialogueLine,
  world: WorldView,
): 'party' | 'hostile' | 'neutral' {
  if (line.faction === 'party' || line.faction === 'hostile' || line.faction === 'neutral') {
    return line.faction;
  }
  const npcId = line.npc_id || '';
  const speaker = line.speaker || '';
  if (
    npcId.startsWith('companion_') ||
    (world.dnd5e?.companion &&
      (npcId === world.dnd5e.companion.id ||
        npcId === world.dnd5e.companion.companion_id ||
        (speaker && speaker === world.dnd5e.companion.name)))
  ) {
    return 'party';
  }
  if (
    world.dnd5e?.initiative_order?.some(
      (entry) =>
        entry.faction === 'hostile' &&
        ((npcId && entry.id === npcId) || (speaker && entry.name === speaker)),
    ) ||
    world.dnd5e?.tactical_map?.tokens?.some(
      (tok) =>
        tok.kind === 'hostile' &&
        ((npcId && tok.id === npcId) || (speaker && tok.label === speaker)),
    )
  ) {
    return 'hostile';
  }
  return 'neutral';
}

function badgeIcon(kind: TurnDiffBadge['kind']) {
  switch (kind) {
    case 'time':
      return <Clock size={11} />;
    case 'location':
      return <MapPin size={11} />;
    case 'item':
      return <Package size={11} />;
    case 'clue':
      return <Sparkles size={11} />;
    case 'npc':
      return <Users size={11} />;
    case 'agreement':
      return <Handshake size={11} />;
    case 'combat':
      return <Swords size={11} />;
    case 'upgrade':
      return <Award size={11} />;
  }
}

function TurnDiffBanner({ diff }: { diff: TurnDiffSummary }) {
  const visibleBadges = diff.badges.filter((badge) => badge.kind !== 'location');
  if (visibleBadges.length === 0) return null;

  return (
    <div className={styles.diffBanner} aria-label={`第 ${diff.turn} 回合状态变动`}>
      <div className={styles.diffLine}>
        {visibleBadges.map((badge, idx) => (
          <Fragment key={`${badge.kind}-${idx}`}>
            {idx > 0 && (
              <span className={styles.diffSep} aria-hidden="true">
                ·
              </span>
            )}
            <span className={`${styles.diffItem} ${styles[`diff_${badge.kind}`]}`}>
              {badgeIcon(badge.kind)}
              <span>{badge.text}</span>
            </span>
          </Fragment>
        ))}
      </div>
    </div>
  );
}

function normalizeForMatch(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function splitTextAroundSoftRuling(
  text: string,
  narrativeResult?: string | null,
): { before: string; after: string } {
  const trimmedText = text.trim();
  const trimmedResult = (narrativeResult ?? '').trim();
  if (!trimmedText || !trimmedResult) {
    return { before: trimmedText, after: '' };
  }
  if (
    trimmedText === trimmedResult ||
    normalizeForMatch(trimmedText) === normalizeForMatch(trimmedResult)
  ) {
    return { before: '', after: '' };
  }
  if (trimmedText.startsWith(trimmedResult)) {
    const remainder = trimmedText.slice(trimmedResult.length).trim();
    return { before: '', after: remainder };
  }
  const tokens = trimmedResult.split(/\s+/).filter(Boolean);
  if (tokens.length > 0) {
    const escaped = tokens.map((tok) => tok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const prefixRegex = new RegExp(`^${escaped.join('\\s+')}\\s*`);
    const match = trimmedText.match(prefixRegex);
    if (match) {
      const remainder = trimmedText.slice(match[0].length).trim();
      return { before: '', after: remainder };
    }
  }
  return { before: trimmedText, after: '' };
}

function buildTranscriptMarkdown(
  world: WorldView,
  playerName: string,
  messages: DialogueLine[],
): string {
  const cleanTitle = cleanStoryTitle(world.title);
  const lines: string[] = [
    `# ${cleanTitle} · 冒险战报`,
    '',
    `- **角色**：${playerName}${world.dnd5e?.actor.class_name ? `（${world.dnd5e.actor.class_name} Lv.${world.dnd5e.actor.level}）` : ''}`,
    `- **地点**：${world.location.name}`,
    `- **导出时间**：${new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short', hour12: false }).format(new Date())}`,
    '',
    '---',
    '',
  ];

  let turn = 0;
  for (const line of messages) {
    if (line.kind === 'player') {
      turn += 1;
      lines.push(`### 第 ${turn} 步 · ${playerName}`);
      lines.push(`> ${line.text.replace(/\n/g, '\n> ')}`);
      lines.push('');
      continue;
    }
    if (line.kind === 'npc') {
      lines.push(`**${line.speaker || '人物'}**：${line.text}`);
    } else if (line.kind === 'hint') {
      lines.push(`*线索提示：${line.text}*`);
    } else if (line.soft_ruling) {
      const { before, after } = splitTextAroundSoftRuling(
        line.text,
        line.soft_ruling.narrative_result,
      );
      if (before) lines.push(before);
      lines.push(
        `> **${formatSoftRulingTitle(line.soft_ruling)}裁决**：${line.soft_ruling.narrative_result}（${line.soft_ruling.cost_summary}）`,
      );
      if (after) lines.push(after);
    } else {
      lines.push(line.text);
    }
    if (line.rolls && line.rolls.length > 0) {
      lines.push('');
      lines.push('| 检定项目 | 骰式 | 掷骰结果 | 合计 | 判定 |');
      lines.push('|---|---|---|---:|---|');
      for (const r of line.rolls) {
        const mod = r.modifier === 0 ? '' : r.modifier > 0 ? `+${r.modifier}` : `${r.modifier}`;
        const out =
          r.outcome === 'crit'
            ? '大成功'
            : r.outcome === 'fumble'
              ? '大失败'
              : r.outcome === 'hit'
                ? '命中'
                : r.outcome === 'miss'
                  ? '未中'
                  : r.outcome === 'success'
                    ? '通过'
                    : r.outcome === 'failure'
                      ? '失败'
                      : '—';
        lines.push(`| ${r.label || '检定'} | \`${r.formula}\` | [${r.rolls.join(', ')}]${mod} | **${r.total}** | ${out} |`);
      }
    }
    if (line.soft_ruling && (line.kind === 'npc' || line.kind === 'hint')) {
      lines.push(
        `> **${formatSoftRulingTitle(line.soft_ruling)}裁决**：${line.soft_ruling.narrative_result}（${line.soft_ruling.cost_summary}）`,
      );
    }
    lines.push('');
  }

  if (world.finished && world.ending) {
    lines.push('---');
    lines.push(`## 终局：${world.ending.title}`);
    if (world.ending.scene) lines.push(world.ending.scene);
    if (world.ending.text) lines.push(world.ending.text);
    lines.push('');
  }

  return lines.join('\n');
}

export function StoryTranscript({
  scrollRef,
  endingRef,
  onScroll,
  nearBottom,
  onJumpLatest,
  playerName,
  reader,
  world,
  messages,
  busy,
  statusText,
  turnDiffs,
  devMode,
  selectedInspectTurn,
  inspectorOpen,
  onInspectTurn,
  onPrefillCommand,
}: StoryTranscriptProps) {
  const [filterMode, setFilterMode] = useState<TranscriptFilterMode>('all');
  const [exported, setExported] = useState(false);

  const lineMeta: {
    turnForPlayer: number | null;
    endOfTurn: number | null;
    turnIndex: number;
  }[] = [];
  const turnHasProse = new Set<number>();
  const combatTurnIndices = new Set<number>();
  let runningTurn = 0;
  for (let i = 0; i < messages.length; i++) {
    const line = messages[i];
    if (line.kind === 'player') {
      runningTurn += 1;
      lineMeta.push({ turnForPlayer: runningTurn, endOfTurn: null, turnIndex: runningTurn });
    } else {
      if (line.kind === 'dm' || line.kind === 'npc') {
        turnHasProse.add(runningTurn);
      }
      if (line.rolls && line.rolls.length > 0) {
        combatTurnIndices.add(runningTurn);
      }
      if (line.soft_ruling) {
        combatTurnIndices.add(runningTurn);
      }
      lineMeta.push({ turnForPlayer: null, endOfTurn: null, turnIndex: runningTurn });
    }
  }
  let currentTurn = 0;
  for (let i = 0; i < messages.length; i++) {
    if (lineMeta[i].turnForPlayer !== null) {
      if (currentTurn > 0 && i > 0) {
        lineMeta[i - 1].endOfTurn = currentTurn;
      }
      currentTurn = lineMeta[i].turnForPlayer!;
    }
  }
  if (currentTurn > 0 && messages.length > 0 && !busy) {
    lineMeta[messages.length - 1].endOfTurn = currentTurn;
  }

  for (const [turnKey, diff] of Object.entries(turnDiffs)) {
    if (diff.badges.some((b) => b.kind === 'combat' || b.kind === 'upgrade')) {
      combatTurnIndices.add(Number(turnKey));
    }
  }

  const handleExportMarkdown = () => {
    try {
      const md = buildTranscriptMarkdown(world, playerName, messages);
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const shortModule = (cleanStoryTitle(world.title).split('·')[0] || cleanStoryTitle(world.title))
        .trim()
        .replace(/[\\/:*?"<>|\s]+/g, '');
      const safeName = playerName.trim().replace(/[\\/:*?"<>|\s]+/g, '') || '冒险者';
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${safeName}-${shortModule || '冒险'}-战报.md`;
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setExported(true);
      window.setTimeout(() => setExported(false), 1800);
    } catch {
      // Ignore export errors in restricted environments
    }
  };

  const visibleIndices = messages
    .map((line, index) => ({ line, index, meta: lineMeta[index] }))
    .filter(({ line, meta }) => {
      if (filterMode === 'all') return true;
      if (filterMode === 'combat') {
        if ((line.rolls && line.rolls.length > 0) || line.soft_ruling) return true;
        if (line.kind === 'player' && combatTurnIndices.has(meta.turnIndex)) return true;
        if (meta.endOfTurn !== null && combatTurnIndices.has(meta.endOfTurn)) return true;
        return false;
      }
      // story-only mode: keep player/dm/npc narrative prose, skip system/note/hint clutter
      return line.kind === 'dm' || line.kind === 'npc' || line.kind === 'player';
    });

  const deadlineChoice = !world.finished ? world.deadline_choice ?? null : null;
  const chapterKicker = `${playerName}的手记`;
  const chapterTitle = cleanStoryTitle(reader?.chapter || world.title);

  return (
    <>
      <div
        className={styles.scroll}
        ref={scrollRef}
        role="region"
        aria-label="冒险正文"
        tabIndex={0}
        onScroll={onScroll}
      >
        <article className={styles.transcript}>
          <ChapterHeader kicker={chapterKicker} title={chapterTitle} />

          {messages.length > 0 && (
            <div className={styles.transcriptToolbar} data-testid="transcript-toolbar">
              <div className={styles.filterGroup} role="tablist" aria-label="战报视图筛选">
                {(
                  [
                    ['all', '全部'],
                    ['combat', '仅战斗与检定'],
                    ['story', '仅剧情叙事'],
                  ] as const
                ).map(([mode, label]) => (
                  <button
                    key={mode}
                    type="button"
                    role="tab"
                    aria-selected={filterMode === mode}
                    className={`${styles.filterBtn} ${filterMode === mode ? styles.filterBtnActive : ''}`}
                    onClick={() => setFilterMode(mode)}
                    data-testid={`transcript-filter-${mode}`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className={`${styles.exportBtn} ${exported ? styles.exportBtnDone : ''}`}
                onClick={handleExportMarkdown}
                data-testid="export-transcript-md-btn"
                title="导出当前完整冒险战报（Markdown 文件）"
              >
                {exported ? <Check size={13} aria-hidden="true" /> : <Download size={13} aria-hidden="true" />}
                <span>{exported ? '已导出战报' : '导出战报'}</span>
              </button>
            </div>
          )}

          {filterMode === 'combat' && visibleIndices.length === 0 && (
            <div className={styles.filterEmptyNote} data-testid="transcript-combat-empty">
              当前尚无检定记录，切回「全部」查看完整剧情。
            </div>
          )}

          {visibleIndices.map(({ line, index, meta }) => {
            if (
              world.ending?.afterword &&
              index === messages.length - 1 &&
              line.text === world.ending.text
            ) {
              return null;
            }
            const turnNum = meta?.turnForPlayer ?? null;
            const endTurn = meta?.endOfTurn ?? null;
            const diff = filterMode !== 'story' && endTurn !== null ? turnDiffs[endTurn] : undefined;
            const isInspected = inspectorOpen && turnNum !== null && selectedInspectTurn === turnNum;
            const showRolls = filterMode !== 'story' && Boolean(line.rolls && line.rolls.length > 0);

            if (line.kind === 'hint') {
              const isStandaloneHint = !turnHasProse.has(meta?.turnIndex ?? 0);
              return (
                <Fragment key={index}>
                  <details
                    className={styles.hintDisclosure}
                    open={isStandaloneHint || undefined}
                    data-testid="turn-hint-disclosure"
                    data-standalone-hint={isStandaloneHint ? 'true' : undefined}
                  >
                    <summary>
                      <HelpCircle size={12} />
                      <span>{isStandaloneHint ? '提示' : '线索提示'}</span>
                      <ChevronRight size={12} className={styles.hintChevron} />
                    </summary>
                    <p>{line.text}</p>
                  </details>
                  {diff && <TurnDiffBanner diff={diff} />}
                </Fragment>
              );
            }

            if (line.kind === 'player') {
              return (
                <Fragment key={index}>
                  <div
                    className={`${styles.player} ${isInspected ? styles.inspectedTurn : ''}`}
                    title={turnNum !== null ? `第 ${turnNum} 回合` : undefined}
                  >
                    <div className={styles.playerRow}>
                      <p className={styles.playerText}>{line.text}</p>
                      {devMode && turnNum !== null && (
                        <button
                          type="button"
                          className={`${styles.inspectBtn} ${isInspected ? styles.inspectBtnActive : ''}`}
                          title={`透视第 ${turnNum} 回合的受控 Trace（events / cues / model_calls）`}
                          aria-label={`透视第 ${turnNum} 回合`}
                          onClick={() => onInspectTurn(turnNum)}
                        >
                          <ScanEye size={13} />
                          <span>透视</span>
                        </button>
                      )}
                    </div>
                  </div>
                  {diff && <TurnDiffBanner diff={diff} />}
                </Fragment>
              );
            }

            if (line.kind === 'npc') {
              const isWhisper = Boolean(line.whisper);
              const faction = resolveNpcFaction(line, world);
              const factionBadge =
                world.mode === 'dnd5e'
                  ? faction === 'party'
                    ? '同行战友'
                    : faction === 'hostile'
                      ? '敌方低语'
                      : null
                  : null;
              return (
                <Fragment key={index}>
                  <div
                    className={`${styles.npc} ${styles[`npc_${faction}`]} ${
                      isWhisper ? styles.npcWhisper : ''
                    }`}
                    data-testid="dialogue-npc-line"
                    data-faction={faction}
                  >
                    {line.speaker && (
                      <div className={styles.npcHead}>
                        <p className={styles.npcSpeaker}>{line.speaker}</p>
                        {factionBadge && (
                          <span className={`${styles.npcFactionPill} ${styles[`factionPill_${faction}`]}`}>
                            {factionBadge}
                          </span>
                        )}
                      </div>
                    )}
                    <p className={isWhisper ? styles.whisperText : styles.passageText}>
                      {line.text}
                    </p>
                    {line.soft_ruling && (
                      <SoftRulingCard
                        feedback={line.soft_ruling}
                        onSelectFollowUp={
                          onPrefillCommand ? (hint) => onPrefillCommand(hint.command) : undefined
                        }
                      />
                    )}
                    {showRolls && line.rolls && <DiceRollCard rolls={line.rolls} />}
                  </div>
                  {filterMode !== 'story' && line.hint && (
                    <details
                      className={styles.hintDisclosure}
                      data-testid="turn-hint-disclosure"
                    >
                      <summary>
                        <HelpCircle size={12} />
                        <span>线索提示</span>
                        <ChevronRight size={12} className={styles.hintChevron} />
                      </summary>
                      <p>{line.hint}</p>
                    </details>
                  )}
                  {diff && <TurnDiffBanner diff={diff} />}
                </Fragment>
              );
            }

            const rawPassageText = (() => {
              let text = line.text;
              if (line.unexecuted_clause) {
                const legacySuffix = `后续子动作尚未执行（${line.unexecuted_clause}）。`;
                if (text.endsWith(` ${legacySuffix}`)) {
                  text = text.slice(0, -legacySuffix.length - 1).trimEnd();
                } else if (text.endsWith(legacySuffix)) {
                  text = text.slice(0, -legacySuffix.length).trimEnd();
                }
              }
              return text;
            })();
            const { before: beforeRulingText, after: afterRulingText } = line.soft_ruling
              ? splitTextAroundSoftRuling(rawPassageText, line.soft_ruling.narrative_result)
              : { before: rawPassageText, after: '' };

            return (
              <Fragment key={index}>
                <div className={styles[line.kind]}>
                  {beforeRulingText && (
                    <p
                      className={`${styles.passageText} ${line.soft_ruling ? styles.preRulingText : ''}`}
                    >
                      {beforeRulingText}
                    </p>
                  )}
                  {line.soft_ruling && (
                    <SoftRulingCard
                      feedback={line.soft_ruling}
                      onSelectFollowUp={
                        onPrefillCommand ? (hint) => onPrefillCommand(hint.command) : undefined
                      }
                    />
                  )}
                  {afterRulingText && (
                    <p
                      className={`${styles.passageText} ${styles.postRulingText}`}
                      data-testid="soft-ruling-post-text"
                    >
                      {afterRulingText}
                    </p>
                  )}
                  {showRolls && line.rolls && <DiceRollCard rolls={line.rolls} />}
                  {filterMode !== 'story' && line.unexecuted_clause && (
                    <div
                      className={styles.unexecutedNotice}
                      role="note"
                      data-testid="dnd-unexecuted-clause"
                    >
                      <CornerDownRight size={12} aria-hidden="true" />
                      <span>
                        后续子动作未执行：「{line.unexecuted_clause}」（如需继续请单独输入）
                      </span>
                    </div>
                  )}
                  {filterMode !== 'story' && line.hint && (
                    <details
                      className={styles.hintDisclosure}
                      data-testid="turn-hint-disclosure"
                    >
                      <summary>
                        <HelpCircle size={12} />
                        <span>线索提示</span>
                        <ChevronRight size={12} className={styles.hintChevron} />
                      </summary>
                      <p>{line.hint}</p>
                    </details>
                  )}
                </div>
                {diff && <TurnDiffBanner diff={diff} />}
              </Fragment>
            );
          })}

          {busy && (
            <span role="status" className={styles.waiting}>
              {statusText || '等候回应'}
              <span>…</span>
            </span>
          )}

          {/* Single onstage 02:10 deadline card directly after the latest passage */}
          {deadlineChoice && (
            <section
              className={styles.stageCard}
              data-testid="deadline-choice-banner"
              role="region"
              aria-label={deadlineChoice.label}
            >
              <div className={styles.stageCardHead}>
                <span className={styles.stageCardTitle}>
                  <Clock size={13} />
                  {deadlineChoice.label}
                </span>
                <span className={styles.stageCardTag}>时钟冻结 · 最后抉择</span>
              </div>
              <p className={styles.stageCardPrompt}>{deadlineChoice.prompt}</p>
            </section>
          )}

          {world.finished && world.ending && (
            <section className={styles.ending}>
              <FlameKindling size={22} />
              <p className={styles.endingKicker} ref={world.mode === 'dnd5e' ? endingRef : undefined}>
                {reader?.finale || '终局'} · 终局
              </p>
              <h2>{world.ending.title}</h2>
              {world.ending.afterword ? (
                <>
                  <p className={styles.passageText}>{world.ending.scene}</p>
                  <h3>{world.ending.afterword.label}</h3>
                  <p className={styles.passageText}>{world.ending.afterword.text}</p>
                </>
              ) : (
                <>
                  {!messages.at(-1)?.text?.includes(world.ending.text) && (
                    <p className={styles.passageText}>{world.ending.text}</p>
                  )}
                  {world.ending.scene && (
                    <p className={styles.passageText}>{world.ending.scene}</p>
                  )}
                </>
              )}
              {world.inventory.length > 0 && (
                <div className={styles.endingItems} data-testid="ending-found-items">
                  <p className={styles.endingItemsLabel}>这一局你带在身上的物件</p>
                  <ul>
                    {world.inventory.map((item) => (
                      <li key={item.id}>{item.name}</li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}
        </article>
      </div>

      {!nearBottom && (
        <button type="button" className={styles.latest} onClick={onJumpLatest}>
          <ArrowDown size={15} />
          回到最新一段
        </button>
      )}
    </>
  );
}
