import { Clock, Compass, MapPin, Swords, User, Users } from 'lucide-react';
import type { WorldView } from '../types';
import { getRemainingMinutes } from '../utils/timePressure';
import styles from './SceneStatusBar.module.css';

interface SceneStatusBarProps {
  playerName: string;
  world: WorldView;
  busy: boolean;
  onPrefillNpc?: (text: string) => void;
}

export function SceneStatusBar({
  playerName,
  world,
  busy,
  onPrefillNpc,
}: SceneStatusBarProps) {
  const isOpenTrpg = world.mode === 'open_trpg';
  const isDnd5e = world.mode === 'dnd5e';
  const remainingMinutes = getRemainingMinutes(world);
  const isDeadlineStage = Boolean(!world.finished && world.deadline_choice);
  const isTimeCritical =
    !world.finished && remainingMinutes !== null && remainingMinutes > 0 && remainingMinutes <= 10;
  const canTalkPrefill =
    !isOpenTrpg && !isDnd5e && !world.finished && !busy && !world.combat?.encounter && !isDeadlineStage && Boolean(onPrefillNpc);

  return (
    <section
      className={`${styles.bar} ${isDnd5e ? styles.barCompactHiddenInDnd : ''}`}
      aria-label="当前角色与现场状态"
      data-testid="scene-status-bar"
    >
      <div className={styles.primaryRow}>
        <div className={styles.identityGroup}>
          <span className={styles.item} title={`当前角色：${playerName}`} data-testid="status-player">
            <User size={13} className={styles.icon} aria-hidden="true" />
            <span className={styles.playerName}>{playerName}</span>
          </span>
          <span className={styles.sep} aria-hidden="true">
            ·
          </span>
          <span
            className={`${styles.item} ${styles.locationItem}`}
            title={`当前地点：${world.location.name}`}
            data-testid="status-location"
          >
            <MapPin size={13} className={styles.iconAccent} aria-hidden="true" />
            <span className={styles.locationName}>{world.location.name}</span>
          </span>
        </div>

        {isDnd5e ? (
          <div
            className={`${styles.timeBadge} ${
              world.dnd5e?.mode === 'turn_based' ? styles.timeUrgent : ''
            }`}
            data-testid="dnd-tempo-badge"
            title={
              world.dnd5e?.mode === 'turn_based'
                ? `当前回合制遭遇 · 第 ${world.dnd5e.round || 1} 轮`
                : '当前为自由探索与整备节奏'
            }
          >
            {world.dnd5e?.mode === 'turn_based' ? (
              <>
                <Swords size={12} aria-hidden="true" />
                <span>第 {world.dnd5e.round || 1} 轮 · 交战中</span>
              </>
            ) : (
              <>
                <Compass size={12} aria-hidden="true" />
                <span>探索整备</span>
              </>
            )}
          </div>
        ) : (
          <div
            className={`${styles.timeBadge} ${
              isDeadlineStage || isTimeCritical ? styles.timeUrgent : ''
            }`}
            data-testid="status-time"
            title={`当前时间：${world.time}`}
          >
            <Clock size={12} aria-hidden="true" />
            <span>{world.time}</span>
            {isDeadlineStage ? (
              <span className={styles.timeMeta}>最后对质</span>
            ) : (
              isTimeCritical && <span className={styles.timeMeta}>余 {remainingMinutes} 分</span>
            )}
          </div>
        )}
      </div>

      {!isDnd5e && (
        <div className={styles.npcRow} data-testid="status-npcs">
          <span className={styles.npcLabel}>
            <Users size={12} aria-hidden="true" />
            可交谈
          </span>
          {world.npcs.length > 0 ? (
            <div className={styles.npcList}>
              {world.npcs.map((npc) => {
                const meta = npc.status || npc.role;
                const label = meta ? `${npc.name} · ${meta}` : npc.name;
                if (canTalkPrefill) {
                  return (
                    <button
                      key={npc.id}
                      type="button"
                      className={`${styles.npcChip} ${styles.npcChipInteractive}`}
                      onClick={() => onPrefillNpc?.(`向${npc.name}询问`)}
                      title={`与 ${npc.name} 交谈`}
                    >
                      <span className={styles.npcName}>{npc.name}</span>
                      {meta && <span className={styles.npcMeta}>{meta}</span>}
                    </button>
                  );
                }
                return (
                  <span key={npc.id} className={styles.npcChip} title={label}>
                    <span className={styles.npcName}>{npc.name}</span>
                    {meta && <span className={styles.npcMeta}>{meta}</span>}
                  </span>
                );
              })}
            </div>
          ) : (
            <span className={styles.npcEmpty}>暂无在场人物</span>
          )}
        </div>
      )}
    </section>
  );
}
