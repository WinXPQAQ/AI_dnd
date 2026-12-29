import type { TurnChange, TurnDiffBadge, TurnDiffSummary, WorldView } from '../types';

function mapChangeKind(kind: string): TurnDiffBadge['kind'] {
  switch (kind) {
    case 'time':
      return 'time';
    case 'location':
      return 'location';
    case 'inventory':
    case 'item':
      return 'item';
    case 'clue':
      return 'clue';
    case 'npc':
      return 'npc';
    case 'agreement':
      return 'agreement';
    case 'combat':
      return 'combat';
    case 'upgrade':
      return 'upgrade';
    default:
      return 'clue';
  }
}

function formatChangeText(change: TurnChange): string {
  const label = change.label.trim();
  if (!label) return '';
  if (change.op === 'add') {
    if (
      (change.kind === 'inventory' || change.kind === 'clue' || change.kind === 'agreement') &&
      !/^[+＋得新]/.test(label)
    ) {
      return `+ ${label}`;
    }
    return label;
  }
  if (change.op === 'remove') {
    if (
      change.kind !== 'time' &&
      change.kind !== 'location' &&
      !/^[-−交离失]/.test(label)
    ) {
      return `− ${label}`;
    }
    return label;
  }
  return label;
}

export function computeDiffFromChanges(
  turn: number,
  changes: TurnChange[] | null | undefined,
): TurnDiffSummary | null {
  if (!Array.isArray(changes) || changes.length === 0) return null;
  const badges: TurnDiffBadge[] = [];
  for (const item of changes) {
    // Narration already conveys arriving at a location; omit redundant movement chips.
    if (item.kind === 'location') continue;
    const text = formatChangeText(item);
    if (!text) continue;
    badges.push({
      kind: mapChangeKind(item.kind),
      text,
    });
  }
  return badges.length > 0 ? { turn, badges } : null;
}

export function computeCombatDiffBadges(
  prev: WorldView | null | undefined,
  next: WorldView,
): TurnDiffBadge[] {
  const prevCombat = prev?.combat;
  const nextCombat = next.combat;
  if (!prevCombat || !nextCombat) return [];

  const badges: TurnDiffBadge[] = [];
  const sameLocation = prev.location.id === next.location.id;
  const nextAvailableIds = new Set(nextCombat.available_encounters.map((enemy) => enemy.id));
  if (nextCombat.encounter) {
    nextAvailableIds.add(nextCombat.encounter.id);
  }

  // 1. Defeated opponents
  const defeatedNames: string[] = [];
  const seenDefeated = new Set<string>();
  if (
    prevCombat.encounter &&
    nextCombat.encounter?.id !== prevCombat.encounter.id &&
    !nextAvailableIds.has(prevCombat.encounter.id) &&
    nextCombat.hp > 0 &&
    (sameLocation || nextCombat.xp > prevCombat.xp)
  ) {
    defeatedNames.push(prevCombat.encounter.name);
    seenDefeated.add(prevCombat.encounter.id);
  }
  if (sameLocation && nextCombat.xp > prevCombat.xp) {
    for (const enemy of prevCombat.available_encounters) {
      if (!seenDefeated.has(enemy.id) && !nextAvailableIds.has(enemy.id)) {
        defeatedNames.push(enemy.name);
        seenDefeated.add(enemy.id);
      }
    }
  }
  if (defeatedNames.length > 0) {
    badges.push({ kind: 'combat', text: `击败${defeatedNames.join('、')}` });
  }

  // 2. Stat upgrades (attack / defense / max_hp)
  const atkDelta = nextCombat.attack - prevCombat.attack;
  const defDelta = nextCombat.defense - prevCombat.defense;
  const maxHpDelta = nextCombat.max_hp - prevCombat.max_hp;
  if (atkDelta > 0) {
    badges.push({ kind: 'upgrade', text: `攻击 +${atkDelta}` });
  }
  if (defDelta > 0) {
    badges.push({ kind: 'upgrade', text: `防御 +${defDelta}` });
  }
  if (maxHpDelta > 0) {
    badges.push({ kind: 'upgrade', text: `生命上限 +${maxHpDelta}` });
  }

  // 3. HP changes (skip pure max_hp upgrade mirror when hp rose solely by maxHpDelta)
  const hpDelta = nextCombat.hp - prevCombat.hp;
  if (hpDelta !== 0 && !(maxHpDelta > 0 && hpDelta === maxHpDelta)) {
    const sign = hpDelta > 0 ? '+' : '';
    badges.push({
      kind: 'combat',
      text: `生命 ${sign}${hpDelta}（${nextCombat.hp}/${nextCombat.max_hp}）`,
    });
  }

  // 4. XP gained
  const xpDelta = nextCombat.xp - prevCombat.xp;
  if (xpDelta > 0) {
    badges.push({ kind: 'combat', text: `经验 +${xpDelta}` });
  }

  // 5. Level up
  if (nextCombat.level > prevCombat.level) {
    const ptsSuffix =
      nextCombat.unspent_points > 0 ? `（可加点 ${nextCombat.unspent_points}）` : '';
    badges.push({
      kind: 'upgrade',
      text: `升至 Lv.${nextCombat.level}${ptsSuffix}`,
    });
  }

  return badges;
}

export function computeDndEncounterDiffBadges(
  prev: WorldView | null | undefined,
  next: WorldView,
): TurnDiffBadge[] {
  if (next.mode !== 'dnd5e' || !prev?.dnd5e || !next.dnd5e) return [];
  const p = prev.dnd5e;
  const n = next.dnd5e;
  const badges: TurnDiffBadge[] = [];
  const nextLabel = n.encounter_label || '遭遇战';

  if (n.encounter_status === 'active' && n.encounter_id && n.encounter_id !== p.encounter_id) {
    badges.push({
      kind: 'combat',
      text: p.encounter_id ? `切入新遇敌 · ${nextLabel}` : `进入遇敌 · ${nextLabel}`,
    });
  } else if (
    p.encounter_status === 'paused' &&
    n.encounter_status === 'active' &&
    p.encounter_id === n.encounter_id
  ) {
    badges.push({ kind: 'combat', text: `恢复遇敌 · ${nextLabel}` });
  } else if (p.encounter_status === 'active' && n.encounter_status === 'paused') {
    badges.push({ kind: 'combat', text: '战斗暂离（先攻保留）' });
  }

  const prevDone = p.completed_encounters_count ?? 0;
  const nextDone = n.completed_encounters_count ?? 0;
  // Switching from a paused encounter directly into a new active encounter increments
  // completed_encounters_count in the same commit; only report clear when the current
  // projected encounter status is actually 'ended'.
  if (
    n.encounter_status === 'ended' &&
    n.encounter_outcome !== 'defeat' &&
    n.objective?.kind !== 'defeat' &&
    (p.encounter_status !== 'ended' || nextDone > prevDone)
  ) {
    const withdrew = n.encounter_outcome === 'retreated';
    badges.push({
      kind: withdrew ? 'combat' : 'upgrade',
      text: `${n.encounter_label || '遇敌'}${withdrew ? '已脱战' : '已清场'}`,
    });
  }

  if (
    n.objective?.status === 'completed' &&
    p.objective?.status !== 'completed'
  ) {
    badges.push({ kind: 'upgrade', text: '冒险通关' });
  }

  return badges;
}

function collectReportedFallen(changes?: TurnChange[] | null): {
  ids: Set<string>;
  names: Set<string>;
} {
  const ids = new Set<string>();
  const names = new Set<string>();
  if (!Array.isArray(changes)) return { ids, names };
  for (const item of changes) {
    const label = (item.label ?? '').trim();
    if (!/(阵亡|倒下)/.test(label)) continue;
    if (item.target_id) ids.add(item.target_id);
    if (item.id) ids.add(item.id);
    if (item.target_name) names.add(item.target_name.trim());
    const extracted = label.replace(/(?:已)?(?:阵亡|倒下).*$/, '').trim();
    if (extracted) names.add(extracted);
  }
  return { ids, names };
}

export function computeWorldDiff(
  turn: number,
  prev: WorldView | null | undefined,
  next: WorldView,
  serverChanges?: TurnChange[] | null,
): TurnDiffSummary | null {
  if (!prev) return null;
  const badges: TurnDiffBadge[] = [];

  if (prev.time !== next.time || prev.minute !== next.minute || prev.day !== next.day) {
    const deltaMin = prev.day === next.day ? next.minute - prev.minute : 0;
    const suffix = deltaMin > 0 ? ` (+${deltaMin}分)` : '';
    badges.push({ kind: 'time', text: `${next.time}${suffix}` });
  }

  const prevItems = new Set(prev.inventory.map((i) => i.id));
  const nextItems = new Set(next.inventory.map((i) => i.id));
  const addedItems = next.inventory.filter((i) => !prevItems.has(i.id));
  const removedItems = prev.inventory.filter((i) => !nextItems.has(i.id));
  if (addedItems.length) {
    badges.push({
      kind: 'item',
      text:
        addedItems.length === 1 ? `得「${addedItems[0].name}」` : `新物品 +${addedItems.length}`,
    });
  }
  if (removedItems.length) {
    badges.push({
      kind: 'item',
      text:
        removedItems.length === 1
          ? `交出「${removedItems[0].name}」`
          : `交出物品 ${removedItems.length}`,
    });
  }

  const prevClues = new Set(prev.clues.map((c) => c.id));
  const addedClues = next.clues.filter((c) => !prevClues.has(c.id));
  if (addedClues.length) {
    badges.push({ kind: 'clue', text: `新线索 +${addedClues.length}` });
  }

  const prevAgreements = new Set((prev.agreements ?? []).map((a) => `${a.id}:${a.status}`));
  const changedAgreements = (next.agreements ?? []).filter(
    (a) => !prevAgreements.has(`${a.id}:${a.status}`),
  );
  if (changedAgreements.length) {
    badges.push({
      kind: 'agreement',
      text:
        changedAgreements.length === 1
          ? `约定：${changedAgreements[0].status}`
          : `约定更新 ${changedAgreements.length}`,
    });
  }

  if (prev.location.id === next.location.id) {
    const prevNpcs = new Set(prev.npcs.map((n) => n.id));
    const nextNpcs = new Set(next.npcs.map((n) => n.id));
    // A visible actor can cross a zone boundary without crossing the edge of sight.
    const lighting = next.dnd5e?.lighting_enabled;
    const isDnd5e = next.mode === 'dnd5e' && Boolean(next.dnd5e);
    const reportedFallen = collectReportedFallen(serverChanges);
    const entered = next.npcs.filter((n) => !prevNpcs.has(n.id) && !(
      lighting && prev.dnd5e?.tactical_map?.tokens.some((t) => t.id === n.id)
    ));
    const rawLeft = prev.npcs.filter((n) => !nextNpcs.has(n.id) && !(
      lighting && next.dnd5e?.tactical_map?.tokens.some((t) => t.id === n.id)
    ));

    const prevTokens = prev.dnd5e?.tactical_map?.tokens ?? [];
    const nextTokens = next.dnd5e?.tactical_map?.tokens ?? [];
    const prevInit = prev.dnd5e?.initiative_order ?? [];
    const nextInit = next.dnd5e?.initiative_order ?? [];

    const diedNames: string[] = [];
    const downedNames: string[] = [];
    const genuinelyLeft: typeof rawLeft = [];

    for (const npc of rawLeft) {
      if (reportedFallen.ids.has(npc.id) || reportedFallen.names.has(npc.name)) {
        continue;
      }
      if (isDnd5e) {
        const nextTok = nextTokens.find((t) => t.id === npc.id);
        const prevTok = prevTokens.find((t) => t.id === npc.id);
        const nextEntry = nextInit.find((e) => e.id === npc.id);
        const prevEntry = prevInit.find((e) => e.id === npc.id);
        const isCompanion = next.dnd5e?.companion?.id === npc.id;
        const companionDead = Boolean(isCompanion && next.dnd5e?.companion?.dead);
        const companionDown = Boolean(
          isCompanion &&
            !companionDead &&
            typeof next.dnd5e?.companion?.hp === 'number' &&
            next.dnd5e.companion.hp <= 0,
        );

        if (nextTok?.dead || companionDead) {
          diedNames.push(npc.name);
          continue;
        }
        if (
          nextTok?.unconscious ||
          companionDown ||
          (typeof nextTok?.hp === 'number' && nextTok.hp <= 0) ||
          (typeof nextEntry?.hp === 'number' && nextEntry.hp <= 0)
        ) {
          downedNames.push(npc.name);
          continue;
        }

        const wasHostile =
          prevTok?.kind === 'hostile' ||
          prevEntry?.faction === 'hostile' ||
          /敌|哥布林|邪教|骷髅|食尸鬼|狼|匪|强盗|卫兵|守卫|弓手|弩手|斥候|兽人|幽影|尸/.test(
            `${npc.name} ${npc.role ?? ''}`,
          );
        if (wasHostile && next.dnd5e?.encounter_outcome !== 'retreated') {
          if (!lighting) {
            diedNames.push(npc.name);
            continue;
          }
          // Under dynamic lighting, a vanished hostile may be slain or obscured; only mark fallen if cleared or corpse present.
          const clearedThisTurn =
            next.dnd5e?.encounter_outcome === 'cleared' ||
            (next.dnd5e?.completed_encounters_count ?? 0) >
              (prev.dnd5e?.completed_encounters_count ?? 0);
          if (clearedThisTurn) {
            diedNames.push(npc.name);
            continue;
          }
        }
      }
      genuinelyLeft.push(npc);
    }

    if (entered.length) {
      const names = entered.map((n) => n.name).join('、');
      badges.push({ kind: 'npc', text: lighting ? `现在能看见${names}` : `${names}到场` });
    }
    if (diedNames.length) {
      badges.push({ kind: 'combat', text: `${diedNames.join('、')}阵亡` });
    }
    if (downedNames.length) {
      badges.push({ kind: 'combat', text: `${downedNames.join('、')}倒下` });
    }
    if (genuinelyLeft.length) {
      const names = genuinelyLeft.map((n) => n.name).join('、');
      badges.push({ kind: 'npc', text: lighting ? `已看不见${names}` : `${names}离开` });
    }
  }

  badges.push(...computeCombatDiffBadges(prev, next));
  badges.push(...computeDndEncounterDiffBadges(prev, next));

  return badges.length > 0 ? { turn, badges } : null;
}

export function computeTurnDiff(
  turn: number,
  prev: WorldView | null | undefined,
  next: WorldView,
  serverChanges?: TurnChange[] | null,
): TurnDiffSummary | null {
  const fromServer = computeDiffFromChanges(turn, serverChanges);
  if (!fromServer) return computeWorldDiff(turn, prev, next, serverChanges);

  const legacyCombatBadges = computeCombatDiffBadges(prev, next);
  const dndEncounterBadges = computeDndEncounterDiffBadges(prev, next);
  if (legacyCombatBadges.length === 0 && dndEncounterBadges.length === 0) return fromServer;

  const serverKinds = new Set(fromServer.badges.map((badge) => badge.kind));
  const seenTexts = new Set(fromServer.badges.map((badge) => badge.text));
  const merged = [...fromServer.badges];

  for (const badge of legacyCombatBadges) {
    if (serverKinds.has(badge.kind) || seenTexts.has(badge.text)) {
      continue;
    }
    merged.push(badge);
    seenTexts.add(badge.text);
  }
  for (const badge of dndEncounterBadges) {
    if (seenTexts.has(badge.text)) {
      continue;
    }
    merged.push(badge);
    seenTexts.add(badge.text);
  }

  return merged.length > 0 ? { turn, badges: merged } : null;
}
