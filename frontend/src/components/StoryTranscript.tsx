import { Fragment } from 'react';
import type { RefObject } from 'react';
import {
  ArrowDown,
  Award,
  ChevronRight,
  Clock,
  CornerDownRight,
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
import { ChapterHeader } from './ChapterHeader';
import styles from './StoryTranscript.module.css';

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
}: StoryTranscriptProps) {
  const lineMeta: {
    turnForPlayer: number | null;
    endOfTurn: number | null;
    turnIndex: number;
  }[] = [];
  const turnHasProse = new Set<number>();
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

  const deadlineChoice = !world.finished ? world.deadline_choice ?? null : null;
  const chapterKicker = `${playerName}的手记`;
  const chapterTitle = reader?.chapter || world.title;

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

          {messages.map((line, index) => {
            if (
              world.ending?.afterword &&
              index === messages.length - 1 &&
              line.text === world.ending.text
            ) {
              return null;
            }
            const meta = lineMeta[index];
            const turnNum = meta?.turnForPlayer ?? null;
            const endTurn = meta?.endOfTurn ?? null;
            const diff = endTurn !== null ? turnDiffs[endTurn] : undefined;
            const isInspected = inspectorOpen && turnNum !== null && selectedInspectTurn === turnNum;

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
              return (
                <Fragment key={index}>
                  <div className={`${styles.npc} ${isWhisper ? styles.npcWhisper : ''}`}>
                    {line.speaker && <p className={styles.npcSpeaker}>{line.speaker}</p>}
                    <p className={isWhisper ? styles.whisperText : styles.passageText}>
                      {line.text}
                    </p>
                    {line.rolls && line.rolls.length > 0 && <DiceRollCard rolls={line.rolls} />}
                  </div>
                  {line.hint && (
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

            const displayPassageText = (() => {
              let text = line.text;
              if (line.unexecuted_clause) {
                const legacySuffix = `后续子动作尚未执行（${line.unexecuted_clause}）。`;
                if (text.endsWith(` ${legacySuffix}`)) {
                  text = text.slice(0, -legacySuffix.length - 1).trimEnd();
                } else if (text.endsWith(legacySuffix)) {
                  text = text.slice(0, -legacySuffix.length).trimEnd();
                }
              }
              return text || line.text;
            })();

            return (
              <Fragment key={index}>
                <div className={styles[line.kind]}>
                  <p className={styles.passageText}>{displayPassageText}</p>
                  {line.rolls && line.rolls.length > 0 && <DiceRollCard rolls={line.rolls} />}
                  {line.unexecuted_clause && (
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
                  {line.hint && (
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
