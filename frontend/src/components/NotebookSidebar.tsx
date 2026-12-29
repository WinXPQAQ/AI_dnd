import { useState } from 'react';
import {
  ArrowRight,
  Backpack,
  Clock,
  CloudRain,
  Compass,
  Eye,
  Flame,
  Hand,
  Heart,
  MapPin,
  MessageSquare,
  Moon,
  Search,
  Sparkles,
  Sun,
  Swords,
  Users,
} from 'lucide-react';
import type { ActionOption, TurnActionInput, WorldView } from '../types';
import { getActionMinutes, getRemainingMinutes } from '../utils/timePressure';
import { CombatPanel } from './CombatPanel';
import { DndCompanionPanel, DndObjectivePanel } from './dnd5e/DndTacticalPanels';
import styles from './NotebookSidebar.module.css';

interface NotebookSidebarProps {
  world: WorldView;
  busy: boolean;
  storyTheme?: string;
  showDockedHudCards?: boolean;
  onReplaceCommand?: (text: string) => void;
  onPrefillAction: (text: string) => void;
  onExecuteAction: (input: TurnActionInput) => void;
}

export function NotebookSidebar({
  world,
  busy,
  storyTheme,
  showDockedHudCards = false,
  onReplaceCommand,
  onPrefillAction,
  onExecuteAction,
}: NotebookSidebarProps) {
  const isOpenTrpg = world.mode === 'open_trpg';
  const isDnd5e = world.mode === 'dnd5e';
  const dnd = isDnd5e ? world.dnd5e ?? null : null;
  const dndInCombat = Boolean(dnd && dnd.mode === 'turn_based');
  const dndActionLocked = Boolean(busy || world.finished || dnd?.pending);
  const readOnlyNpcs = isOpenTrpg || isDnd5e;
  const interactive = !world.finished && !busy;
  const inCombat = Boolean(world.combat?.encounter);
  const deadlineChoice = !world.finished ? world.deadline_choice ?? null : null;
  const isDeadlineStage = Boolean(deadlineChoice);
  const explorationInteractive = interactive && !inCombat && !isDeadlineStage && !world.probe;
  const actionOptions = world.action_options ?? [];

  const discoveredLocations = world.discovered_locations ?? [];
  const connectedIds = new Set(world.location.connections.map((c) => c.id));
  const extraDiscoveredLocations = discoveredLocations.filter(
    (loc) => loc.id !== world.location.id && !connectedIds.has(loc.id),
  );

  const remainingMinutes = getRemainingMinutes(world);
  const isTimeCritical =
    !world.finished && remainingMinutes !== null && remainingMinutes > 0 && remainingMinutes <= 10;

  // Track newly added clue IDs without flashing clues that were already present on initial load
  const [seenClueIds, setSeenClueIds] = useState<string[]>(() => world.clues.map((c) => c.id));
  const [freshClueIds, setFreshClueIds] = useState<string[]>([]);
  const currentClueIds = world.clues.map((c) => c.id);
  const newlyAdded = currentClueIds.filter((id) => !seenClueIds.includes(id));
  if (newlyAdded.length > 0) {
    setSeenClueIds((prev) => [...prev, ...newlyAdded]);
    setFreshClueIds(newlyAdded);
  } else if (currentClueIds.length < seenClueIds.length) {
    setSeenClueIds(currentClueIds);
    setFreshClueIds([]);
  }

  const isLampItem = (name: string) => storyTheme === 'ember_road' && /灯/.test(name);

  const findOption = (kind: string, targetId: string): ActionOption | undefined =>
    actionOptions.find((opt) => opt.kind === kind && opt.target_id === targetId);

  return (
    <div className={styles.notebook} data-open-trpg={isOpenTrpg ? 'true' : undefined}>
      <div className={styles.sceneHeading}>
        <p className={styles.tag}>
          <MapPin size={14} />
          {world.finished ? '收场时所在' : '此刻所在'}
        </p>
        <h2>{world.location.name}</h2>
        {!isDnd5e && (
          <div
            className={`${styles.sceneTimeRow} ${
              isTimeCritical || isDeadlineStage ? styles.sceneTimeUrgent : ''
            }`}
            data-testid="scene-time-row"
          >
            <p className={styles.sceneTime}>{world.time}</p>
            {isDeadlineStage ? (
              <span className={styles.urgentBadge} data-testid="deadline-frozen-badge">
                <Clock size={11} />
                时钟冻结 · 最后对质
              </span>
            ) : (
              isTimeCritical && (
                <span
                  className={`${styles.urgentBadge} ${styles.urgentBadgePulse}`}
                  data-testid="time-urgent-badge"
                >
                  <Clock size={11} />
                  仅余 {remainingMinutes} 分钟
                </span>
              )
            )}
          </div>
        )}
        {world.weather && (
          <p className={styles.weather}>
            <CloudRain size={15} />
            <span>{world.weather}</span>
          </p>
        )}
      </div>

      {dnd && (() => {
        const mapTokens = dnd.tactical_map?.tokens ?? [];
        const cellFt = dnd.tactical_map?.cell_ft || 5;
        const pcTok = mapTokens.find((t) => t.kind === 'pc');
        const visibleCreatures = mapTokens.filter(
          (t) =>
            (t.kind === 'pc' || t.kind === 'ally' || t.kind === 'hostile') &&
            !t.dead &&
            (typeof t.hp !== 'number' || t.hp > 0 || t.kind === 'ally' || t.kind === 'pc'),
        );
        const magicItems = dnd.magic_items ?? [];
        const hasMagicSection = Boolean(dnd.attunement || magicItems.length > 0);
        const canShortRest = !dndActionLocked && !dndInCombat;
        const canLongRest = !dndActionLocked && !dndInCombat;
        return (
          <div className={styles.dndBoard} data-testid="dnd-tactical-notebook">
            {showDockedHudCards && dnd.objective && (
              <div className={styles.dndDockedObjective}>
                <DndObjectivePanel dnd={dnd} layout="sidebar" />
              </div>
            )}

            {showDockedHudCards && dnd.companion && (
              <section className={styles.dndDockedSection} data-testid="dnd-notebook-companion">
                <div className={styles.sectionHeader}>
                  <h3>
                    <Users size={13} />
                    同行战友
                  </h3>
                  <span className={styles.hint}>战术姿态</span>
                </div>
                <DndCompanionPanel
                  dnd={dnd}
                  busy={dndActionLocked}
                  layout="sidebar"
                  onPrefillCommand={
                    world.finished ? undefined : onReplaceCommand ?? onPrefillAction
                  }
                />
              </section>
            )}

            <section data-testid="dnd-notebook-initiative">
              <div className={styles.sectionHeader}>
                <h3>
                  <Swords size={13} />
                  {dndInCombat ? `先攻序列 · 第 ${dnd.round || 1} 轮` : '战场态势'}
                </h3>
                <span className={styles.hint}>
                  {dndInCombat ? '回合制交战' : '公开视野'}
                </span>
              </div>

              {dndInCombat && dnd.initiative_order.length > 0 ? (
                <ul className={styles.dndInitList}>
                  {dnd.initiative_order.map((entry) => {
                    const hpPct =
                      typeof entry.hp === 'number' && typeof entry.max_hp === 'number' && entry.max_hp > 0
                        ? Math.max(0, Math.min(100, (entry.hp / entry.max_hp) * 100))
                        : null;
                    const focus =
                      entry.concentration ??
                      mapTokens.find((t) => t.kind === 'hostile' && t.id === entry.id)?.concentration;
                    return (
                      <li
                        key={entry.id}
                        className={`${styles.dndInitCard} ${
                          entry.faction === 'hostile' ? styles.dndInitHostile : styles.dndInitParty
                        } ${entry.active ? styles.dndInitActive : ''}`}
                      >
                        <div className={styles.dndInitHead}>
                          <span className={styles.dndInitScore}>{entry.initiative}</span>
                          <strong className={styles.dndInitName}>{entry.name}</strong>
                          {typeof entry.distance_ft === 'number' && (
                            <span className={styles.dndInitDist}>{entry.distance_ft}ft</span>
                          )}
                        </div>
                        {hpPct !== null && (
                          <div className={styles.dndInitHpRow}>
                            <Heart size={10} className={styles.dndHpIcon} aria-hidden="true" />
                            <span className={styles.dndHpTrack} aria-hidden="true">
                              <span
                                className={`${styles.dndHpFill} ${
                                  entry.faction === 'hostile' ? styles.dndHpHostile : styles.dndHpParty
                                }`}
                                style={{ width: `${hpPct}%` }}
                              />
                            </span>
                            <span className={styles.dndInitHpText}>
                              {entry.hp}/{entry.max_hp}
                            </span>
                          </div>
                        )}
                        {(focus || (entry.conditions && entry.conditions.length > 0)) && (
                          <div className={styles.dndInitTags}>
                            {focus && (
                              <span className={styles.dndConcPill}>专注:{focus.spell_name}</span>
                            )}
                            {entry.conditions?.map((cond) => (
                              <span key={cond} className={styles.dndCondPill}>
                                {cond}
                              </span>
                            ))}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              ) : visibleCreatures.length > 0 ? (
                <ul className={styles.dndInitList}>
                  {visibleCreatures.map((tok) => {
                    const dist =
                      pcTok && tok.kind !== 'pc'
                        ? Math.max(
                            Math.abs(pcTok.pos[0] - tok.pos[0]),
                            Math.abs(pcTok.pos[1] - tok.pos[1]),
                          ) * cellFt
                        : null;
                    const hpPct =
                      typeof tok.hp === 'number' && typeof tok.max_hp === 'number' && tok.max_hp > 0
                        ? Math.max(0, Math.min(100, (tok.hp / tok.max_hp) * 100))
                        : null;
                    return (
                      <li
                        key={tok.id}
                        className={`${styles.dndInitCard} ${
                          tok.kind === 'hostile' ? styles.dndInitHostile : styles.dndInitParty
                        }`}
                      >
                        <div className={styles.dndInitHead}>
                          <span className={styles.dndRoleDot}>
                            {tok.kind === 'pc' ? '我' : tok.kind === 'ally' ? '盟' : '敌'}
                          </span>
                          <strong className={styles.dndInitName}>{tok.label}</strong>
                          {dist !== null && <span className={styles.dndInitDist}>{dist}ft</span>}
                        </div>
                        {hpPct !== null && (
                          <div className={styles.dndInitHpRow}>
                            <Heart size={10} className={styles.dndHpIcon} aria-hidden="true" />
                            <span className={styles.dndHpTrack} aria-hidden="true">
                              <span
                                className={`${styles.dndHpFill} ${
                                  tok.kind === 'hostile' ? styles.dndHpHostile : styles.dndHpParty
                                }`}
                                style={{ width: `${hpPct}%` }}
                              />
                            </span>
                            <span className={styles.dndInitHpText}>
                              {tok.hp}/{tok.max_hp}
                            </span>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className={styles.quiet}>当前视野内未发现敌对目标。</p>
              )}
            </section>

            {dnd.summons.length > 0 && (
              <section data-testid="dnd-notebook-summons">
                <h3>
                  <Hand size={13} />
                  场上召唤物
                </h3>
                <ul className={styles.ledgerList}>
                  {dnd.summons.map((s) => (
                    <li key={s.id} className={styles.ledgerRow}>
                      <div className={styles.ledgerRowHead}>
                        <span className={styles.ledgerName}>{s.name}</span>
                        {typeof s.distance_ft === 'number' && (
                          <span className={styles.ledgerMeta}>{s.distance_ft}ft</span>
                        )}
                        {typeof s.remaining_rounds === 'number' && (
                          <span className={styles.ledgerStatePill}>余 {s.remaining_rounds} 轮</span>
                        )}
                      </div>
                      {(s.zone_name || s.holding) && (
                        <p className={styles.ledgerStatus}>
                          {[s.zone_name, s.holding ? `正持有「${s.holding}」` : '']
                            .filter(Boolean)
                            .join(' · ')}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {hasMagicSection && (
              <section data-testid="dnd-notebook-magic-items">
                <div className={styles.sectionHeader}>
                  <h3>
                    <Sparkles size={13} />
                    魔法物品与同调
                  </h3>
                  {dnd.attunement && (
                    <span className={styles.hint}>
                      同调 {dnd.attunement.used}/{dnd.attunement.max}
                    </span>
                  )}
                </div>
                {magicItems.length > 0 ? (
                  <ul className={styles.inventoryList}>
                    {magicItems.map((it) => (
                      <li key={it.id} className={styles.inventoryItem}>
                        <div className={styles.dndMagicMeta}>
                          <span className={styles.inventoryName}>{it.name}</span>
                          <span className={styles.dndMagicSub}>
                            {it.wand
                              ? `充能 ${it.charges ?? 0}/${it.max_charges ?? 7}`
                              : it.attuned
                                ? '已同调'
                                : it.worn
                                  ? '已装备'
                                  : it.summary}
                          </span>
                        </div>
                        <span className={styles.itemActions}>
                          {(it.can_attune || it.can_unattune) && (
                            <button
                              type="button"
                              className={styles.microBtn}
                              disabled={dndActionLocked}
                              onClick={() =>
                                onPrefillAction(
                                  it.can_unattune
                                    ? `短休并解除同调${it.name}`
                                    : `短休并同调${it.name}`,
                                )
                              }
                            >
                              {it.can_unattune ? '解调' : '同调'}
                            </button>
                          )}
                          {(it.can_equip || it.can_unequip) && (
                            <button
                              type="button"
                              className={styles.microBtn}
                              disabled={dndActionLocked}
                              onClick={() =>
                                onPrefillAction(it.can_unequip ? `卸下${it.name}` : `装备${it.name}`)
                              }
                            >
                              {it.can_unequip ? '卸下' : '装备'}
                            </button>
                          )}
                          {it.can_drink && (
                            <button
                              type="button"
                              className={styles.microBtn}
                              disabled={dndActionLocked}
                              onClick={() => onPrefillAction(`喝下${it.name}`)}
                            >
                              饮用
                            </button>
                          )}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className={styles.quiet}>尚未同调任何魔法物品。</p>
                )}
              </section>
            )}

            <section data-testid="dnd-notebook-rest-bar">
              <h3>
                <Sun size={13} />
                整备与休息
              </h3>
              <div className={styles.dndRestBar}>
                <button
                  type="button"
                  className={styles.dndRestBtn}
                  disabled={!canShortRest}
                  title={dndInCombat ? '交战中无法短休' : '预填短休整备指令（掷生命骰回复并恢复短休特性）'}
                  onClick={() => onPrefillAction('短休')}
                >
                  <Sun size={13} aria-hidden="true" />
                  短休整备
                </button>
                <button
                  type="button"
                  className={styles.dndRestBtn}
                  disabled={!canLongRest}
                  title={dndInCombat ? '交战中无法长休' : '预填长休回复指令（回复全生命、法术位并可换备武器精通）'}
                  onClick={() => onPrefillAction('长休')}
                >
                  <Moon size={13} aria-hidden="true" />
                  长休回复
                </button>
                <button
                  type="button"
                  className={styles.dndRestBtn}
                  disabled={dndActionLocked}
                  title="预填搜查周围环境指令"
                  onClick={() => onPrefillAction('仔细搜查周围')}
                >
                  <Search size={13} aria-hidden="true" />
                  搜查周围
                </button>
              </div>
            </section>
          </div>
        );
      })()}

      {world.combat && (
        <CombatPanel
          combat={world.combat}
          actionOptions={actionOptions}
          interactive={interactive}
          finished={world.finished}
          onExecuteAction={onExecuteAction}
        />
      )}

      {/* Hide appointment card during 02:10 deadline stage (single stage card lives in transcript) */}
      {!deadlineChoice && world.appointment && (
        <section
          className={`${styles.appointmentBox} ${isTimeCritical ? styles.appointmentUrgent : ''}`}
          data-testid="appointment-box"
        >
          <div className={styles.appointmentHead}>
            <h3>{world.appointment.label}</h3>
          </div>
          <p>
            {world.appointment.when} · {world.appointment.where}
          </p>
          {isOpenTrpg ? (
            <p className={styles.ledgerNote}>{world.appointment.action}</p>
          ) : (
            <button
              type="button"
              className={styles.linkBtn}
              disabled={!explorationInteractive}
              title={inCombat ? '交战中暂不可赴约' : undefined}
              onClick={() => onPrefillAction(world.appointment!.action)}
            >
              {world.appointment.action}
            </button>
          )}
        </section>
      )}

      {!!world.meetings?.length && (
        <section>
          <h3>约见</h3>
          <ul className={styles.clues}>
            {world.meetings.map((meeting) => (
              <li key={meeting.id}>
                {meeting.status} · {meeting.text}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <div className={styles.sectionHeader}>
          <h3>
            <Compass size={13} />
            {isOpenTrpg ? '已知空间' : '相连的路'}
          </h3>
          {!isOpenTrpg && interactive && world.location.connections.length > 0 && (inCombat || isDeadlineStage) && (
            <span className={styles.hint}>
              {inCombat ? '交战中暂不可离开' : '收场阶段暂不可离开'}
            </span>
          )}
        </div>
        {isOpenTrpg ? (
          world.location.connections.length > 0 || extraDiscoveredLocations.length > 0 ? (
            <div className={styles.ledgerStack} data-testid="open-trpg-locations">
              {world.location.connections.length > 0 && (
                <div className={styles.ledgerTagGroup}>
                  {world.location.connections.map((place) => {
                    const meta = discoveredLocations.find((d) => d.id === place.id);
                    return (
                      <span key={place.id} className={styles.ledgerTag}>
                        <span>{place.name}</span>
                        {meta?.dynamic && <em className={styles.dynamicPill}>新发现</em>}
                      </span>
                    );
                  })}
                </div>
              )}
              {extraDiscoveredLocations.length > 0 && (
                <div className={styles.ledgerSubGroup}>
                  <span className={styles.ledgerSubLabel}>其余已发现车厢 / 场所</span>
                  <div className={styles.ledgerTagGroup}>
                    {extraDiscoveredLocations.map((loc) => (
                      <span key={loc.id} className={`${styles.ledgerTag} ${styles.ledgerTagMuted}`}>
                        <span>{loc.name}</span>
                        {loc.dynamic && <em className={styles.dynamicPill}>新发现</em>}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <p className={styles.quiet}>可直接用语言探索列车其余车厢。</p>
          )
        ) : world.location.connections.length > 0 ? (
          <div className={styles.chipGroup}>
            {world.location.connections.map((place) => {
              const moveOpt = findOption('move', place.id);
              if (moveOpt) {
                const moveMins = getActionMinutes(moveOpt);
                const moveReaches = Boolean(moveOpt.reaches_deadline);
                return (
                  <button
                    key={place.id}
                    type="button"
                    className={`${styles.boundPlaceChip} ${
                      moveReaches ? styles.boundChipReachesDeadline : ''
                    }`}
                    disabled={!explorationInteractive}
                    title={
                      inCombat
                        ? '交战中暂不可离开'
                        : isDeadlineStage
                          ? '收场阶段暂不可离开'
                          : moveMins != null && moveMins > 0
                            ? `${moveOpt.label}（约耗时 ${moveMins} 分钟${
                                moveReaches ? '，此步将抵达截止时间' : ''
                              }）`
                            : moveReaches
                              ? `${moveOpt.label}（此步将抵达截止时间）`
                              : moveOpt.label
                    }
                    onClick={() =>
                      onExecuteAction({
                        action_id: moveOpt.id,
                        display_text: moveOpt.label,
                      })
                    }
                  >
                    <span>{place.name}</span>
                    {((moveMins != null && moveMins > 0) || moveReaches) && (
                      <span
                        className={`${styles.costBadge} ${
                          moveReaches ? styles.costBadgeDanger : ''
                        }`}
                      >
                        {moveMins != null && moveMins > 0
                          ? moveReaches
                            ? `≈${moveMins}分 · 触线`
                            : `≈${moveMins}分`
                          : '触线'}
                      </span>
                    )}
                  </button>
                );
              }
              return (
                <div key={place.id} className={styles.splitChip}>
                  <button
                    type="button"
                    className={styles.chipMain}
                    disabled={!explorationInteractive}
                    title={
                      inCombat
                        ? '交战中暂不可离开'
                        : isDeadlineStage
                          ? '收场阶段暂不可离开'
                          : `前往${place.name}`
                    }
                    onClick={() => onPrefillAction(`前往${place.name}`)}
                  >
                    <span>{place.name}</span>
                  </button>
                  {!world.finished && (
                    <button
                      type="button"
                      className={styles.chipGo}
                      disabled={!explorationInteractive}
                      aria-label={`前往${place.name}`}
                      title={
                        inCombat
                          ? '交战中暂不可离开'
                          : isDeadlineStage
                            ? '收场阶段暂不可离开'
                            : `前往${place.name}`
                      }
                      onClick={() => onExecuteAction({ player_text: `前往${place.name}` })}
                    >
                      <ArrowRight size={12} />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          <p className={styles.quiet}>
            {isDeadlineStage ? '此刻已封锁，请直接做出最终抉择。' : '此处没有岔路。'}
          </p>
        )}
      </section>

      {!dnd && (
      <section>
        <div className={styles.sectionHeader}>
          <h3>
            <Users size={13} />
            {world.finished ? '收场时在场' : '眼前的人'}
          </h3>
          {interactive && world.npcs.length > 0 && (inCombat || isDeadlineStage) && (
            <span className={styles.hint}>
              {inCombat ? '交战中暂不可交谈' : '收场阶段请直接抉择'}
            </span>
          )}
        </div>
        {readOnlyNpcs ? (
          world.npcs.length > 0 ? (
            <ul className={styles.ledgerList} data-testid="open-trpg-npcs">
              {world.npcs.map((npc) => (
                <li key={npc.id} className={styles.ledgerRow}>
                  <div className={styles.ledgerRowHead}>
                    <span className={styles.ledgerName}>{npc.name}</span>
                    {npc.role && <span className={styles.ledgerMeta}>{npc.role}</span>}
                    {npc.dynamic && <em className={styles.dynamicPill}>新登场</em>}
                  </div>
                  {npc.status && <p className={styles.ledgerStatus}>{npc.status}</p>}
                </li>
              ))}
            </ul>
          ) : (
            <p className={styles.quiet}>
              {isDnd5e ? '当前区域内暂无其他可见角色。' : '此刻只有你自己。'}
            </p>
          )
        ) : world.npcs.length > 0 ? (
          <div className={styles.chipGroup}>
            {world.npcs.map((npc) => {
              const talkOpt = findOption('talk', npc.id);
              if (talkOpt) {
                const talkMins = getActionMinutes(talkOpt);
                const talkReaches = Boolean(talkOpt.reaches_deadline);
                return (
                  <button
                    key={npc.id}
                    type="button"
                    className={`${styles.npcChip} ${
                      talkReaches ? styles.boundChipReachesDeadline : ''
                    }`}
                    disabled={!explorationInteractive}
                    title={
                      inCombat
                        ? '交战中暂不可交谈'
                        : isDeadlineStage
                          ? '收场阶段请直接做出最终抉择'
                          : talkMins != null && talkMins > 0
                            ? `${talkOpt.label}（约耗时 ${talkMins} 分钟${
                                talkReaches ? '，此步将抵达截止时间' : ''
                              }）`
                            : talkReaches
                              ? `${talkOpt.label}（此步将抵达截止时间）`
                              : talkOpt.label
                    }
                    onClick={() =>
                      onExecuteAction({
                        action_id: talkOpt.id,
                        display_text: talkOpt.label,
                      })
                    }
                  >
                    <MessageSquare size={12} />
                    <span>{npc.name}</span>
                    {((talkMins != null && talkMins > 0) || talkReaches) && (
                      <span
                        className={`${styles.costBadge} ${
                          talkReaches ? styles.costBadgeDanger : ''
                        }`}
                      >
                        {talkMins != null && talkMins > 0
                          ? talkReaches
                            ? `≈${talkMins}分 · 触线`
                            : `≈${talkMins}分`
                          : '触线'}
                      </span>
                    )}
                  </button>
                );
              }
              return (
                <button
                  key={npc.id}
                  type="button"
                  className={styles.npcChip}
                  disabled={!explorationInteractive}
                  title={
                    inCombat
                      ? '交战中暂不可交谈'
                      : isDeadlineStage
                        ? '收场阶段请直接做出最终抉择'
                        : `向${npc.name}询问…`
                  }
                  onClick={() => onPrefillAction(`向${npc.name}询问：`)}
                >
                  <MessageSquare size={12} />
                  <span>{npc.name}</span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className={styles.quiet}>此刻只有你自己。</p>
        )}
      </section>
      )}

      <section>
        <div className={styles.sectionHeader}>
          <h3>
            <Backpack size={13} />
            随身物品
          </h3>
          {interactive && world.inventory.length > 0 && (inCombat || isDeadlineStage) && (
            <span className={styles.hint}>
              {inCombat ? '交战中暂不可操作' : '收场阶段请直接抉择'}
            </span>
          )}
        </div>
        {isOpenTrpg ? (
          world.inventory.length > 0 ? (
            <ul className={styles.ledgerList} data-testid="open-trpg-inventory">
              {world.inventory.map((item) => (
                <li key={item.id} className={styles.ledgerRow}>
                  <div className={styles.ledgerRowHead}>
                    <span className={styles.ledgerName}>{item.name}</span>
                    {item.state && <span className={styles.ledgerStatePill}>{item.state}</span>}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className={styles.quiet}>空着手。</p>
          )
        ) : world.inventory.length > 0 ? (
          <ul className={styles.inventoryList}>
            {world.inventory.map((item) => {
              const showOpt = findOption('show', item.id);
              const lampAccent = isLampItem(item.name);
              return (
                <li
                  key={item.id}
                  className={`${styles.inventoryItem} ${lampAccent ? styles.inventoryItemLamp : ''}`}
                >
                  <span className={styles.inventoryName}>
                    {lampAccent && <Flame size={12} className={styles.lampIcon} />}
                    <span>{item.name}</span>
                  </span>
                  {!world.finished && (
                    <span className={styles.itemActions}>
                      <button
                        type="button"
                        className={styles.microBtn}
                        disabled={!explorationInteractive}
                        title={
                          inCombat
                            ? '交战中暂不可查看物品'
                            : isDeadlineStage
                              ? '收场阶段请直接做出最终抉择'
                              : `查看${item.name}`
                        }
                        onClick={() => onPrefillAction(`仔细查看${item.name}`)}
                      >
                        <Eye size={11} />
                        查看
                      </button>
                      {showOpt ? (
                        (() => {
                          const showMins = getActionMinutes(showOpt);
                          const showReaches = Boolean(showOpt.reaches_deadline);
                          return (
                            <button
                              type="button"
                              className={`${styles.microBtn} ${styles.microBtnDirect} ${
                                showReaches ? styles.microBtnDanger : ''
                              }`}
                              disabled={!explorationInteractive}
                              title={
                                inCombat
                                  ? '交战中暂不可出示物品'
                                  : isDeadlineStage
                                    ? '收场阶段请直接做出最终抉择'
                                    : showMins != null && showMins > 0
                                      ? `${showOpt.label}（约耗时 ${showMins} 分钟${
                                          showReaches ? '，此步将抵达截止时间' : ''
                                        }）`
                                      : showReaches
                                        ? `${showOpt.label}（此步将抵达截止时间）`
                                        : showOpt.label
                              }
                              onClick={() =>
                                onExecuteAction({
                                  action_id: showOpt.id,
                                  display_text: showOpt.label,
                                })
                              }
                            >
                              <Hand size={11} />
                              出示
                              {((showMins != null && showMins > 0) || showReaches) && (
                                <span className={styles.microCost}>
                                  {showMins != null && showMins > 0
                                    ? showReaches
                                      ? `≈${showMins}分·触线`
                                      : `≈${showMins}分`
                                    : '触线'}
                                </span>
                              )}
                            </button>
                          );
                        })()
                      ) : (
                        <button
                          type="button"
                          className={styles.microBtn}
                          disabled={!explorationInteractive}
                          title={
                            inCombat
                              ? '交战中暂不可出示物品'
                              : isDeadlineStage
                                ? '收场阶段请直接做出最终抉择'
                                : `出示${item.name}`
                          }
                          onClick={() => onPrefillAction(`出示${item.name}给眼前的人看`)}
                        >
                          <Hand size={11} />
                          出示
                        </button>
                      )}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        ) : (
          <p className={styles.quiet}>空着手。</p>
        )}
      </section>

      {!!world.witnesses?.length && (
        <section>
          <h3>见证人</h3>
          <ul className={styles.clues}>
            {world.witnesses.map((entry) => (
              <li key={entry.id}>{entry.text}</li>
            ))}
          </ul>
        </section>
      )}

      {!!world.receipts?.length && (
        <section>
          <h3>经手记录</h3>
          <ul className={styles.clues}>
            {world.receipts.map((entry) => (
              <li key={entry.item}>{entry.text}</li>
            ))}
          </ul>
        </section>
      )}

      {!!world.agreements?.length && (
        <section>
          <h3>当面约定</h3>
          <ul className={styles.clues}>
            {world.agreements.map((deal) => (
              <li key={deal.id}>
                {deal.followup ? `${world.time} · ` : ''}
                {deal.status} · {deal.text}
                {deal.followup && <p className={styles.followup}>{deal.followup}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {(!isDnd5e || world.clues.length > 0) && (
        <section>
          <h3>已知线索</h3>
          {world.clues.length ? (
            <ul className={styles.clues}>
              {world.clues.map((clue) => {
                const isLinkCard = /^对照[：:]/.test(clue.text.trim());
                const isFresh = freshClueIds.includes(clue.id);
                return (
                  <li
                    key={clue.id}
                    className={`${isLinkCard ? styles.clueLinkCard : ''} ${
                      isFresh ? styles.clueFresh : ''
                    }`}
                  >
                    <span>{clue.text}</span>
                    {isOpenTrpg && clue.source && (
                      <span className={styles.clueSource}>{clue.source}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className={styles.quiet}>还没有记下线索。</p>
          )}
        </section>
      )}
    </div>
  );
}
