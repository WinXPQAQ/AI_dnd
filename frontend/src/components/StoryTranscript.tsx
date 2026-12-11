import { Fragment } from 'react';
import type { RefObject } from 'react';
import {
  ArrowDown,
  Award,
  BookOpen,
  Clock,
  Feather,
  FlameKindling,
  Handshake,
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
import styles from './StoryTranscript.module.css';

interface StoryTranscriptProps {
  scrollRef: RefObject<HTMLDivElement | null>;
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
  return (
    <div className={styles.diffBanner} aria-label={`第 ${diff.turn} 回合状态变动`}>
      <span className={styles.diffRule} aria-hidden="true" />
      <div className={styles.diffPills}>
        {diff.badges.map((badge, idx) => (
          <span
            key={`${badge.kind}-${idx}`}
            className={`${styles.diffPill} ${styles[`diff_${badge.kind}`]}`}
          >
            {badgeIcon(badge.kind)}
            {badge.text}
          </span>
        ))}
      </div>
      <span className={styles.diffRule} aria-hidden="true" />
    </div>
  );
}

export function StoryTranscript({
  scrollRef,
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
  const lineMeta: { turnForPlayer: number | null; endOfTurn: number | null }[] = [];
  let runningTurn = 0;
  for (let i = 0; i < messages.length; i++) {
    const line = messages[i];
    if (line.kind === 'player') {
      runningTurn += 1;
      lineMeta.push({ turnForPlayer: runningTurn, endOfTurn: null });
    } else {
      lineMeta.push({ turnForPlayer: null, endOfTurn: null });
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
          <div className={styles.chapterHeading}>
            <p>
              <BookOpen size={15} />
              {playerName}的手记
            </p>
            <h2>{reader?.chapter || world.title}</h2>
          </div>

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
            const byline =
              line.kind === 'player'
                ? '你的行动'
                : line.kind === 'npc'
                  ? line.speaker
                  : undefined;
            const isInspected = inspectorOpen && turnNum !== null && selectedInspectTurn === turnNum;

            return (
              <Fragment key={index}>
                <div
                  className={`${styles[line.kind]} ${isInspected ? styles.inspectedTurn : ''}`}
                >
                  {byline && (
                    <div className={styles.bylineRow}>
                      <p className={styles.byline}>
                        {line.kind === 'player' && <Feather size={13} />}
                        {byline}
                        {turnNum !== null && (
                          <span className={styles.turnTag}>第 {turnNum} 回合</span>
                        )}
                      </p>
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
                  )}
                  <p className={styles.passageText}>{line.text}</p>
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

          {world.finished && world.ending && (
            <section className={styles.ending}>
              <FlameKindling size={24} />
              <p>{reader?.finale} · 终局</p>
              <h2>{world.ending.title}</h2>
              {world.ending.afterword ? (
                <>
                  <p className={styles.passageText}>{world.ending.scene}</p>
                  <h3>{world.ending.afterword.label}</h3>
                  <p className={styles.passageText}>{world.ending.afterword.text}</p>
                </>
              ) : (
                messages.at(-1)?.text !== world.ending.text && (
                  <p className={styles.passageText}>{world.ending.text}</p>
                )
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
