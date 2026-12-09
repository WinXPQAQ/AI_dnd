import type { TurnDiffBadge, TurnDiffSummary, TurnTrace, WorldView } from '../types';

export function computeTurnDiff(
  turn: number,
  prev: WorldView | null | undefined,
  next: WorldView,
  trace?: TurnTrace | null,
): TurnDiffSummary | null {
  const badges: TurnDiffBadge[] = [];

  if (trace?.world_diff) {
    const wd = trace.world_diff;
    if (wd.time_to && wd.time_to !== wd.time_from) {
      const delta = typeof wd.time_delta_min === 'number' && wd.time_delta_min > 0
        ? ` (+${wd.time_delta_min}分)`
        : '';
      badges.push({ kind: 'time', text: `${wd.time_to}${delta}` });
    } else if (prev && prev.time !== next.time) {
      badges.push({ kind: 'time', text: next.time });
    }

    if (wd.location_to && wd.location_to !== wd.location_from) {
      badges.push({ kind: 'location', text: `移步至${wd.location_to}` });
    } else if (prev && prev.location.id !== next.location.id) {
      badges.push({ kind: 'location', text: `移步至${next.location.name}` });
    }

    if (wd.items_added?.length) {
      badges.push({
        kind: 'item',
        text: wd.items_added.length === 1 ? `得「${wd.items_added[0]}」` : `新物品 +${wd.items_added.length}`,
      });
    }
    if (wd.items_removed?.length) {
      badges.push({
        kind: 'item',
        text: wd.items_removed.length === 1 ? `交出「${wd.items_removed[0]}」` : `交出物品 ${wd.items_removed.length}`,
      });
    }
    if (wd.clues_added?.length) {
      badges.push({ kind: 'clue', text: `新线索 +${wd.clues_added.length}` });
    }
    if (wd.npcs_entered?.length) {
      badges.push({ kind: 'npc', text: `${wd.npcs_entered.join('、')}到场` });
    }
    if (wd.npcs_left?.length) {
      badges.push({ kind: 'npc', text: `${wd.npcs_left.join('、')}离开` });
    }
    if (badges.length > 0) return { turn, badges };
  }

  if (!prev) return null;

  if (prev.time !== next.time || prev.minute !== next.minute || prev.day !== next.day) {
    const deltaMin = prev.day === next.day ? next.minute - prev.minute : 0;
    const suffix = deltaMin > 0 ? ` (+${deltaMin}分)` : '';
    badges.push({ kind: 'time', text: `${next.time}${suffix}` });
  }

  if (prev.location.id !== next.location.id) {
    badges.push({ kind: 'location', text: `移步至${next.location.name}` });
  }

  const prevItems = new Set(prev.inventory.map((i) => i.id));
  const nextItems = new Set(next.inventory.map((i) => i.id));
  const addedItems = next.inventory.filter((i) => !prevItems.has(i.id));
  const removedItems = prev.inventory.filter((i) => !nextItems.has(i.id));
  if (addedItems.length) {
    badges.push({
      kind: 'item',
      text: addedItems.length === 1 ? `得「${addedItems[0].name}」` : `新物品 +${addedItems.length}`,
    });
  }
  if (removedItems.length) {
    badges.push({
      kind: 'item',
      text: removedItems.length === 1 ? `交出「${removedItems[0].name}」` : `交出物品 ${removedItems.length}`,
    });
  }

  const prevClues = new Set(prev.clues.map((c) => c.id));
  const addedClues = next.clues.filter((c) => !prevClues.has(c.id));
  if (addedClues.length) {
    badges.push({ kind: 'clue', text: `新线索 +${addedClues.length}` });
  }

  if (prev.location.id === next.location.id) {
    const prevNpcs = new Set(prev.npcs.map((n) => n.id));
    const nextNpcs = new Set(next.npcs.map((n) => n.id));
    const entered = next.npcs.filter((n) => !prevNpcs.has(n.id));
    const left = prev.npcs.filter((n) => !nextNpcs.has(n.id));
    if (entered.length) {
      badges.push({ kind: 'npc', text: `${entered.map((n) => n.name).join('、')}到场` });
    }
    if (left.length) {
      badges.push({ kind: 'npc', text: `${left.map((n) => n.name).join('、')}离开` });
    }
  }

  return badges.length > 0 ? { turn, badges } : null;
}

export function deriveDiffFromTrace(trace: TurnTrace): TurnDiffSummary | null {
  const wd = trace.world_diff;
  if (!wd) return null;
  const badges: TurnDiffBadge[] = [];
  if (wd.time_to && wd.time_to !== wd.time_from) {
    const delta = typeof wd.time_delta_min === 'number' && wd.time_delta_min > 0
      ? ` (+${wd.time_delta_min}分)`
      : '';
    badges.push({ kind: 'time', text: `${wd.time_to}${delta}` });
  }
  if (wd.location_to && wd.location_to !== wd.location_from) {
    badges.push({ kind: 'location', text: `移步至${wd.location_to}` });
  }
  if (wd.items_added?.length) {
    badges.push({
      kind: 'item',
      text: wd.items_added.length === 1 ? `得「${wd.items_added[0]}」` : `新物品 +${wd.items_added.length}`,
    });
  }
  if (wd.items_removed?.length) {
    badges.push({
      kind: 'item',
      text: wd.items_removed.length === 1 ? `交出「${wd.items_removed[0]}」` : `交出物品 ${wd.items_removed.length}`,
    });
  }
  if (wd.clues_added?.length) {
    badges.push({ kind: 'clue', text: `新线索 +${wd.clues_added.length}` });
  }
  if (wd.npcs_entered?.length) {
    badges.push({ kind: 'npc', text: `${wd.npcs_entered.join('、')}到场` });
  }
  if (wd.npcs_left?.length) {
    badges.push({ kind: 'npc', text: `${wd.npcs_left.join('、')}离开` });
  }
  return badges.length > 0 ? { turn: trace.turn, badges } : null;
}
