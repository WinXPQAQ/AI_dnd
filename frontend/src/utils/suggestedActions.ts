import type { SuggestedAction, WorldView } from '../types';
import type { Dnd5eView, DndTacticalBarrier, DndTacticalMap, DndTacticalToken } from '../types/dnd5e';
import { getActionMinutes } from './timePressure';

// Free exploration can auto-wait six seconds. A paused encounter keeps its turn.
export function tracksTurnEconomy(dnd: Dnd5eView | undefined): boolean {
  return dnd?.mode === 'turn_based' || dnd?.encounter_status === 'paused';
}

// Prefer the starting flask while held. A picked-up flask must be named
// explicitly once the starting item has been spent.
export function heldOilName(inventory: WorldView['inventory']): string | undefined {
  if (inventory.some((item) => item.name.includes('随身灯油'))) return '随身灯油';
  return inventory.find((item) => /灯油|油壶/.test(item.name))?.name;
}

export function oilAt(map: DndTacticalMap | null | undefined, x: number, y: number): boolean {
  return Boolean(map?.areas?.some((a) =>
    (a.kind === 'oil' || a.kind === 'burning_oil') && a.cells.some(([ax, ay]) => ax === x && ay === y),
  ));
}

export function lowestAvailableSlot(dnd: Dnd5eView | undefined, minLevel: number): number | null {
  if (!dnd) return null;
  // Exploration auto-waits only after the main action has been spent.
  const canAutoWait = !tracksTurnEconomy(dnd) && !dnd.economy.action;
  if (dnd.economy.quickened_used_this_turn || (dnd.economy.leveled_slot_used_this_turn && !canAutoWait)) {
    return null;
  }
  const levels = Object.entries(dnd.spell_slots)
    .filter(([lvl, tier]) => Number(lvl) >= minLevel && (tier?.current ?? 0) > 0)
    .map(([lvl]) => Number(lvl))
    .sort((a, b) => a - b);
  return levels[0] ?? null;
}

export function lowestAvailableSlotNoAutoWait(dnd: Dnd5eView | undefined, minLevel: number): number | null {
  if (!dnd) return null;
  if (dnd.economy.leveled_slot_used_this_turn || dnd.economy.quickened_used_this_turn) return null;
  const levels = Object.entries(dnd.spell_slots)
    .filter(([lvl, tier]) => Number(lvl) >= minLevel && (tier?.current ?? 0) > 0)
    .map(([lvl]) => Number(lvl))
    .sort((a, b) => a - b);
  return levels[0] ?? null;
}

export function explicitSlotZh(slot: number): string {
  return ({ 1: '一环', 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[slot] ?? `${slot}环`);
}

// A bonus action alone cannot trigger the engine's free-exploration auto-wait.
export function canOfferShieldOfFaith(dnd: Dnd5eView | undefined, slot: number | null): boolean {
  return Boolean(
    dnd &&
      !dnd.silenced &&
      (dnd.economy.bonus_action || (!tracksTurnEconomy(dnd) && !dnd.economy.action)) &&
      dnd.actor.prepared?.some((s) => s.includes('虔诚护盾')) &&
      slot !== null &&
      !dnd.concentration &&
      !dnd.shield_of_faith,
  );
}

export function canOfferHuntersMarkFree(dnd: Dnd5eView | undefined): boolean {
  return Boolean(
    dnd &&
      !dnd.silenced &&
      (dnd.economy.bonus_action || (!tracksTurnEconomy(dnd) && !dnd.economy.action)) &&
      (dnd.favored_enemy_uses?.current ?? 0) > 0 &&
      dnd.actor.prepared?.some((s) => s.includes('猎人印记')) &&
      !dnd.concentration,
  );
}

export function canOfferHuntersMarkPaid(dnd: Dnd5eView | undefined, slot: number | null): boolean {
  return Boolean(
    dnd &&
      !dnd.silenced &&
      (dnd.economy.bonus_action || (!tracksTurnEconomy(dnd) && !dnd.economy.action)) &&
      (dnd.favored_enemy_uses?.current ?? 0) === 0 &&
      dnd.actor.prepared?.some((s) => s.includes('猎人印记')) &&
      slot !== null &&
      !dnd.concentration,
  );
}

export function canOfferLongstrider(dnd: Dnd5eView | undefined, slot: number | null): boolean {
  return Boolean(
    dnd &&
      !dnd.silenced &&
      (!tracksTurnEconomy(dnd) || dnd.economy.action) &&
      dnd.actor.prepared?.some((s) => s.includes('大步奔行')) &&
      slot !== null &&
      !dnd.longstrider,
  );
}

export function canOfferHex(dnd: Dnd5eView | undefined, slot: number | null): boolean {
  return Boolean(
    dnd &&
      !dnd.silenced &&
      dnd.economy.bonus_action &&
      !dnd.economy.leveled_slot_used_this_turn &&
      dnd.actor.prepared?.some((s) => s.includes('脆弱诅咒')) &&
      slot !== null &&
      !dnd.concentration,
  );
}

// Suppress automatic Moonbeam suggestions that would sweep the caster.
// Match center_path's cell crossings, including diagonal ties. Manual targeting remains available.
function safeMoonbeamPath([x, y]: [number, number], end: [number, number], start = end): boolean {
  const dx = end[0] - start[0];
  const dy = end[1] - start[1];
  const nx = Math.abs(dx);
  const ny = Math.abs(dy);
  let i = 0, j = 0;
  do {
    const next = (2 * i + 1) * ny - (2 * j + 1) * nx;
    if (next <= 0) i++;
    if (next >= 0) j++;
    const cx = start[0] + Math.sign(dx) * i;
    const cy = start[1] + Math.sign(dy) * j;
    if ((cx - x) ** 2 + (cy - y) ** 2 <= 1) return false;
  } while (i < nx || j < ny);
  return true;
}

// Grates occupy their projected cells. Their side controls the drawing, unlike wall edges.
export function isGrateCell(barriers: DndTacticalBarrier[], x: number, y: number): boolean {
  return barriers.some((b) => b.kind === 'grate' && b.pos[0] === x && b.pos[1] === y);
}

const ORTHO_SIDES: Record<string, [string, string]> = {
  '0,1': ['n', 's'],
  '0,-1': ['s', 'n'],
  '1,0': ['e', 'w'],
  '-1,0': ['w', 'e'],
};

export function hasLegalShovePushCell(
  map: DndTacticalMap | null | undefined,
  pcPos: [number, number],
  targetPos: [number, number],
  livingTokens: DndTacticalToken[],
): boolean {
  if (!map) return false;
  const vx = targetPos[0] - pcPos[0];
  const vy = targetPos[1] - pcPos[1];
  if (Math.max(Math.abs(vx), Math.abs(vy)) !== 1) return false;

  const visibleCells = new Set(
    map.cells.filter((c) => c.visibility !== 'seen').map((c) => `${c.pos[0]},${c.pos[1]}`),
  );
  const occupied = new Set(
    livingTokens
      .filter((t) => t.kind === 'pc' || t.kind === 'hostile' || t.kind === 'ally')
      .filter((t) => !(t.pos[0] === targetPos[0] && t.pos[1] === targetPos[1]))
      .map((t) => `${t.pos[0]},${t.pos[1]}`),
  );
  const blocks = (b: DndTacticalBarrier) =>
    b.kind === 'wall' || (b.kind === 'door' && b.state !== 'open');

  const orthoOpen = (a: [number, number], b: [number, number]): boolean => {
    const key = `${b[0] - a[0]},${b[1] - a[1]}`;
    const pair = ORTHO_SIDES[key];
    if (!pair) return false;
    const [outSide, inSide] = pair;
    if (!visibleCells.has(`${b[0]},${b[1]}`) || isGrateCell(map.barriers, b[0], b[1])) {
      return false;
    }
    return !map.barriers.some(
      (bar) =>
        blocks(bar) &&
        ((bar.pos[0] === a[0] && bar.pos[1] === a[1] && bar.side === outSide) ||
          (bar.pos[0] === b[0] && bar.pos[1] === b[1] && bar.side === inSide)),
    );
  };

  const stepClear = (a: [number, number], b: [number, number]): boolean => {
    const bKey = `${b[0]},${b[1]}`;
    if (!visibleCells.has(bKey) || occupied.has(bKey) || isGrateCell(map.barriers, b[0], b[1])) {
      return false;
    }
    if (a[0] === b[0] || a[1] === b[1]) {
      return orthoOpen(a, b);
    }
    const side1: [number, number] = [a[0], b[1]];
    const side2: [number, number] = [b[0], a[1]];
    return (
      (orthoOpen(a, side1) && orthoOpen(side1, b)) ||
      (orthoOpen(a, side2) && orthoOpen(side2, b))
    );
  };

  for (let dx = -1; dx <= 1; dx += 1) {
    for (let dy = -1; dy <= 1; dy += 1) {
      if (dx === 0 && dy === 0) continue;
      const nx = targetPos[0] + dx;
      const ny = targetPos[1] + dy;
      if (Math.max(Math.abs(nx - pcPos[0]), Math.abs(ny - pcPos[1])) <= 1) continue;
      if (dx * vx + dy * vy <= 0) continue;
      if (stepClear(targetPos, [nx, ny])) return true;
    }
  }
  return false;
}

function barrierTargetCell(b: DndTacticalBarrier): [number, number] {
  const [bx, by] = b.pos;
  if (b.side === 'n') return [bx, by + 1];
  if (b.side === 's') return [bx, by - 1];
  if (b.side === 'e') return [bx + 1, by];
  return [bx - 1, by];
}

function pickSafeStepChip(
  map: DndTacticalMap | null | undefined,
  pcTok: DndTacticalToken | undefined,
  movementFt: number,
): SuggestedAction | null {
  if (movementFt < 5) return null;
  if (!map || !pcTok) {
    return { label: '向西移动 1 格', text: '向西移动1格', kind: 'move' };
  }
  const [px, py] = pcTok.pos;
  const cellMap = new Map(map.cells.map((c) => [`${c.pos[0]},${c.pos[1]}`, c]));
  const occupied = new Set(
    map.tokens
      .filter(
        (t) =>
          (t.kind === 'hostile' && (typeof t.hp !== 'number' || t.hp > 0)) ||
          (t.kind === 'ally' && !t.dead),
      )
      .map((t) => `${t.pos[0]},${t.pos[1]}`),
  );
  const blocks = (b: DndTacticalBarrier) =>
    b.kind === 'wall' || (b.kind === 'door' && b.state !== 'open');
  const dirs: readonly [number, number, string, string, string][] = [
    [-1, 0, '西', 'w', 'e'],
    [1, 0, '东', 'e', 'w'],
    [0, 1, '北', 'n', 's'],
    [0, -1, '南', 's', 'n'],
  ];
  for (const [dx, dy, dirZh, outSide, inSide] of dirs) {
    const nx = px + dx;
    const ny = py + dy;
    const targetCell = cellMap.get(`${nx},${ny}`);
    // Keep deliberate hazards selectable on the map, but do not
    // recommend them as a generic step. Use only visible markers.
    if (!targetCell || targetCell.hazard === 'ember') continue;
    if (map.tokens.some((t) => t.kind === 'trap' && t.armed && t.pos[0] === nx && t.pos[1] === ny)) continue;
    if (map.areas?.some((a) => (a.kind === 'burning_web' || a.kind === 'burning_oil') &&
      a.cells.some(([x, y]) => x === nx && y === ny))) continue;
    if (targetCell.reachable !== undefined) {
      if (targetCell.reachable) {
        return { label: `向${dirZh}移动 1 格`, text: `向${dirZh}移动1格`, kind: 'move' };
      }
      continue;
    }
    if (occupied.has(`${nx},${ny}`) || isGrateCell(map.barriers, nx, ny)) continue;
    const stepCost = targetCell.difficult ? 10 : 5;
    if (movementFt < stepCost) continue;
    const blocked = map.barriers.some(
      (b) =>
        blocks(b) &&
        ((b.pos[0] === px && b.pos[1] === py && b.side === outSide) ||
          (b.pos[0] === nx && b.pos[1] === ny && b.side === inSide)),
    );
    if (!blocked) {
      return { label: `向${dirZh}移动 1 格`, text: `向${dirZh}移动1格`, kind: 'move' };
    }
  }
  return null;
}

// In turn-based play the HUD already submits the dedicated End Turn action.
export function hasteRecoveryCommand(dnd: Dnd5eView): string | null {
  if (!dnd.haste_lethargy || dnd.actor.hp <= 0 || dnd.mode === 'turn_based') return null;
  return dnd.encounter_status === 'paused' ? '恢复回合制' : '等待6秒';
}

export function buildSuggestedActions(world: WorldView | null | undefined): SuggestedAction[] {
  if (!world || world.finished || world.probe || world.mode === 'open_trpg') return [];

  if (world.mode === 'dnd5e') {
    const dnd = world.dnd5e;
    if (!dnd || dnd.pending) return [];
    if (dnd.actor.hp <= 0) {
      if (dnd.can_recover_stable) {
        return [{ label: '等待苏醒（1d4 小时回 1 HP）', text: '等待苏醒', kind: 'item' }];
      }
      if (dnd.can_advance_rescue) {
        return [{ label: '推进救援', text: '推进救援', kind: 'item' }];
      }
      if (dnd.mode === 'turn_based') {
        return [{ label: '退出回合制', text: '退出回合制', kind: 'inspect' }];
      }
      // A paused encounter hides End Turn. Restore initiative to continue death saves.
      if (dnd.encounter_status === 'paused' && !dnd.stable) {
        return [{ label: '恢复回合制', text: '恢复回合制', kind: 'inspect' }];
      }
      return [];
    }
    if (dnd.haste_lethargy) {
      const text = hasteRecoveryCommand(dnd);
      return text ? [{ label: text, text, kind: 'inspect' }] : [];
    }
    const tracked = tracksTurnEconomy(dnd);
    const isSilenced = Boolean(dnd.silenced);
    const canAction = !tracked || dnd.economy.action;
    const canMagicAct = canAction && !isSilenced;
    const canMainAct = canAction || Boolean(dnd.economy.extra_action);
    const canWeaponAct = canMainAct || Boolean(dnd.economy.attack_action_remaining);
    const canBonusAct = !tracked || dnd.economy.bonus_action;
    const features = dnd.features ?? [];
    const hasSecondWind = features.some((f) => f.id === 'second_wind' && f.uses > 0);
    const hasActionSurge = features.some((f) => f.id === 'action_surge' && f.uses > 0);
    const hasChannelDivinity = features.some((f) => f.id === 'channel_divinity' && f.uses > 0);
    const weapons = dnd.actor.weapons ?? [];
    const cantrips = dnd.actor.cantrips ?? [];
    const prepared = dnd.actor.prepared ?? [];
    const slot1Level = lowestAvailableSlot(dnd, 1);
    const slot2Level = lowestAvailableSlot(dnd, 2);
    const hasSlot1 = slot1Level !== null;
    const hasSlot2 = slot2Level !== null;
    const p1 = slot1Level && slot1Level > 1 ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[slot1Level] ?? `${slot1Level}环`) : '';
    const p2 = slot2Level && slot2Level > 2 ? ({ 3: '三环', 4: '四环', 5: '五环' }[slot2Level] ?? `${slot2Level}环`) : '';
    const isPaladin = dnd.actor.class_name === '圣武士';
    const isRanger = dnd.actor.class_name === '游侠';
    const isWarlock = dnd.actor.class_name === '邪术师';
    const isMonk = dnd.actor.class_name === '武僧';
    const isSorcerer = dnd.actor.class_name === '术士';
    const isBard = dnd.actor.class_name === '吟游诗人';
    const isDruid = dnd.actor.class_name === '德鲁伊';
    const inWildShape = Boolean(dnd.wild_shape_form);
    const isWizard =
      !isWarlock && !isSorcerer && !isBard && !isDruid && cantrips.some((s) => s.includes('火焰箭') || s.includes('法师之手'));
    const isCleric =
      !isPaladin &&
      !isRanger &&
      !isWarlock &&
      !isMonk &&
      !isSorcerer &&
      !isBard &&
      !isDruid &&
      (cantrips.some((s) => s.includes('圣火')) ||
        prepared.some((s) => s.includes('曳光') || s.includes('祝福') || s.includes('治疗真言')));
    const isRogue = dnd.actor.class_name === '游荡者';
    const hasBurningHands = prepared.some((s) => s.includes('燃烧之手'));
    const bardHealingSlot = lowestAvailableSlotNoAutoWait(dnd, 1);
    const bardP1 =
      bardHealingSlot && bardHealingSlot > 1
        ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[bardHealingSlot] ?? `${bardHealingSlot}环`)
        : '';
    const hasBardHealingWord =
      !isSilenced &&
      Boolean(dnd.economy.bonus_action) &&
      prepared.some((s) => s.includes('治疗真言')) &&
      bardHealingSlot !== null;
    const druidSlot1 = lowestAvailableSlotNoAutoWait(dnd, 1);
    const druidSlot2 = lowestAvailableSlotNoAutoWait(dnd, 2);
    const dp1 =
      druidSlot1 && druidSlot1 > 1
        ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[druidSlot1] ?? `${druidSlot1}环`)
        : '';
    const dp2 =
      druidSlot2 && druidSlot2 > 2
        ? ({ 3: '三环', 4: '四环', 5: '五环' }[druidSlot2] ?? `${druidSlot2}环`)
        : '';
    const canDruidMagic = !inWildShape && !isSilenced && Boolean(dnd.economy.action);
    const hasDruidHealingWord =
      !inWildShape &&
      !isSilenced &&
      Boolean(dnd.economy.bonus_action) &&
      prepared.some((s) => s.includes('治疗真言')) &&
      druidSlot1 !== null;
    const hasThievesTools = world.inventory.some((item) => item.name.includes('盗贼工具'));
    const hasHealingPotion = world.inventory.some(
      (item) =>
        item.id === 'healing_potion' ||
        (item.name.includes('治疗药水') && !item.name.includes('强效')),
    );
    const hasGreaterHealingPotion = world.inventory.some(
      (item) => item.id === 'greater_healing_potion' || item.name.includes('强效治疗药水'),
    );
    const isAvailableWeapon = (w: { quantity?: number }) => w.quantity === undefined || w.quantity > 0;
    const magicLongsword = weapons.find((w) => w.instance_id === 'longsword_plus_1' && isAvailableWeapon(w));
    const magicLongbow = weapons.find((w) => w.instance_id === 'longbow_plus_1' && isAvailableWeapon(w));
    const glaiveWeapon = weapons.find((w) => w.id === 'glaive' && !w.magical && isAvailableWeapon(w));
    const primaryMelee =
      (isMonk
        ? weapons.find((w) => ['quarterstaff', 'shortsword'].includes(w.id) && isAvailableWeapon(w))
        : undefined) ??
      magicLongsword ??
      weapons.find(
        (w) =>
          ['greataxe', 'longsword', 'mace', 'shortsword', 'handaxe', 'javelin'].includes(w.id) &&
          isAvailableWeapon(w),
      ) ??
      weapons.find(isAvailableWeapon);
    const hasLongbow = weapons.some((w) => w.id === 'longbow');
    const hasShortbow = weapons.some((w) => w.id === 'shortbow');
    const thrownHandaxe = weapons.find(
      (w) => w.id === 'handaxe' && typeof w.thrown_range_ft === 'number' && isAvailableWeapon(w),
    );
    const thrownJavelin = weapons.find(
      (w) => w.id === 'javelin' && typeof w.thrown_range_ft === 'number' && isAvailableWeapon(w),
    );
    const hasShieldOfFaith = canOfferShieldOfFaith(dnd, slot1Level);
    const hasHuntersMarkFree = canOfferHuntersMarkFree(dnd);
    const hasHuntersMarkPaid = canOfferHuntersMarkPaid(dnd, slot1Level);
    const hasLongstrider = canOfferLongstrider(dnd, slot1Level);
    const hasHex = canOfferHex(dnd, slot1Level);
    const hasScorchingRay = prepared.some((s) => s.includes('灼热射线')) && hasSlot2;
    const hasSpiritualWeaponSpell = !isSilenced && canBonusAct && prepared.some((s) => s.includes('灵体武器')) && hasSlot2;
    const spiritualWeapon = dnd.summons.find(
      (s) => s.kind === 'spiritual_weapon' || s.name.includes('灵体武器'),
    );
    const isGrappled = dnd.conditions.some((c) => c.id === 'grappled');
    const grapplingTargetId = dnd.grappling_target_id ?? null;
    const hasGrease = prepared.some((s) => s.includes('油腻')) && hasSlot1;
    const hasGuidingBolt = prepared.some((s) => s.includes('曳光')) && hasSlot1;
    const hasBless = canMagicAct && prepared.some((s) => s.includes('祝福')) && hasSlot1 && !dnd.concentration;
    const hasHealingWord = !isSilenced && canBonusAct && prepared.some((s) => s.includes('治疗真言')) && hasSlot1;
    const hasCureWounds = canMagicAct && prepared.some((s) => s.includes('疗伤')) && hasSlot1;
    const mapTokens = dnd.tactical_map?.tokens ?? [];
    const mapCells = dnd.tactical_map?.cells ?? [];
    const mapBarriers = dnd.tactical_map?.barriers ?? [];
    const pcTok = mapTokens.find((t) => t.kind === 'pc');
    const allyTok = mapTokens.find((t) => t.kind === 'ally' && !t.dead);
    const cellFt = dnd.tactical_map?.cell_ft || 5;
    const cellAt = (pos: [number, number]) =>
      mapCells.find((c) => c.pos[0] === pos[0] && c.pos[1] === pos[1]);
    // These square effects extend north and east from their southwest anchor.
    // Keep manual targeting available. Only visible tokens affect suggestions.
    const allyInSquare = ([x, y]: [number, number], width: number) =>
      allyTok && allyTok.pos[0] >= x && allyTok.pos[0] < x + width &&
      allyTok.pos[1] >= y && allyTok.pos[1] < y + width;
    const allyInFog = ([x, y]: [number, number]) =>
      allyTok && (allyTok.pos[0] - x) ** 2 + (allyTok.pos[1] - y) ** 2 <= (4 * (slot1Level ?? 1)) ** 2;
    const allyInForwardCube = (origin: [number, number], dirZh: string): boolean => {
      if (!allyTok) return false;
      const adx = allyTok.pos[0] - origin[0];
      const ady = allyTok.pos[1] - origin[1];
      if (dirZh === '北') return ady > 0 && ady <= 3 && Math.abs(adx) <= 1;
      if (dirZh === '南') return ady < 0 && ady >= -3 && Math.abs(adx) <= 1;
      if (dirZh === '东') return adx > 0 && adx <= 3 && Math.abs(ady) <= 1;
      if (dirZh === '西') return adx < 0 && adx >= -3 && Math.abs(ady) <= 1;
      return false;
    };
    const allyInBurningCone = (origin: [number, number], target: [number, number]): boolean => {
      if (!allyTok) return false;
      const ax = allyTok.pos[0] - origin[0];
      const ay = allyTok.pos[1] - origin[1];
      const adist = Math.max(Math.abs(ax), Math.abs(ay));
      if (adist === 0 || adist > 3) return false;
      const x = target[0] - origin[0];
      const y = target[1] - origin[1];
      // Preserve combat's conservative forward exclusion. In exploration,
      // suppress only the 15ft cone in the selected compass direction.
      if (dnd.mode === 'turn_based') return ax * x + ay * y > 0;
      const cross = 2 * Math.abs(x * y);
      const vx = x * x + cross < y * y ? 0 : Math.sign(x);
      const vy = y * y + cross < x * x ? 0 : Math.sign(y);
      const depth = ax * vx + ay * vy;
      return depth > 0 && depth ** 2 <= 9 * (vx ** 2 + vy ** 2) &&
        2 * Math.abs(ax * vy - ay * vx) <= depth;
    };
    const prependAllyRescueChips = (list: SuggestedAction[]) => {
      if (!allyTok) return;
      const allyDown = typeof allyTok.hp === 'number' && allyTok.hp <= 0;
      const up = (slot: number, base = 1) =>
        slot > base ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[slot] ?? `${slot}环`) : '';
      if (allyDown) {
        if (allyTok.healing_word_slots && allyTok.healing_word_slots.length > 0) {
          const pref = up(Math.min(...allyTok.healing_word_slots), 1);
          list.unshift({
            label: `${pref}治疗真言救${allyTok.label}`,
            text: `对${allyTok.label}施放${pref}治疗真言`,
            kind: 'item',
          });
        } else if (allyTok.cure_wounds_slots && allyTok.cure_wounds_slots.length > 0) {
          const pref = up(Math.min(...allyTok.cure_wounds_slots), 1);
          list.unshift({
            label: `${pref}疗伤术救${allyTok.label}`,
            text: `对${allyTok.label}施放${pref}疗伤术`,
            kind: 'item',
          });
        } else if (typeof allyTok.lay_on_hands_max === 'number' && allyTok.lay_on_hands_max > 0) {
          list.unshift({
            label: `圣手治疗救${allyTok.label}`,
            text: `用圣手治疗为${allyTok.label}恢复${allyTok.lay_on_hands_max}点生命`,
            kind: 'item',
          });
        } else if (allyTok.can_stabilize) {
          list.unshift({
            label: `稳定战友 · ${allyTok.label}`,
            text: '稳定战友',
            kind: 'item',
          });
        }
      }
    };
    const greaseAllowedAt = (pos: [number, number] | undefined) => {
      if (!hasGrease) return false;
      if (!pos) return true;
      if (allyInSquare(pos, 2)) return false;
      const cell = cellAt(pos);
      return cell?.grease_ok !== undefined ? cell.grease_ok : true;
    };
    const visibleHostiles = mapTokens.filter(
      (t) => t.kind === 'hostile' && (typeof t.hp !== 'number' || t.hp > 0),
    );
    const isHidden = dnd.conditions.some((c) => c.id === 'hidden');
    const canHideNow =
      dnd.can_hide !== undefined
        ? dnd.can_hide
        : !isHidden && visibleHostiles.length === 0 && dnd.encounter_status !== 'ended';
    const distFtTo = (pos: [number, number]) =>
      pcTok ? Math.max(Math.abs(pcTok.pos[0] - pos[0]), Math.abs(pcTok.pos[1] - pos[1])) * cellFt : Infinity;

    if (dnd.mode === 'turn_based') {
      const hostile = dnd.initiative_order.find(
        (e) =>
          e.faction === 'hostile' &&
          (e.hp ?? 1) > 0 &&
          (!dnd.tactical_map || visibleHostiles.some((t) => t.id === e.id)),
      );
      const chips: SuggestedAction[] = [];
      if (dnd.can_rage) {
        chips.push({ label: '开启狂暴', text: '开启狂暴', kind: 'upgrade' });
      } else if (dnd.can_extend_rage && dnd.rage_maintained === false) {
        chips.push({ label: '维持狂暴', text: '维持狂暴', kind: 'upgrade' });
      }
      if (isSorcerer && dnd.can_innate_sorcery && !dnd.innate_sorcery?.active) {
        chips.push({ label: '开启天生魔力', text: '开启天生魔力', kind: 'upgrade' });
      }
      if (dnd.can_lay_on_hands_cure) {
        chips.push({ label: '圣手解毒', text: '用圣手治疗解毒', kind: 'item' });
      }
      if (dnd.can_lesser_restoration && hasSlot2) {
        chips.push({ label: `${p2}次级复原术`, text: `对自己施放${p2}次级复原术`, kind: 'item' });
      }
      if (dnd.can_escape_web) {
        chips.push({ label: '挣脱蛛网', text: '挣脱蛛网', kind: 'upgrade' });
      }
      if (dnd.can_escape_entangle) {
        chips.push({ label: '挣脱纠缠', text: '挣脱纠缠藤蔓', kind: 'upgrade' });
      }
      if (isGrappled && canMainAct) {
        chips.push({ label: '挣脱擒抱', text: '挣脱擒抱', kind: 'upgrade' });
      }
      const disarmableTrapCombat = mapTokens.find((t) => t.kind === 'trap' && t.trap_disarm_ok);
      if (disarmableTrapCombat) {
        chips.push({
          label: `解除${disarmableTrapCombat.label}`,
          text: `用盗贼工具解除${disarmableTrapCombat.label}`,
          kind: 'item',
        });
      }
      if (hostile) {
        const hostileTok = visibleHostiles.find((t) => t.id === hostile.id);
        const hostileRangeFt =
          typeof hostile.distance_ft === 'number'
            ? hostile.distance_ft
            : hostileTok
              ? distFtTo(hostileTok.pos)
              : Infinity;
        if (isRanger && hostileRangeFt <= 90) {
          if (dnd.can_move_hunters_mark) {
            chips.push({
              label: `转移猎人印记 → ${hostile.name}`,
              text: `转移猎人印记至${hostile.name}`,
              kind: 'upgrade',
            });
          } else if (hasHuntersMarkFree) {
            chips.push({
              label: `猎人印记 → ${hostile.name}`,
              text: `对${hostile.name}施放猎人印记`,
              kind: 'upgrade',
            });
          } else if (hasHuntersMarkPaid && slot1Level !== null) {
            const hmSlot = explicitSlotZh(slot1Level);
            chips.push({
              label: `${hmSlot}猎人印记 → ${hostile.name}`,
              text: `消耗${hmSlot}对${hostile.name}施放猎人印记`,
              kind: 'upgrade',
            });
          }
        }
        if (isWarlock && hostileRangeFt <= 90) {
          if (dnd.can_move_hex) {
            chips.push({
              label: `转移脆弱诅咒 → ${hostile.name}`,
              text: `转移脆弱诅咒至${hostile.name}`,
              kind: 'upgrade',
            });
          } else if (hasHex) {
            chips.push({
              label: `脆弱诅咒 → ${hostile.name}`,
              text: `对${hostile.name}施放脆弱诅咒`,
              kind: 'upgrade',
            });
          }
        }
        if (isCleric) {
          if (canMagicAct) {
            if (hasGuidingBolt) {
              chips.push({ label: `${p1}曳光弹 → ${hostile.name}`, text: `用${p1}曳光弹攻击${hostile.name}`, kind: 'item' });
            }
            chips.push({ label: `圣火术 → ${hostile.name}`, text: `用圣火术攻击${hostile.name}`, kind: 'item' });
            if (hasChannelDivinity && /骸骨|骷髅|僵尸|敲钟|不死/.test(hostile.name)) {
              chips.push({ label: '驱散不死生物', text: `对${hostile.name}使用驱散不死生物`, kind: 'upgrade' });
            }
          }
          if (canBonusAct) {
            if (spiritualWeapon) {
              const swDist =
                spiritualWeapon.pos && hostileTok
                  ? Math.max(
                      Math.abs(spiritualWeapon.pos[0] - hostileTok.pos[0]),
                      Math.abs(spiritualWeapon.pos[1] - hostileTok.pos[1]),
                    ) * cellFt
                  : 0;
              if (hostileTok?.spirit_attack_ok ?? (swDist <= 25)) {
                chips.push({ label: `灵体武器 → ${hostile.name}`, text: `让灵体武器攻击${hostile.name}`, kind: 'item' });
              }
            } else if (hasSpiritualWeaponSpell && (typeof hostile.distance_ft !== 'number' || hostile.distance_ft <= 60)) {
              chips.push({ label: `${p2}灵体武器 → ${hostile.name}`, text: `对${hostile.name}施放${p2}灵体武器`, kind: 'item' });
            }
          }
          if (canWeaponAct && primaryMelee && (typeof hostile.distance_ft !== 'number' || hostile.distance_ft <= 5)) {
            chips.push({
              label: `${primaryMelee.name} → ${hostile.name}`,
              text: `用${primaryMelee.name}攻击${hostile.name}`,
              kind: 'combat_attack',
            });
          }
        } else if (isWizard) {
          if (canMagicAct) {
            if (hasScorchingRay) {
              chips.push({ label: `${p2}灼热射线 → ${hostile.name}`, text: `用${p2}灼热射线攻击${hostile.name}`, kind: 'item' });
            }
            if (hasSlot1) {
              chips.push({ label: `${p1}魔法飞弹 → ${hostile.name}`, text: `用${p1}魔法飞弹攻击${hostile.name}`, kind: 'item' });
            }
            chips.push({ label: `火焰箭 → ${hostile.name}`, text: `用火焰箭攻击${hostile.name}`, kind: 'item' });
            if (greaseAllowedAt(hostileTok?.pos) && chips.length < 3) {
              chips.push({ label: `${p1}油腻术 → ${hostile.name}脚下`, text: `在${hostile.name}脚下施放${p1}油腻术`, kind: 'item' });
            } else if (
              hasSlot1 && hostileTok && cellAt(hostileTok.pos)?.fog_cloud_ok &&
              !allyInFog(hostileTok.pos) && chips.length < 3
            ) {
              const [fx, fy] = hostileTok.pos;
              chips.push({ label: `${p1}云雾术 → (${fx},${fy})`, text: `在(${fx},${fy})施放${p1}云雾术`, kind: 'item' });
            }
          }
        } else if (isSorcerer) {
          if (canMagicAct) {
            if (
              hasBurningHands &&
              hasSlot1 &&
              hostileTok?.burning_hands_ok &&
              !(pcTok && allyInBurningCone(pcTok.pos, hostileTok.pos))
            ) {
              chips.push({
                label: `${p1}燃烧之手 → ${hostile.name}`,
                text: `朝${hostile.name}施放${p1}燃烧之手`,
                kind: 'item',
              });
            }
            if (hasScorchingRay && hostileRangeFt <= 120) {
              chips.push({
                label: `${p2}灼热射线 → ${hostile.name}`,
                text: `用${p2}灼热射线攻击${hostile.name}`,
                kind: 'item',
              });
            }
            if (hasSlot1 && prepared.some((s) => s.includes('魔法飞弹')) && hostileRangeFt <= 120) {
              chips.push({
                label: `${p1}魔法飞弹 → ${hostile.name}`,
                text: `用${p1}魔法飞弹攻击${hostile.name}`,
                kind: 'item',
              });
            }
            if (cantrips.some((s) => s.includes('火焰箭')) && hostileRangeFt <= 120) {
              chips.push({
                label: `火焰箭 → ${hostile.name}`,
                text: `用火焰箭攻击${hostile.name}`,
                kind: 'item',
              });
            }
          }
          if (
            !isSilenced &&
            dnd.can_quicken_spell &&
            !dnd.economy.leveled_slot_used_this_turn &&
            !dnd.economy.quickened_used_this_turn &&
            cantrips.some((s) => s.includes('火焰箭')) &&
            hostileRangeFt <= 120 &&
            chips.length < 4
          ) {
            chips.push({
              label: `瞬发火焰箭 → ${hostile.name}`,
              text: `瞬发火焰箭攻击${hostile.name}`,
              kind: 'item',
            });
          }
        } else if (isWarlock) {
          if (canMagicAct) {
            if (hostileRangeFt <= 120 && cantrips.some((s) => s.includes('魔能爆'))) {
              chips.push({
                label: `魔能爆 → ${hostile.name}`,
                text: `对${hostile.name}施放魔能爆`,
                kind: 'item',
              });
              chips.push({
                label: `斥力魔能爆 → ${hostile.name}`,
                text: `用斥力魔能爆击退${hostile.name}`,
                kind: 'item',
              });
            }
            if (hasScorchingRay && hostileRangeFt <= 120 && chips.length < 3) {
              chips.push({
                label: `${p2}灼热射线 → ${hostile.name}`,
                text: `用${p2}灼热射线攻击${hostile.name}`,
                kind: 'item',
              });
            }
          }
        } else if (isBard) {
          if (canMagicAct) {
            if (prepared.some((s) => s.includes('粉碎音波')) && hasSlot2 && hostileTok && pcTok) {
              // The 10ft radius spans at most two orthogonal edges, or either
              // side of a diagonal. Check public walls as well as caster range.
              const openEdge = (a: [number, number], b: [number, number]) => {
                const sides = ORTHO_SIDES[`${b[0] - a[0]},${b[1] - a[1]}`];
                return sides && !mapBarriers.some((bar) =>
                  bar.kind === 'wall' &&
                  ((bar.pos[0] === a[0] && bar.pos[1] === a[1] && bar.side === sides[0]) ||
                    (bar.pos[0] === b[0] && bar.pos[1] === b[1] && bar.side === sides[1])),
                );
              };
              const safeShatterCell = mapCells.find((c) => {
                if (!c.shatter_ok) return false;
                const dEnemy = (c.pos[0] - hostileTok.pos[0]) ** 2 + (c.pos[1] - hostileTok.pos[1]) ** 2;
                const dPc = (c.pos[0] - pcTok.pos[0]) ** 2 + (c.pos[1] - pcTok.pos[1]) ** 2;
                if (dEnemy > 4 || dPc <= 4) return false;
                if (allyTok && (c.pos[0] - allyTok.pos[0]) ** 2 + (c.pos[1] - allyTok.pos[1]) ** 2 <= 4) {
                  return false;
                }
                if (dEnemy <= 1) return dEnemy === 0 || openEdge(c.pos, hostileTok.pos);
                // A foe halfway down the already-validated cast ray is reachable even in a doorway.
                if (hostileTok.pos.every((n, i) => 2 * n === pcTok.pos[i] + c.pos[i])) return true;
                return mapCells.some((mid) =>
                  mid.shatter_ok && !mid.obscured && openEdge(c.pos, mid.pos) && openEdge(mid.pos, hostileTok.pos),
                );
              });
              if (safeShatterCell) {
                const [sx, sy] = safeShatterCell.pos;
                chips.push({
                  label: `${p2}粉碎音波 → (${sx},${sy})`,
                  text: `在(${sx},${sy})施放${p2}粉碎音波`,
                  kind: 'item',
                });
              }
            }
            if (
              prepared.some((s) => s.includes('妖火')) &&
              hasSlot1 &&
              !dnd.concentration &&
              hostileTok &&
              !hostileTok.faerie_fire &&
              cellAt(hostileTok.pos)?.faerie_fire_ok &&
              !allyInSquare(hostileTok.pos, 4)
            ) {
              const [fx, fy] = hostileTok.pos;
              chips.push({
                label: `${p1}妖火 → (${fx},${fy})`,
                text: `在(${fx},${fy})施放${p1}妖火`,
                kind: 'upgrade',
              });
            }
            if (
              cantrips.some((s) => s.includes('恶言相加')) &&
              hostileRangeFt <= 60 &&
              (hostileTok ? hostileTok.vicious_mockery_ok !== false : true)
            ) {
              chips.push({
                label: `恶言相加 → ${hostile.name}`,
                text: `对${hostile.name}施放恶言相加`,
                kind: 'item',
              });
            }
            if (hasShortbow && hostileRangeFt <= 80 && chips.length < 3) {
              chips.push({
                label: `短弓射击 → ${hostile.name}`,
                text: `用短弓射击${hostile.name}`,
                kind: 'combat_attack',
              });
            }
          }
        } else if (isDruid) {
          const safeBeam =
            pcTok &&
            hostileTok &&
            safeMoonbeamPath(pcTok.pos, hostileTok.pos, dnd.moonbeam?.pos) &&
            (!allyTok || safeMoonbeamPath(allyTok.pos, hostileTok.pos, dnd.moonbeam?.pos));
          if (inWildShape) {
            if (canWeaponAct && hostileRangeFt <= 5) {
              const fid = dnd.wild_shape_form?.form_id;
              if (fid === 'giant_wolf_spider') {
                chips.push({
                  label: `巨狼蛛噬咬 → ${hostile.name}`,
                  text: `用巨狼蛛噬咬攻击${hostile.name}`,
                  kind: 'combat_attack',
                });
              } else {
                chips.push({
                  label: `狼咬 → ${hostile.name}`,
                  text: `用狼咬攻击${hostile.name}`,
                  kind: 'combat_attack',
                });
              }
            }
            if (safeBeam && dnd.moonbeam?.can_move && cellAt(hostileTok.pos)?.moonbeam_move_ok && chips.length < 3) {
              const [mx, my] = hostileTok.pos;
              chips.push({
                label: `移动月华 → (${mx},${my})`,
                text: `将月华之光移动到(${mx},${my})`,
                kind: 'item',
              });
            }
            if (dnd.can_lands_aid && hostileTok && cellAt(hostileTok.pos)?.lands_aid_ok && chips.length < 3) {
              const [lx, ly] = hostileTok.pos;
              const pcInSphere = pcTok && (pcTok.pos[0] - lx) ** 2 + (pcTok.pos[1] - ly) ** 2 <= 4;
              const injured = dnd.actor.hp < dnd.actor.max_hp;
              chips.push({
                label: pcInSphere && injured ? `大地之助(伤+疗) → ${hostile.name}` : `大地之助 → ${hostile.name}`,
                text: pcInSphere && injured
                  ? `在(${lx},${ly})施展大地之助攻击${hostile.name}并治疗自己`
                  : `在(${lx},${ly})施展大地之助攻击${hostile.name}`,
                kind: 'item',
              });
            }
          } else {
            if (dnd.can_shillelagh && !dnd.shillelagh && hostileRangeFt <= 5) {
              chips.push({ label: '橡棍术', text: '对木棍施放橡棍术', kind: 'upgrade' });
            }
            if (safeBeam && dnd.moonbeam?.can_move && cellAt(hostileTok.pos)?.moonbeam_move_ok) {
              const [mx, my] = hostileTok.pos;
              chips.push({
                label: `移动月华 → (${mx},${my})`,
                text: `将月华之光移动到(${mx},${my})`,
                kind: 'item',
              });
            } else if (
              canDruidMagic &&
              druidSlot2 !== null &&
              !dnd.concentration &&
              prepared.some((s) => s.includes('月华之光')) &&
              safeBeam &&
              cellAt(hostileTok.pos)?.moonbeam_ok
            ) {
              const [mx, my] = hostileTok.pos;
              chips.push({
                label: `${dp2}月华之光 → (${mx},${my})`,
                text: `在(${mx},${my})施放${dp2}月华之光`,
                kind: 'item',
              });
            }
            if (
              canDruidMagic &&
              druidSlot1 !== null &&
              prepared.some((s) => s.includes('雷鸣波')) &&
              hostileTok?.thunderwave_ok &&
              pcTok
            ) {
              const dx = hostileTok.pos[0] - pcTok.pos[0];
              const dy = hostileTok.pos[1] - pcTok.pos[1];
              let dirZh: string | null = null;
              if (dy > 0 && dy <= 3 && Math.abs(dx) <= 1) dirZh = '北';
              else if (dy < 0 && dy >= -3 && Math.abs(dx) <= 1) dirZh = '南';
              else if (dx > 0 && dx <= 3 && Math.abs(dy) <= 1) dirZh = '东';
              else if (dx < 0 && dx >= -3 && Math.abs(dy) <= 1) dirZh = '西';
              if (dirZh && !allyInForwardCube(pcTok.pos, dirZh)) {
                chips.push({
                  label: `${dp1}雷鸣波（朝${dirZh}）`,
                  text: `朝${dirZh}施放${dp1}雷鸣波`,
                  kind: 'item',
                });
              }
            }
            if (canDruidMagic && dnd.shillelagh && hostileRangeFt <= 5) {
              chips.push({
                label: `橡棍术(力场) → ${hostile.name}`,
                text: `用橡棍术力场攻击${hostile.name}`,
                kind: 'combat_attack',
              });
            } else if (canDruidMagic && cantrips.some((s) => s.includes('星辰微光') || s.includes('星光微曳')) && hostileRangeFt <= 60) {
              chips.push({
                label: `星辰微光 → ${hostile.name}`,
                text: `对${hostile.name}施放星辰微光`,
                kind: 'item',
              });
            }
            if (canDruidMagic && cantrips.some((s) => s.includes('冷冻射线')) && hostileRangeFt <= 60 && chips.length < 3) {
              chips.push({
                label: `冷冻射线 → ${hostile.name}`,
                text: `对${hostile.name}施放冷冻射线`,
                kind: 'item',
              });
            }
          }
        } else if (canWeaponAct) {
          const inMelee =
            typeof hostile.distance_ft === 'number'
              ? hostile.distance_ft <= 5
              : Boolean(hostileTok && distFtTo(hostileTok.pos) <= 5);
          const hostileDist =
            typeof hostile.distance_ft === 'number'
              ? hostile.distance_ft
              : hostileTok
                ? distFtTo(hostileTok.pos)
                : Infinity;
          const isTargetProne = Boolean(hostileTok?.prone || hostile.conditions?.includes('prone'));
          if (primaryMelee && inMelee) {
            if (dnd.can_sacred_weapon && ['longsword', 'javelin', 'mace'].includes(primaryMelee.id)) {
              chips.push({
                label: `圣化${primaryMelee.name} → ${hostile.name}`,
                text: `圣化${primaryMelee.name}攻击${hostile.name}`,
                kind: 'combat_attack',
              });
            }
            if (dnd.can_reckless && (primaryMelee.id === 'greataxe' || primaryMelee.id === 'handaxe')) {
              chips.push({
                label: `鲁莽${primaryMelee.name} → ${hostile.name}`,
                text:
                  primaryMelee.id === 'greataxe'
                    ? `鲁莽巨斧挥砍${hostile.name}`
                    : `鲁莽${primaryMelee.name}攻击${hostile.name}`,
                kind: 'combat_attack',
              });
            }
            chips.push({
              label: `${primaryMelee.name} → ${hostile.name}`,
              text: `用${primaryMelee.name}攻击${hostile.name}`,
              kind: 'combat_attack',
            });
            if (!isTargetProne) {
              chips.push({
                label: `推倒 → ${hostile.name}`,
                text: `推倒${hostile.name}`,
                kind: 'combat_attack',
              });
            }
          }
          if (!inMelee && glaiveWeapon && hostileDist <= (glaiveWeapon.reach_ft ?? 10)) {
            chips.push({
              label: `${glaiveWeapon.name}(${glaiveWeapon.reach_ft ?? 10}ft) → ${hostile.name}`,
              text: `用${glaiveWeapon.name}攻击${hostile.name}`,
              kind: 'combat_attack',
            });
          }
          if (magicLongbow && (!inMelee || chips.length < 2)) {
            chips.push({
              label: `${magicLongbow.name}射击 → ${hostile.name}`,
              text: `用${magicLongbow.name}射击${hostile.name}`,
              kind: 'combat_attack',
            });
          } else if (hasLongbow && (!inMelee || chips.length < 2)) {
            chips.push({
              label: `长弓射击 → ${hostile.name}`,
              text: `用长弓射击${hostile.name}`,
              kind: 'combat_attack',
            });
          } else if (hasShortbow && (!inMelee || chips.length < 2)) {
            chips.push({
              label: `短弓射击 → ${hostile.name}`,
              text: `用短弓射击${hostile.name}`,
              kind: 'combat_attack',
            });
          } else if (
            thrownHandaxe &&
            hostileDist <= (thrownHandaxe.thrown_long_range_ft ?? 60) &&
            (!inMelee || chips.length < 2)
          ) {
            if (dnd.can_reckless) {
              chips.push({
                label: `鲁莽投掷手斧 → ${hostile.name}`,
                text: `鲁莽投掷手斧攻击${hostile.name}`,
                kind: 'combat_attack',
              });
            }
            chips.push({
              label: `投掷手斧 → ${hostile.name}`,
              text: `投掷手斧攻击${hostile.name}`,
              kind: 'combat_attack',
            });
          } else if (
            thrownJavelin &&
            hostileDist <= (thrownJavelin.thrown_long_range_ft ?? 120) &&
            (!inMelee || chips.length < 2)
          ) {
            chips.push({
              label: `投掷标枪 → ${hostile.name}`,
              text: `投掷标枪攻击${hostile.name}`,
              kind: 'combat_attack',
            });
          }
        }
        if (isMonk && hostileRangeFt <= 5) {
          if (dnd.can_flurry_of_blows) {
            chips.push({
              label: `疾风连击 → ${hostile.name}`,
              text: `对${hostile.name}发动疾风连击`,
              kind: 'combat_attack',
            });
          }
          if (dnd.can_martial_arts_bonus) {
            chips.push({
              label: `附赠徒手 → ${hostile.name}`,
              text: `附赠徒手打击${hostile.name}`,
              kind: 'combat_attack',
            });
          }
        }
        if (
          isRanger && canMagicAct && hasSlot1 && hostileTok && cellAt(hostileTok.pos)?.entangle_ok &&
          !allyInSquare(hostileTok.pos, 4) && chips.length < 3
        ) {
          const [ex, ey] = hostileTok.pos;
          chips.push({
            label: `${p1}纠缠术 → (${ex},${ey})`,
            text: `在(${ex},${ey})施放${p1}纠缠术`,
            kind: 'item',
          });
        }
      }
      if (dnd.can_ready && !hostile) {
        if (!isSilenced && isWizard) {
          chips.push({ label: '预备火焰箭', text: '预备火焰箭，有敌人现身就射击', kind: 'item' });
        } else if (!isSilenced && isSorcerer && cantrips.some((s) => s.includes('火焰箭'))) {
          chips.push({ label: '预备火焰箭', text: '预备火焰箭，有敌人现身就射击', kind: 'item' });
        } else if (!isSilenced && isWarlock && cantrips.some((s) => s.includes('魔能爆'))) {
          chips.push({ label: '预备魔能爆', text: '预备魔能爆，有敌人现身就施放', kind: 'item' });
        } else if (!isSilenced && isCleric) {
          chips.push({ label: '预备圣火术', text: '预备圣火术，有敌人现身就施放', kind: 'item' });
        } else if (isRanger && hasLongbow) {
          chips.push({ label: '预备长弓', text: '预备长弓，有敌人现身就射击', kind: 'combat_attack' });
        } else if (isBard && hasShortbow) {
          chips.push({ label: '预备短弓', text: '预备短弓，有敌人现身就射击', kind: 'combat_attack' });
        } else if (!isSilenced && isDruid && !inWildShape && cantrips.some((s) => s.includes('星辰微光') || s.includes('星光微曳'))) {
          chips.push({ label: '预备星辰微光', text: '预备星辰微光，有敌人现身就施放', kind: 'item' });
        } else if (!inWildShape && primaryMelee) {
          chips.push({
            label: `预备${primaryMelee.name}`,
            text: `预备${primaryMelee.name}攻击，有敌人靠近就挥砍`,
            kind: 'combat_attack',
          });
        }
      }
      if (isSorcerer) {
        if (dnd.can_create_spell_slot_levels?.includes(1) && !hasSlot1 && chips.length < 4) {
          chips.push({
            label: '术法点造1环位',
            text: '消耗2点术法点创造1环法术位',
            kind: 'upgrade',
          });
        } else if (
          dnd.can_convert_spell_slot_levels?.includes(1) &&
          (dnd.sorcery_points?.current ?? 0) < 2 &&
          chips.length < 4
        ) {
          chips.push({
            label: '1环位转术法点',
            text: '将1环法术位转为术法点',
            kind: 'upgrade',
          });
        }
      }
      if (isMonk) {
        if (dnd.can_patient_defense_focus && chips.length < 4) {
          chips.push({
            label: '坚毅防御（撤离+闪避）',
            text: '坚毅防御，消耗1点专注撤离并闪避',
            kind: 'upgrade',
          });
        } else if (dnd.can_patient_defense && chips.length < 4) {
          chips.push({ label: '坚毅防御（撤离）', text: '坚毅防御撤离', kind: 'upgrade' });
        }
        if (dnd.can_step_of_the_wind_focus && chips.length < 4) {
          chips.push({
            label: '疾步如风（疾走+撤离）',
            text: '疾步如风，消耗1点专注疾走并撤离',
            kind: 'move',
          });
        } else if (dnd.can_step_of_the_wind && chips.length < 4) {
          chips.push({ label: '疾步如风（疾走）', text: '疾步如风疾走', kind: 'move' });
        }
      }
      if (isRogue && canBonusAct) {
        if (dnd.can_steady_aim) {
          chips.push({ label: '稳瞄（优势）', text: '使用稳瞄', kind: 'upgrade' });
        } else if (canHideNow) {
          chips.push({ label: '附赠隐匿', text: '用附赠动作隐匿', kind: 'upgrade' });
        } else {
          chips.push({ label: '附赠撤离', text: '用附赠动作撤离', kind: 'upgrade' });
        }
      }
      if (grapplingTargetId && chips.length < 4) {
        chips.push({ label: '松开擒抱', text: '松开擒抱', kind: 'inspect' });
      }
      if (dnd.can_lay_on_hands_heal) {
        chips.push({ label: '圣手治疗', text: '圣手治疗', kind: 'item' });
      }
      if (isDruid) {
        if (inWildShape && dnd.can_end_wild_shape && chips.length < 4) {
          chips.push({ label: '解除荒野形态', text: '解除荒野形态', kind: 'upgrade' });
        } else if (!inWildShape && dnd.can_wild_shape && chips.length < 4) {
          chips.push({ label: '荒野形态·狼', text: '使用荒野形态化身为狼', kind: 'upgrade' });
        }
      }
      if (hasShieldOfFaith && chips.length < 4) {
        chips.push({ label: `${p1}虔诚护盾`, text: `对自己施放${p1}虔诚护盾`, kind: 'upgrade' });
      }
      if (!inWildShape && (isDruid ? canDruidMagic && druidSlot1 !== null && !dnd.longstrider && prepared.some((s) => s.includes('大步奔行')) : hasLongstrider) && chips.length < 4) {
        const lsp = isDruid ? dp1 : p1;
        chips.push({ label: `${lsp}大步奔行`, text: `对自己施放${lsp}大步奔行`, kind: 'upgrade' });
      }
      if (!inWildShape && canBonusAct && hasGreaterHealingPotion && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: '喝强效药水', text: '喝下强效治疗药水', kind: 'item' });
      }
      if (!inWildShape && canBonusAct && hasHealingPotion && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: '喝治疗药水', text: '喝下治疗药水', kind: 'item' });
      }
      if (isCleric && canBonusAct && hasHealingWord && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: `${p1}治疗真言自疗`, text: `对自己施放${p1}治疗真言`, kind: 'item' });
      } else if (isBard && hasBardHealingWord && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: `${bardP1}治疗真言自疗`, text: `对自己施放${bardP1}治疗真言`, kind: 'item' });
      } else if (isDruid && hasDruidHealingWord && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: `${dp1}治疗真言自疗`, text: `对自己施放${dp1}治疗真言`, kind: 'item' });
      } else if (isCleric && canMagicAct && hasBless && chips.length < 4) {
        chips.push({ label: `${p1}祝福自身`, text: `对自己施放${p1}祝福术`, kind: 'upgrade' });
      }
      if (canBonusAct && hasSecondWind && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: '回气自疗', text: '使用回气恢复生命值', kind: 'item' });
      }
      if (hasActionSurge && !dnd.economy.extra_action) {
        chips.push({ label: '动作如潮', text: '使用动作如潮', kind: 'upgrade' });
      }
      const stepChip = pickSafeStepChip(dnd.tactical_map, pcTok, dnd.economy.movement_remaining_ft);
      if (stepChip) {
        chips.push(stepChip);
      }
      const helpableHostile = visibleHostiles.find((t) => t.can_help);
      if (allyTok && helpableHostile && chips.length < 4) {
        chips.push({
          label: `协助干扰 → ${helpableHostile.label}`,
          text: `协助战友干扰${helpableHostile.label}`,
          kind: 'upgrade',
        });
      }
      if (allyTok?.can_grant_bardic_inspiration && chips.length < 4) {
        chips.push({
          label: `赋予${allyTok.label}诗人激励`,
          text: `给${allyTok.label}诗人激励`,
          kind: 'upgrade',
        });
      }
      if (dnd.can_spirit_guardians && !dnd.spirit_guardians && chips.length < 4) {
        chips.push({
          label: '施放灵体守卫',
          text: '施放灵体守卫',
          kind: 'upgrade',
        });
      }
      if (dnd.can_haste && !dnd.hasted && !dnd.concentration && chips.length < 4) {
        chips.push({
          label: '给自己施放加速术',
          text: '给自己施放加速术',
          kind: 'upgrade',
        });
      }
      const hasteTarget = visibleHostiles[0];
      if (dnd.economy.haste_action && hasteTarget && distFtTo(hasteTarget.pos) <= 5 && chips.length < 4) {
        chips.push({
          label: `加速动作攻击 → ${hasteTarget.label}`,
          text: `用加速动作攻击${hasteTarget.label}`,
          kind: 'combat_attack',
        });
      }
      if (dnd.can_nick && hasteTarget) {
        const nickDist = distFtTo(hasteTarget.pos);
        if (nickDist <= 5) {
          chips.unshift({
            label: `匕首迅击 → ${hasteTarget.label}`,
            text: `用匕首迅击${hasteTarget.label}`,
            kind: 'combat_attack',
          });
        } else if (nickDist <= 60 && chips.length < 4) {
          chips.push({
            label: `投掷匕首迅击 → ${hasteTarget.label}`,
            text: `投掷匕首迅击${hasteTarget.label}`,
            kind: 'combat_attack',
          });
        }
      } else if (dnd.can_light_offhand && hasteTarget && distFtTo(hasteTarget.pos) <= 5 && chips.length < 4) {
        const offLight = weapons.find((w) => !w.instance_id && w.light && isAvailableWeapon(w));
        if (offLight) {
          chips.push({
            label: `${offLight.name}副手 → ${hasteTarget.label}`,
            text: `用${offLight.name}副手攻击${hasteTarget.label}`,
            kind: 'combat_attack',
          });
        }
      }
      const usableWandCombat = (dnd.magic_items ?? []).find(
        (it) => it.wand && it.can_use_wand && (it.charges ?? 0) >= 1,
      );
      if (usableWandCombat && hasteTarget && distFtTo(hasteTarget.pos) <= 120 && chips.length < 4) {
        chips.push({
          label: `魔杖飞弹(1充) → ${hasteTarget.label}`,
          text: `使用魔法飞弹魔杖消耗1充能攻击${hasteTarget.label}`,
          kind: 'combat_attack',
        });
      }
      if (dnd.can_aid && !dnd.aid && chips.length < 4) {
        chips.push({
          label: dnd.can_aid_ally ? '给全队施放援助术' : '给自己施放援助术',
          text: dnd.can_aid_ally ? '给全队施放援助术' : '给自己施放援助术',
          kind: 'upgrade',
        });
      }
      if (dnd.companion?.visible && dnd.companion.can_shake_awake && chips.length < 4) {
        chips.unshift({
          label: `摇醒${dnd.companion.name}`,
          text: `摇醒${dnd.companion.name}`,
          kind: 'upgrade',
        });
      }
      if (
        dnd.companion?.dead &&
        dnd.companion.visible &&
        (dnd.companion.can_revivify || dnd.can_revivify_ally)
      ) {
        chips.unshift({
          label: `回生术复活${dnd.companion.name}`,
          text: `对${dnd.companion.name}施放回生术`,
          kind: 'upgrade',
        });
      }
      const lightableBrazierCombat = mapTokens.find(
        (t) => t.kind === 'object' && (t.light_ok || (!isSilenced && t.fire_bolt_light_ok)),
      );
      if (lightableBrazierCombat && chips.length < 4) {
        chips.push({
          label: `点燃${lightableBrazierCombat.label}`,
          text: lightableBrazierCombat.light_ok
            ? `点燃${lightableBrazierCombat.label}`
            : `用火焰箭点燃${lightableBrazierCombat.label}`,
          kind: 'item',
        });
      }
      prependAllyRescueChips(chips);
      return [...chips.slice(0, 4), { label: '退出回合制', text: '退出回合制', kind: 'inspect' }];
    }

    const hand = dnd.summons.find((s) => s.name.includes('法师之手'));
    const oilName = heldOilName(world.inventory);
    const keyItem = world.inventory.find((item) => item.name.includes('钥匙'));
    const hasKey = Boolean(keyItem);
    const objId = dnd.objective?.id;
    const objKind =
      dnd.objective?.kind ??
      (objId === 'open_vault_door'
        ? 'open_door'
        : objId === 'claim_sealed_scroll'
          ? 'claim_relic'
          : objId === 'unlock_vault_door'
            ? 'unlock_door'
            : undefined);
    const sanctumZoneId = dnd.objective?.sanctum_zone ?? 'altar_vault';
    const sanctumDoorId = dnd.objective?.door_id ?? 'vault_door';
    const relicId = dnd.objective?.relic_id ?? 'sealed_scroll';

    const lockedDoor = mapBarriers.find((b) => b.kind === 'door' && b.state === 'locked');
    const closedUnlockedDoors = mapBarriers.filter((b) => b.kind === 'door' && b.state === 'closed');
    const mainClosedDoor =
      closedUnlockedDoors.find((b) => b.id === sanctumDoorId) ??
      (objKind === 'open_door' ? closedUnlockedDoors[0] : undefined);
    const sideClosedDoor = closedUnlockedDoors.find((b) => b.id !== sanctumDoorId);
    const sanctumConn = world.location.connections.find((c) => c.id === sanctumZoneId);
    const sideConn = world.location.connections.find(
      (c) =>
        c.id === 'guard_alcove' ||
        c.id === 'bell_vestry' ||
        c.id === 'west_apothecary' ||
        c.id === 'west_reliquary',
    );
    const mechanismTok = mapTokens.find(
      (t) =>
        t.kind === 'object' &&
        (t.id === 'portcullis_lever' || t.id === 'bell_rope' || /拉杆|钟绳|机关/.test(t.label)),
    );
    const visibleKeyTok = mapTokens.find((t) => t.kind === 'object' && t.label.includes('钥匙'));
    const relicTok = mapTokens.find(
      (t) =>
        t.kind === 'object' &&
        (t.id === relicId ||
          t.id === 'sealed_scroll' ||
          t.id === 'bronze_chime' ||
          t.id === 'ember_sigil' ||
          t.id === 'frost_relic' ||
          t.id === 'ashen_crown'),
    );
    const lockedDoorName =
      lockedDoor?.name ||
      (sanctumDoorId === 'sanctum_door'
        ? '钟室铁木门'
        : sanctumDoorId === 'forge_vault_door'
          ? '炉心重铁门'
          : sanctumDoorId === 'north_door'
            ? '祭坛霜铁门'
            : sanctumDoorId === 'crypt_seal_door'
              ? '圣陵封印门'
              : '祭坛石门');
    const mainDoorName = mainClosedDoor?.name || lockedDoorName;
    const lockedDoorCell = lockedDoor ? barrierTargetCell(lockedDoor) : null;
    const nearLockedDoor = Boolean(lockedDoorCell && distFtTo(lockedDoorCell) <= 5);
    const mainDoorCell = mainClosedDoor ? barrierTargetCell(mainClosedDoor) : null;
    const nearMainDoor = Boolean(mainDoorCell && distFtTo(mainDoorCell) <= 5);
    const sideDoorCell = sideClosedDoor ? barrierTargetCell(sideClosedDoor) : null;
    const nearSideDoor = Boolean(sideDoorCell && distFtTo(sideDoorCell) <= 5);
    const handSideDoorOk = Boolean(
      sideClosedDoor && (!dnd.lighting_enabled || !sideDoorCell || distFtTo(sideDoorCell) <= 30),
    );
    const handMechOk = Boolean(
      mechanismTok && (!dnd.lighting_enabled || distFtTo(mechanismTok.pos) <= 30),
    );

    const chips: SuggestedAction[] = [];

    const suggestApproach = (pos: [number, number], name: string) => {
      if (cellAt(pos)?.reachable === false) return;
      const [x, y] = pos;
      chips.push({ label: `靠近${name}(${x},${y})`, text: `移动到(${x},${y})`, kind: 'move' });
    };

    if (objKind === 'open_door') {
      if (nearMainDoor) {
        chips.push({ label: `推开${mainDoorName}`, text: `推开${mainDoorName}`, kind: 'move' });
      } else if (mainClosedDoor) {
        suggestApproach(mainClosedDoor.pos, mainDoorName);
      }
    } else if (objKind === 'claim_relic') {
      if (world.location.id === sanctumZoneId && relicTok) {
        const relicName = relicTok.label;
        const distFt = distFtTo(relicTok.pos);
        if (distFt > 5) {
          chips.push({ label: `走到${relicName}旁`, text: `走到${relicName}旁`, kind: 'move' });
        } else {
          chips.push({ label: `取走${relicName}`, text: `拿起${relicName}`, kind: 'item' });
        }
      } else if (sanctumConn) {
        chips.push({ label: `进入${sanctumConn.name}`, text: `前往${sanctumConn.name}`, kind: 'move' });
      }
    }

    const canAttack = isWizard || isCleric || isWarlock || isSorcerer || isBard ? canMagicAct : isDruid ? Boolean(dnd.economy.action) : canWeaponAct;
    const firstVisibleHostile = canAttack ? visibleHostiles[0] : undefined;
    const sideDoorName = sideClosedDoor?.name || '木门';

    if (isWizard) {
      if (canMagicAct && !hand) {
        if (handSideDoorOk) {
          chips.push({
            label: `法师之手推开${sideDoorName}`,
            text: `用法师之手推开${sideDoorName}`,
            kind: 'item',
          });
        } else if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `用法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      } else if (canAction && hand?.holding) {
        chips.push({
          label: `法师之手放下${hand.holding}`,
          text: `让法师之手把${hand.holding}放在我脚下`,
          kind: 'item',
        });
      } else if (canAction && hand) {
        if (sideConn && !hasKey && visibleKeyTok && visibleKeyTok.hand_liftable !== false) {
          chips.push({
            label: `法师之手取${visibleKeyTok.label}`,
            text: `让法师之手拿起${visibleKeyTok.label}`,
            kind: 'item',
          });
        }
        if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `让法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      }
      if (hasScorchingRay && firstVisibleHostile) {
        chips.push({
          label: `${p2}灼热射线 → ${firstVisibleHostile.label}`,
          text: `用${p2}灼热射线攻击${firstVisibleHostile.label}`,
          kind: 'item',
        });
      }
      if (firstVisibleHostile && greaseAllowedAt(firstVisibleHostile.pos)) {
        chips.push({
          label: `${p1}油腻术 → ${firstVisibleHostile.label}脚下`,
          text: `在${firstVisibleHostile.label}脚下施放${p1}油腻术`,
          kind: 'item',
        });
      } else if (firstVisibleHostile && !hasScorchingRay) {
        chips.push({
          label: `火焰箭 → ${firstVisibleHostile.label}`,
          text: `用火焰箭攻击${firstVisibleHostile.label}`,
          kind: 'item',
        });
      }
    } else if (isSorcerer) {
      if (dnd.can_innate_sorcery && !dnd.innate_sorcery?.active && visibleHostiles.length > 0) {
        chips.push({ label: '开启天生魔力', text: '开启天生魔力', kind: 'upgrade' });
      }
      if (canMagicAct && !hand && cantrips.some((s) => s.includes('法师之手'))) {
        if (handSideDoorOk) {
          chips.push({
            label: `法师之手推开${sideDoorName}`,
            text: `用法师之手推开${sideDoorName}`,
            kind: 'item',
          });
        } else if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `用法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      } else if (canAction && hand?.holding) {
        chips.push({
          label: `法师之手放下${hand.holding}`,
          text: `让法师之手把${hand.holding}放在我脚下`,
          kind: 'item',
        });
      } else if (canAction && hand) {
        if (sideConn && !hasKey && visibleKeyTok && visibleKeyTok.hand_liftable !== false) {
          chips.push({
            label: `法师之手取${visibleKeyTok.label}`,
            text: `让法师之手拿起${visibleKeyTok.label}`,
            kind: 'item',
          });
        }
        if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `让法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      }
      if (firstVisibleHostile) {
        if (
          hasBurningHands && hasSlot1 && firstVisibleHostile.burning_hands_ok &&
          !(pcTok && allyInBurningCone(pcTok.pos, firstVisibleHostile.pos))
        ) {
          chips.push({
            label: `${p1}燃烧之手 → ${firstVisibleHostile.label}`,
            text: `朝${firstVisibleHostile.label}施放${p1}燃烧之手`,
            kind: 'item',
          });
        } else if (cantrips.some((s) => s.includes('火焰箭'))) {
          chips.push({
            label: `火焰箭 → ${firstVisibleHostile.label}`,
            text: `用火焰箭攻击${firstVisibleHostile.label}`,
            kind: 'item',
          });
        }
      }
    } else if (isWarlock) {
      const firstHexHostile = visibleHostiles[0];
      if (firstHexHostile && distFtTo(firstHexHostile.pos) <= 90) {
        if (dnd.can_move_hex) {
          chips.push({
            label: `转移脆弱诅咒 → ${firstHexHostile.label}`,
            text: `转移脆弱诅咒至${firstHexHostile.label}`,
            kind: 'upgrade',
          });
        } else if (hasHex) {
          chips.push({
            label: `脆弱诅咒 → ${firstHexHostile.label}`,
            text: `对${firstHexHostile.label}施放脆弱诅咒`,
            kind: 'upgrade',
          });
        }
      }
      if (canMagicAct && !hand && cantrips.some((s) => s.includes('法师之手'))) {
        if (handSideDoorOk) {
          chips.push({
            label: `法师之手推开${sideDoorName}`,
            text: `用法师之手推开${sideDoorName}`,
            kind: 'item',
          });
        } else if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `用法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      } else if (canAction && hand?.holding) {
        chips.push({
          label: `法师之手放下${hand.holding}`,
          text: `让法师之手把${hand.holding}放在我脚下`,
          kind: 'item',
        });
      } else if (canAction && hand) {
        if (sideConn && !hasKey && visibleKeyTok && visibleKeyTok.hand_liftable !== false) {
          chips.push({
            label: `法师之手取${visibleKeyTok.label}`,
            text: `让法师之手拿起${visibleKeyTok.label}`,
            kind: 'item',
          });
        }
        if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `让法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      }
      if (firstVisibleHostile && distFtTo(firstVisibleHostile.pos) <= 120 && cantrips.some((s) => s.includes('魔能爆'))) {
        chips.push({
          label: `魔能爆 → ${firstVisibleHostile.label}`,
          text: `对${firstVisibleHostile.label}施放魔能爆`,
          kind: 'item',
        });
        chips.push({
          label: `斥力魔能爆 → ${firstVisibleHostile.label}`,
          text: `用斥力魔能爆击退${firstVisibleHostile.label}`,
          kind: 'item',
        });
      }
    } else if (isCleric) {
      if (firstVisibleHostile) {
        if (hasGuidingBolt) {
          chips.push({
            label: `${p1}曳光弹 → ${firstVisibleHostile.label}`,
            text: `用${p1}曳光弹攻击${firstVisibleHostile.label}`,
            kind: 'item',
          });
        } else {
          chips.push({
            label: `圣火术 → ${firstVisibleHostile.label}`,
            text: `用圣火术攻击${firstVisibleHostile.label}`,
            kind: 'item',
          });
        }
      }
      if (sideClosedDoor && !sideConn && !hasKey) {
        if (nearSideDoor) {
          chips.push({ label: `推开${sideDoorName}`, text: `推开${sideDoorName}`, kind: 'move' });
        } else {
          suggestApproach(sideClosedDoor.pos, sideDoorName);
        }
      } else if (sideConn && !hasKey) {
        chips.push({ label: `前往${sideConn.name}`, text: `前往${sideConn.name}`, kind: 'move' });
      } else if (hasKey && lockedDoor) {
        if (nearLockedDoor) {
          chips.push({
            label: `${keyItem!.name}解锁${lockedDoorName}`,
            text: `用${keyItem!.name}解锁${lockedDoorName}`,
            kind: 'item',
          });
        } else {
          suggestApproach(lockedDoor.pos, lockedDoorName);
        }
      }
      if (dnd.can_lesser_restoration && hasSlot2) {
        chips.push({ label: `${p2}次级复原术`, text: `对自己施放${p2}次级复原术`, kind: 'item' });
      }
      if (dnd.actor.hp < dnd.actor.max_hp && (hasHealingWord || hasCureWounds)) {
        chips.push({
          label: hasHealingWord ? `${p1}治疗真言自疗` : `${p1}疗伤术自疗`,
          text: hasHealingWord ? `对自己施放${p1}治疗真言` : `对自己施放${p1}疗伤术`,
          kind: 'item',
        });
      } else if (hasShieldOfFaith) {
        chips.push({ label: `${p1}虔诚护盾`, text: `对自己施放${p1}虔诚护盾`, kind: 'upgrade' });
      } else if (hasBless) {
        chips.push({ label: `${p1}祝福自身`, text: `对自己施放${p1}祝福术`, kind: 'upgrade' });
      }
    } else if (isBard) {
      if (canMagicAct && !hand && cantrips.some((s) => s.includes('法师之手'))) {
        if (handSideDoorOk) {
          chips.push({
            label: `法师之手推开${sideDoorName}`,
            text: `用法师之手推开${sideDoorName}`,
            kind: 'item',
          });
        } else if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `用法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      } else if (canAction && hand?.holding) {
        chips.push({
          label: `法师之手放下${hand.holding}`,
          text: `让法师之手把${hand.holding}放在我脚下`,
          kind: 'item',
        });
      } else if (canAction && hand) {
        if (sideConn && !hasKey && visibleKeyTok && visibleKeyTok.hand_liftable !== false) {
          chips.push({
            label: `法师之手取${visibleKeyTok.label}`,
            text: `让法师之手拿起${visibleKeyTok.label}`,
            kind: 'item',
          });
        }
        if (handMechOk && mechanismTok && objKind !== 'open_door' && objKind !== 'claim_relic') {
          const verb = mechanismTok.label.includes('绳') ? '拉动' : '拨动';
          chips.push({
            label: `法师之手${verb}${mechanismTok.label}`,
            text: `让法师之手${verb}${mechanismTok.label}`,
            kind: 'item',
          });
        }
      }
      if (firstVisibleHostile) {
        if (
          prepared.some((s) => s.includes('妖火')) &&
          hasSlot1 &&
          !dnd.concentration &&
          !firstVisibleHostile.faerie_fire &&
          cellAt(firstVisibleHostile.pos)?.faerie_fire_ok &&
          !allyInSquare(firstVisibleHostile.pos, 4)
        ) {
          const [fx, fy] = firstVisibleHostile.pos;
          chips.push({
            label: `${p1}妖火 → (${fx},${fy})`,
            text: `在(${fx},${fy})施放${p1}妖火`,
            kind: 'upgrade',
          });
        } else if (
          cantrips.some((s) => s.includes('恶言相加')) &&
          distFtTo(firstVisibleHostile.pos) <= 60 &&
          firstVisibleHostile.vicious_mockery_ok !== false
        ) {
          chips.push({
            label: `恶言相加 → ${firstVisibleHostile.label}`,
            text: `对${firstVisibleHostile.label}施放恶言相加`,
            kind: 'item',
          });
        }
      }
      if (dnd.can_lesser_restoration && hasSlot2) {
        chips.push({ label: `${p2}次级复原术`, text: `对自己施放${p2}次级复原术`, kind: 'item' });
      }
      if (dnd.actor.hp < dnd.actor.max_hp && hasBardHealingWord) {
        chips.push({ label: `${bardP1}治疗真言自疗`, text: `对自己施放${bardP1}治疗真言`, kind: 'item' });
      } else if (hasLongstrider && chips.length < 4) {
        chips.push({ label: `${p1}大步奔行`, text: `对自己施放${p1}大步奔行`, kind: 'upgrade' });
      }
    } else if (isDruid) {
      if (inWildShape) {
        if (firstVisibleHostile && distFtTo(firstVisibleHostile.pos) <= 5) {
          const fid = dnd.wild_shape_form?.form_id;
          chips.push({
            label: fid === 'giant_wolf_spider' ? `巨狼蛛噬咬 → ${firstVisibleHostile.label}` : `狼咬 → ${firstVisibleHostile.label}`,
            text: fid === 'giant_wolf_spider' ? `用巨狼蛛噬咬攻击${firstVisibleHostile.label}` : `用狼咬攻击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        }
        if (dnd.can_lands_aid && firstVisibleHostile && cellAt(firstVisibleHostile.pos)?.lands_aid_ok) {
          const [lx, ly] = firstVisibleHostile.pos;
          chips.push({
            label: `大地之助 → ${firstVisibleHostile.label}`,
            text: `在(${lx},${ly})施展大地之助攻击${firstVisibleHostile.label}`,
            kind: 'item',
          });
        }
        if (dnd.can_end_wild_shape) {
          chips.push({ label: '解除荒野形态', text: '解除荒野形态', kind: 'upgrade' });
        }
      } else {
        if (dnd.can_shillelagh && !dnd.shillelagh && visibleHostiles.length > 0) {
          chips.push({ label: '橡棍术', text: '对木棍施放橡棍术', kind: 'upgrade' });
        }
        if (firstVisibleHostile) {
          if (
            canDruidMagic &&
            druidSlot1 !== null &&
            prepared.some((s) => s.includes('雷鸣波')) &&
            firstVisibleHostile.thunderwave_ok &&
            pcTok
          ) {
            const dx = firstVisibleHostile.pos[0] - pcTok.pos[0];
            const dy = firstVisibleHostile.pos[1] - pcTok.pos[1];
            let dirZh: string | null = null;
            if (dy > 0 && dy <= 3 && Math.abs(dx) <= 1) dirZh = '北';
            else if (dy < 0 && dy >= -3 && Math.abs(dx) <= 1) dirZh = '南';
            else if (dx > 0 && dx <= 3 && Math.abs(dy) <= 1) dirZh = '东';
            else if (dx < 0 && dx >= -3 && Math.abs(dy) <= 1) dirZh = '西';
            if (dirZh && !allyInForwardCube(pcTok.pos, dirZh)) {
              chips.push({
                label: `${dp1}雷鸣波（朝${dirZh}）`,
                text: `朝${dirZh}施放${dp1}雷鸣波`,
                kind: 'item',
              });
            }
          } else if (
            canDruidMagic &&
            cantrips.some((s) => s.includes('星辰微光') || s.includes('星光微曳')) &&
            distFtTo(firstVisibleHostile.pos) <= 60
          ) {
            chips.push({
              label: `星辰微光 → ${firstVisibleHostile.label}`,
              text: `对${firstVisibleHostile.label}施放星辰微光`,
              kind: 'item',
            });
          }
        }
        if (dnd.can_wild_shape && chips.length < 3) {
          chips.push({ label: '荒野形态·狼', text: '使用荒野形态化身为狼', kind: 'upgrade' });
        }
        if (dnd.can_lesser_restoration && dnd.economy.bonus_action && druidSlot2 !== null) {
          chips.push({ label: `${dp2}次级复原术`, text: `对自己施放${dp2}次级复原术`, kind: 'item' });
        }
        if (dnd.actor.hp < dnd.actor.max_hp && hasDruidHealingWord) {
          chips.push({ label: `${dp1}治疗真言自疗`, text: `对自己施放${dp1}治疗真言`, kind: 'item' });
        } else if (
          canDruidMagic &&
          druidSlot1 !== null &&
          !dnd.longstrider &&
          prepared.some((s) => s.includes('大步奔行')) &&
          chips.length < 4
        ) {
          chips.push({ label: `${dp1}大步奔行`, text: `对自己施放${dp1}大步奔行`, kind: 'upgrade' });
        }
      }
      if (!inWildShape && sideClosedDoor && !sideConn && !hasKey) {
        if (nearSideDoor) {
          chips.push({ label: `推开${sideDoorName}`, text: `推开${sideDoorName}`, kind: 'move' });
        } else {
          suggestApproach(sideClosedDoor.pos, sideDoorName);
        }
      } else if (sideConn && !hasKey) {
        chips.push({ label: `前往${sideConn.name}`, text: `前往${sideConn.name}`, kind: 'move' });
      } else if (!inWildShape && hasKey && lockedDoor) {
        if (nearLockedDoor) {
          chips.push({
            label: `${keyItem!.name}解锁${lockedDoorName}`,
            text: `用${keyItem!.name}解锁${lockedDoorName}`,
            kind: 'item',
          });
        } else {
          suggestApproach(lockedDoor.pos, lockedDoorName);
        }
      }
    } else if (isRogue) {
      if (firstVisibleHostile) {
        const dFt = distFtTo(firstVisibleHostile.pos);
        if (dFt <= 5 && primaryMelee) {
          chips.push({
            label: `${primaryMelee.name}攻击${firstVisibleHostile.label}`,
            text: `用${primaryMelee.name}攻击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        } else if (hasShortbow && dFt <= 80) {
          chips.push({
            label: `短弓射击${firstVisibleHostile.label}`,
            text: `用短弓射击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        }
      }
      const visibleFogCell = mapCells.find(
        (c) =>
          c.obscured && c.reachable !== false &&
          (!pcTok || c.pos[0] !== pcTok.pos[0] || c.pos[1] !== pcTok.pos[1]),
      );
      if (canHideNow && canMainAct) {
        chips.push({ label: '原地隐匿', text: '隐匿', kind: 'upgrade' });
      } else if (visibleHostiles.length > 0 && visibleFogCell) {
        const [fx, fy] = visibleFogCell.pos;
        chips.push({ label: `踏入浓雾(${fx},${fy})`, text: `移动到(${fx},${fy})`, kind: 'move' });
      } else if (
        world.location.id === 'cellar_hall' &&
        visibleHostiles.length > 0 &&
        !(pcTok && pcTok.pos[0] === 1 && pcTok.pos[1] === 3) &&
        mapCells.some((c) => c.pos[0] === 1 && c.pos[1] === 3 && c.visibility !== 'seen' && c.reachable !== false)
      ) {
        chips.push({ label: '躲至石柱后(1,3)', text: '移动到(1,3)', kind: 'move' });
      }
      if (hasThievesTools && !sanctumConn && objKind !== 'open_door' && objKind !== 'claim_relic') {
        if (nearLockedDoor) {
          chips.push({
            label: `盗贼工具撬${lockedDoorName}`,
            text: `用盗贼工具撬开${lockedDoorName}`,
            kind: 'item',
          });
        } else if (lockedDoor?.id === 'north_door' || lockedDoor?.id === 'crypt_seal_door') {
          suggestApproach(lockedDoor.pos, lockedDoorName);
        } else if (
          lockedDoor &&
          pcTok &&
          !(pcTok.pos[0] === 5 && pcTok.pos[1] === 6) &&
          mapCells.some((c) => c.pos[0] === 5 && c.pos[1] === 6)
        ) {
          suggestApproach([5, 6], lockedDoorName);
        }
      } else if (sideClosedDoor && nearSideDoor) {
        chips.push({ label: `推开${sideDoorName}`, text: `推开${sideDoorName}`, kind: 'move' });
      }
    } else {
      const firstMarkHostile = visibleHostiles[0];
      if (isRanger && firstMarkHostile && distFtTo(firstMarkHostile.pos) <= 90) {
        if (dnd.can_move_hunters_mark) {
          chips.push({
            label: `转移猎人印记 → ${firstMarkHostile.label}`,
            text: `转移猎人印记至${firstMarkHostile.label}`,
            kind: 'upgrade',
          });
        } else if (hasHuntersMarkFree) {
          chips.push({
            label: `猎人印记 → ${firstMarkHostile.label}`,
            text: `对${firstMarkHostile.label}施放猎人印记`,
            kind: 'upgrade',
          });
        } else if (hasHuntersMarkPaid && slot1Level !== null) {
          const hmSlot = explicitSlotZh(slot1Level);
          chips.push({
            label: `${hmSlot}猎人印记 → ${firstMarkHostile.label}`,
            text: `消耗${hmSlot}对${firstMarkHostile.label}施放猎人印记`,
            kind: 'upgrade',
          });
        }
      }
      if (firstVisibleHostile) {
        const dFt = distFtTo(firstVisibleHostile.pos);
        if (dFt <= 5 && primaryMelee) {
          chips.push({
            label: `${primaryMelee.name}攻击${firstVisibleHostile.label}`,
            text: `用${primaryMelee.name}攻击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        } else if (magicLongbow && dFt <= 150) {
          chips.push({
            label: `${magicLongbow.name}射击${firstVisibleHostile.label}`,
            text: `用${magicLongbow.name}射击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        } else if (hasLongbow && dFt <= 150) {
          chips.push({
            label: `长弓射击${firstVisibleHostile.label}`,
            text: `用长弓射击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        } else if (thrownHandaxe && dFt <= (thrownHandaxe.thrown_long_range_ft ?? 60)) {
          chips.push({
            label: `投掷手斧${firstVisibleHostile.label}`,
            text: `投掷手斧攻击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        } else if (thrownJavelin && dFt <= (thrownJavelin.thrown_long_range_ft ?? 120)) {
          chips.push({
            label: `投掷标枪${firstVisibleHostile.label}`,
            text: `投掷标枪攻击${firstVisibleHostile.label}`,
            kind: 'combat_attack',
          });
        }
      }
      if (sideClosedDoor && !sideConn && !hasKey) {
        if (nearSideDoor) {
          chips.push({ label: `推开${sideDoorName}`, text: `推开${sideDoorName}`, kind: 'move' });
        } else {
          suggestApproach(sideClosedDoor.pos, sideDoorName);
        }
      } else if (sideConn && !hasKey) {
        chips.push({ label: `前往${sideConn.name}`, text: `前往${sideConn.name}`, kind: 'move' });
      } else if (hasKey && lockedDoor) {
        if (nearLockedDoor) {
          chips.push({
            label: `${keyItem!.name}解锁${lockedDoorName}`,
            text: `用${keyItem!.name}解锁${lockedDoorName}`,
            kind: 'item',
          });
        } else {
          suggestApproach(lockedDoor.pos, lockedDoorName);
        }
      }
      if (canBonusAct && hasSecondWind && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: '回气自疗', text: '使用回气恢复生命值', kind: 'item' });
      }
      if (dnd.can_lay_on_hands_cure) {
        chips.push({ label: '圣手解毒', text: '用圣手治疗解毒', kind: 'item' });
      }
      if (dnd.can_lay_on_hands_heal) {
        chips.push({ label: '圣手治疗', text: '圣手治疗', kind: 'item' });
      }
      if (hasShieldOfFaith) {
        chips.push({ label: `${p1}虔诚护盾`, text: `对自己施放${p1}虔诚护盾`, kind: 'upgrade' });
      }
      if (isRanger && hasCureWounds && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: `${p1}疗伤术自疗`, text: `对自己施放${p1}疗伤术`, kind: 'item' });
      }
      if (hasLongstrider && chips.length < 4) {
        chips.push({ label: `${p1}大步奔行`, text: `对自己施放${p1}大步奔行`, kind: 'upgrade' });
      }
    }

    if (dnd.can_level_up) {
      const targetLvl = dnd.level_up_info?.target_level ?? dnd.actor.level + 1;
      if (targetLvl >= 5) {
        chips.unshift({
          label: '升至5级',
          text: '升至5级',
          kind: 'upgrade',
        });
      } else {
        chips.unshift({
          label: '升至4级·属性提升',
          text: '升至4级并选择属性提升',
          kind: 'upgrade',
        });
      }
    }
    const attunableHeld = (dnd.magic_items ?? []).filter((it) => it.can_attune);
    for (const item of attunableHeld.slice(0, 2)) {
      if (!inWildShape) {
        chips.push({
          label: `短休同调${item.name}`,
          text: `短休并同调${item.name}`,
          kind: 'upgrade',
        });
      }
    }
    const unattunableHeld = (dnd.magic_items ?? []).filter((it) => it.can_unattune);
    for (const item of unattunableHeld.slice(0, 2)) {
      if (!inWildShape) {
        chips.push({
          label: `解除同调${item.name}`,
          text: `短休并解除同调${item.name}`,
          kind: 'item',
        });
      }
    }
    const equippableShield = (dnd.magic_items ?? []).find((it) => it.can_equip);
    if (!inWildShape && equippableShield) {
      chips.push({
        label: `装备${equippableShield.name}`,
        text: `装备${equippableShield.name}`,
        kind: 'upgrade',
      });
    }
    const unequippableShield = (dnd.magic_items ?? []).find((it) => it.can_unequip);
    if (!inWildShape && unequippableShield) {
      chips.push({
        label: `卸下${unequippableShield.name}`,
        text: `卸下${unequippableShield.name}`,
        kind: 'item',
      });
    }
    if (!inWildShape && dnd.can_spirit_guardians && !dnd.spirit_guardians) {
      chips.push({
        label: '施放灵体守卫',
        text: '施放灵体守卫',
        kind: 'upgrade',
      });
    }
    if (
      !inWildShape &&
      dnd.companion?.dead &&
      dnd.companion.visible &&
      (dnd.companion.can_revivify || dnd.can_revivify_ally)
    ) {
      chips.unshift({
        label: `回生术复活${dnd.companion.name}`,
        text: `对${dnd.companion.name}施放回生术`,
        kind: 'upgrade',
      });
    }
    if (!inWildShape && dnd.companion?.visible && dnd.companion.can_shake_awake) {
      chips.unshift({
        label: `摇醒${dnd.companion.name}`,
        text: `摇醒${dnd.companion.name}`,
        kind: 'upgrade',
      });
    }
    if (!inWildShape && hasGreaterHealingPotion && dnd.actor.hp < dnd.actor.max_hp) {
      chips.push({ label: '喝强效药水', text: '喝下强效治疗药水', kind: 'item' });
    }
    if (!inWildShape && hasHealingPotion && dnd.actor.hp < dnd.actor.max_hp) {
      chips.push({ label: '喝治疗药水', text: '喝下治疗药水', kind: 'item' });
    }
    const visiblePotionTok = mapTokens.find(
      (t) =>
        t.kind === 'object' &&
        (t.id === 'greater_healing_potion' ||
          t.id === 'healing_potion' ||
          t.label.includes('治疗药水')),
    );
    const alreadyHeldSamePotion =
      visiblePotionTok?.id === 'greater_healing_potion'
        ? hasGreaterHealingPotion
        : hasHealingPotion;
    if (!inWildShape && !alreadyHeldSamePotion && visiblePotionTok && distFtTo(visiblePotionTok.pos) <= 5) {
      chips.push({ label: `拿起${visiblePotionTok.label}`, text: `拿起${visiblePotionTok.label}`, kind: 'item' });
    }
    const visibleMagicLootTok = mapTokens.find(
      (t) =>
        t.kind === 'object' &&
        (t.id === 'cloak_of_protection' ||
          t.id === 'stone_of_good_luck' ||
          t.id === 'ring_of_protection' ||
          t.id === 'wand_of_magic_missiles' ||
          t.id === 'mace_plus_1' ||
          t.id === 'longsword_plus_1' ||
          t.id === 'longbow_plus_1' ||
          t.id === 'shield_plus_1' ||
          t.requires_attunement) &&
        distFtTo(t.pos) <= 5,
    );
    if (!inWildShape && visibleMagicLootTok) {
      chips.push({
        label: `拿起${visibleMagicLootTok.label}`,
        text: `拿起${visibleMagicLootTok.label}`,
        kind: 'item',
      });
    }
    if (!inWildShape && oilName && pcTok && firstVisibleHostile) {
      const [hx, hy] = firstVisibleHostile.pos;
      if (distFtTo([hx, hy]) <= 5 && !oilAt(dnd.tactical_map, hx, hy)) {
        chips.push({ label: '泼洒灯油', text: `把${oilName}泼在(${hx},${hy})`, kind: 'item' });
      }
    }
    if (dnd.can_escape_web) {
      chips.unshift({ label: '挣脱蛛网', text: '挣脱蛛网', kind: 'upgrade' });
    }
    if (dnd.can_escape_entangle) {
      chips.unshift({ label: '挣脱纠缠', text: '挣脱纠缠藤蔓', kind: 'upgrade' });
    }
    const disarmableTrapExplore = mapTokens.find((t) => t.kind === 'trap' && t.trap_disarm_ok);
    if (disarmableTrapExplore) {
      chips.unshift({
        label: `解除${disarmableTrapExplore.label}`,
        text: `用盗贼工具解除${disarmableTrapExplore.label}`,
        kind: 'item',
      });
    }
    const visibleDroppedWeapon = mapTokens.find(
      (t) => t.kind === 'object' && /手斧|匕首|标枪/.test(t.label) && distFtTo(t.pos) <= 5,
    );
    if (!inWildShape && visibleDroppedWeapon) {
      chips.push({
        label: `拿起${visibleDroppedWeapon.label}`,
        text: `拿起${visibleDroppedWeapon.label}`,
        kind: 'item',
      });
    }
    const shortRestBenefit =
      (dnd.actor.hp < dnd.actor.max_hp && (dnd.hit_dice?.current ?? 0) > 0) ||
      Boolean(dnd.pact_magic && dnd.pact_magic.current < dnd.pact_magic.max) ||
      Boolean(dnd.focus_points && dnd.focus_points.current < dnd.focus_points.max) ||
      Boolean(dnd.wild_shape_uses && dnd.wild_shape_uses.current < dnd.wild_shape_uses.max) ||
      (dnd.features ?? []).some(
        (f) =>
          (f.id === 'action_surge' ||
            f.id === 'second_wind' ||
            f.id === 'channel_divinity' ||
            f.id === 'rage' ||
            f.id === 'monks_focus' ||
            f.id === 'wild_shape') &&
          f.uses < f.max_uses,
      );
    if (dnd.can_short_rest && shortRestBenefit) {
      chips.unshift({ label: '短休恢复', text: '短休', kind: 'item' });
    }
    if (
      dnd.lighting_enabled &&
      mechanismTok &&
      !inWildShape &&
      objKind !== 'open_door' &&
      objKind !== 'claim_relic' &&
      distFtTo(mechanismTok.pos) <= 5
    ) {
      chips.unshift({
        label: `拨动${mechanismTok.label}`,
        text: `拨动${mechanismTok.label}`,
        kind: 'item',
      });
    }
    if (allyTok?.can_grant_bardic_inspiration && chips.length < 4) {
      chips.push({
        label: `赋予${allyTok.label}诗人激励`,
        text: `给${allyTok.label}诗人激励`,
        kind: 'upgrade',
      });
    }
    const lightableBrazierExplore = mapTokens.find(
      (t) => t.kind === 'object' && (t.light_ok || (!isSilenced && t.fire_bolt_light_ok)),
    );
    if (lightableBrazierExplore && chips.length < 4) {
      chips.push({
        label: `点燃${lightableBrazierExplore.label}`,
        text: lightableBrazierExplore.light_ok
          ? `点燃${lightableBrazierExplore.label}`
          : `用火焰箭点燃${lightableBrazierExplore.label}`,
        kind: 'item',
      });
    }
    prependAllyRescueChips(chips);
    const searchChip: SuggestedAction | null = canMainAct
      ? { label: '仔细搜查周围', text: '仔细搜查周围', kind: 'inspect' }
      : null;
    const canEnterTb =
      dnd.can_enter_turn_based !== undefined
        ? dnd.can_enter_turn_based
        : dnd.encounter_status === 'paused' ||
          (dnd.encounter_status !== 'ended' &&
            (visibleHostiles.length > 0 || world.npcs.some((n) => n.role === '敌对')));
    if (canEnterTb) {
      return [
        ...chips.slice(0, 4),
        ...(searchChip ? [searchChip] : []),
        {
          label: dnd.encounter_status === 'paused' ? '恢复回合制' : '进入回合制',
          text: dnd.encounter_status === 'paused' ? '恢复回合制' : '进入回合制',
          kind: 'move',
        },
      ];
    }
    return [...chips.slice(0, 4), ...(searchChip ? [searchChip] : [])];
  }

  if (Array.isArray(world.action_options) && world.action_options.length > 0) {
    const limit = world.deadline_choice ? world.action_options.length : world.combat ? 8 : 6;
    return world.action_options.slice(0, limit).map((opt) => ({
      label: opt.label,
      text: opt.label,
      kind: opt.kind,
      actionId: opt.id,
      targetId: opt.target_id,
      costMinutes: getActionMinutes(opt),
      reachesDeadline: Boolean(opt.reaches_deadline),
    }));
  }

  if (world.deadline_choice) return [];

  if (world.suggested_actions && world.suggested_actions.length > 0) {
    return world.suggested_actions.slice(0, 5);
  }

  const actions: SuggestedAction[] = [];

  if (world.appointment?.action) {
    actions.push({
      label: world.appointment.label || '赴约',
      text: world.appointment.action,
      kind: 'appointment',
    });
  }

  if (world.npcs.length > 0) {
    const leadNpc = world.npcs[0];
    actions.push({
      label: `问询${leadNpc.name}`,
      text: `向${leadNpc.name}打听眼下的情况与去向`,
      kind: 'talk',
    });
  }

  if (world.location.connections.length > 0) {
    const firstPlace = world.location.connections[0];
    actions.push({
      label: `前往${firstPlace.name}`,
      text: `前往${firstPlace.name}`,
      kind: 'move',
    });
    if (world.location.connections.length > 1 && actions.length < 4) {
      const secondPlace = world.location.connections[1];
      actions.push({
        label: `去${secondPlace.name}`,
        text: `前往${secondPlace.name}`,
        kind: 'move',
      });
    }
  }

  if (world.inventory.length > 0 && actions.length < 5) {
    const item = world.inventory[0];
    actions.push({
      label: `查看${item.name}`,
      text: `仔细查看手中的${item.name}`,
      kind: 'item',
    });
  }

  if (actions.length < 5) {
    actions.push({
      label: '留心四周',
      text: `环顾${world.location.name}四周，留意细节与动静`,
      kind: 'inspect',
    });
  }

  return actions.slice(0, 5);
}
