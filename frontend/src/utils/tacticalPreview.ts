import type { Dnd5eView, DndTacticalBarrier, DndTacticalMap } from '../types/dnd5e';

export type PreviewTone =
  | 'fire'
  | 'lightning'
  | 'silence'
  | 'nature'
  | 'psychic'
  | 'fog'
  | 'frost'
  | 'radiant'
  | 'grease'
  | 'reach'
  | 'move'
  | 'ranged';

export interface TacticalPreviewResult {
  tone: PreviewTone;
  cells: [number, number][];
  line?: { from: [number, number]; to: [number, number]; dashed?: boolean };
  targetCell?: [number, number];
  summary: string;
}

function posKey(x: number, y: number): string {
  return `${x},${y}`;
}

function edgeKey(ax: number, ay: number, bx: number, by: number): string {
  if (ax < bx || (ax === bx && ay < by)) {
    return `${ax},${ay}|${bx},${by}`;
  }
  return `${bx},${by}|${ax},${ay}`;
}

function neighborFromSide(x: number, y: number, side: string): [number, number] | null {
  if (side === 'n') return [x, y + 1];
  if (side === 's') return [x, y - 1];
  if (side === 'e') return [x + 1, y];
  if (side === 'w') return [x - 1, y];
  return null;
}

/**
 * Build blocked borders strictly from already-revealed barriers.
 * Iron grates allow line-of-effect spells through; solid walls and closed/locked doors block.
 */
function buildBlockingEdges(barriers: DndTacticalBarrier[]): Set<string> {
  const blocked = new Set<string>();
  for (const b of barriers) {
    const isSolidWall = b.kind === 'wall' && b.state === 'solid';
    const isClosedDoor = b.kind === 'door' && (b.state === 'closed' || b.state === 'locked');
    if (!isSolidWall && !isClosedDoor) continue;
    const nb = neighborFromSide(b.pos[0], b.pos[1], b.side);
    if (nb) {
      blocked.add(edgeKey(b.pos[0], b.pos[1], nb[0], nb[1]));
    }
  }
  return blocked;
}

function isOpenStep(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  visibleCells: Map<string, [number, number]>,
  blockedEdges: Set<string>,
): boolean {
  return (
    visibleCells.has(posKey(ax, ay)) &&
    visibleCells.has(posKey(bx, by)) &&
    !blockedEdges.has(edgeKey(ax, ay, bx, by))
  );
}

/**
 * Exact 1:1 mirror of backend TacticalGrid._cross restricted to visibleCells & revealed barriers.
 */
function canCrossStep(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  visibleCells: Map<string, [number, number]>,
  blockedEdges: Set<string>,
): boolean {
  if (ax === bx || ay === by) {
    return isOpenStep(ax, ay, bx, by, visibleCells, blockedEdges);
  }
  // Diagonal crossing requires at least one unobstructed orthogonal side at the shared corner.
  const side1Open =
    isOpenStep(ax, ay, ax, by, visibleCells, blockedEdges) &&
    isOpenStep(ax, by, bx, by, visibleCells, blockedEdges);
  const side2Open =
    isOpenStep(ax, ay, bx, ay, visibleCells, blockedEdges) &&
    isOpenStep(bx, ay, bx, by, visibleCells, blockedEdges);
  return side1Open || side2Open;
}

/**
 * Exact straight-line cell-center Line-of-Effect ray (no corner wrapping, zero floating-point drift).
 * 1:1 mirror of backend TacticalGrid._ray / has_clear_path strictly inside visibleCells.
 */
function hasClearRay(
  origin: [number, number],
  target: [number, number],
  visibleCells: Map<string, [number, number]>,
  blockedEdges: Set<string>,
): boolean {
  if (!visibleCells.has(posKey(origin[0], origin[1])) || !visibleCells.has(posKey(target[0], target[1]))) {
    return false;
  }
  let px = origin[0];
  let py = origin[1];
  const tx = target[0];
  const ty = target[1];
  if (px === tx && py === ty) return true;

  const dx = tx - px;
  const dy = ty - py;
  const stepX = dx > 0 ? 1 : -1;
  const stepY = dy > 0 ? 1 : -1;
  const spanX = Math.abs(dx);
  const spanY = Math.abs(dy);
  let crossedX = 0;
  let crossedY = 0;

  while (px !== tx || py !== ty) {
    let moveX = false;
    let moveY = false;
    if (crossedX < spanX && crossedY < spanY) {
      // Exact integer comparison of Fraction(2*crossedX + 1, 2*spanX) vs Fraction(2*crossedY + 1, 2*spanY)
      const lhs = (2 * crossedX + 1) * spanY;
      const rhs = (2 * crossedY + 1) * spanX;
      if (lhs < rhs) {
        moveX = true;
      } else if (rhs < lhs) {
        moveY = true;
      } else {
        moveX = true;
        moveY = true;
      }
    } else if (crossedX < spanX) {
      moveX = true;
    } else {
      moveY = true;
    }

    const nx = moveX ? px + stepX : px;
    const ny = moveY ? py + stepY : py;
    if (!canCrossStep(px, py, nx, ny, visibleCells, blockedEdges)) {
      return false;
    }
    if (moveX) crossedX += 1;
    if (moveY) crossedY += 1;
    px = nx;
    py = ny;
  }
  return true;
}

/**
 * Exact 1:1 mirror of backend grid.compass_direction(origin, target).
 */
function compassVector(origin: [number, number], target: [number, number]): [number, number] | null {
  const dx = target[0] - origin[0];
  const dy = target[1] - origin[1];
  if (dx === 0 && dy === 0) return null;
  const cross = 2 * Math.abs(dx * dy);
  if (dx * dx + cross < dy * dy) {
    return [0, dy > 0 ? 1 : -1];
  }
  if (dy * dy + cross < dx * dx) {
    return [dx > 0 ? 1 : -1, 0];
  }
  return [dx > 0 ? 1 : -1, dy > 0 ? 1 : -1];
}

function collectVisibleCircleCells(
  center: [number, number],
  radiusCells: number,
  visibleCells: Map<string, [number, number]>,
  blockedEdges: Set<string>,
): [number, number][] {
  const [cx, cy] = center;
  const rSq = radiusCells * radiusCells;
  const result: [number, number][] = [];
  for (const cell of visibleCells.values()) {
    const dx = cell[0] - cx;
    const dy = cell[1] - cy;
    if (dx * dx + dy * dy <= rSq && hasClearRay(center, cell, visibleCells, blockedEdges)) {
      result.push(cell);
    }
  }
  return result;
}

/**
 * Southwest-anchored square/cube footprint: [x..x+count-1] x [y..y+count-1]
 * with straight-line LoE from anchor and strictly inside visibleCells.
 */
function collectVisibleAnchoredSquareCells(
  anchor: [number, number],
  sideCells: number,
  visibleCells: Map<string, [number, number]>,
  blockedEdges: Set<string>,
): [number, number][] {
  const [ax, ay] = anchor;
  if (!visibleCells.has(posKey(ax, ay))) return [];
  const result: [number, number][] = [];
  for (let dx = 0; dx < sideCells; dx++) {
    for (let dy = 0; dy < sideCells; dy++) {
      const cell: [number, number] = [ax + dx, ay + dy];
      if (visibleCells.has(posKey(cell[0], cell[1])) && hasClearRay(anchor, cell, visibleCells, blockedEdges)) {
        result.push(cell);
      }
    }
  }
  return result;
}

function parseSpellSlotLevel(text: string): number {
  if (/三环|3环/.test(text)) return 3;
  if (/二环|2环/.test(text)) return 2;
  return 1;
}

interface SquareAoESpec {
  match: RegExp;
  name: string;
  sideCells: number;
  sizeLabel: string;
  tone: PreviewTone;
}

const SQUARE_AOE_SPECS: SquareAoESpec[] = [
  { match: /催眠图纹/, name: '催眠图纹', sideCells: 6, sizeLabel: '30ft 立方', tone: 'psychic' },
  { match: /蛛网术/, name: '蛛网术', sideCells: 4, sizeLabel: '20ft 立方', tone: 'fog' },
  { match: /纠缠术/, name: '纠缠术', sideCells: 4, sizeLabel: '20ft 方形', tone: 'nature' },
  { match: /妖火/, name: '妖火', sideCells: 4, sizeLabel: '20ft 立方', tone: 'radiant' },
  { match: /油腻术/, name: '油腻术', sideCells: 2, sizeLabel: '10ft 方形', tone: 'grease' },
];

interface SphereAoESpec {
  match: RegExp;
  name: string;
  radiusCells: number;
  sizeLabel: string;
  tone: PreviewTone;
}

const SPHERE_AOE_SPECS: SphereAoESpec[] = [
  { match: /火球术/, name: '火球术', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'fire' },
  { match: /沉默术/, name: '沉默术', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'silence' },
  { match: /荆棘丛生/, name: '荆棘丛生', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'nature' },
  { match: /粉碎音波/, name: '粉碎音波', radiusCells: 2, sizeLabel: '10ft 球形', tone: 'frost' },
  { match: /大地之助/, name: '大地之助', radiusCells: 2, sizeLabel: '10ft 球形', tone: 'nature' },
  { match: /月华之光/, name: '月华之光', radiusCells: 1, sizeLabel: '5ft 光柱', tone: 'frost' },
];

/**
 * Pure zero-leak tactical preview calculator aligned 1:1 with backend grid.py & kernel.py geometry.
 * Strictly reads ONLY `map.cells` (`visibility !== 'seen'`) and revealed `map.barriers`.
 */
export function computeZeroLeakPreview(
  map: DndTacticalMap,
  pcPos: [number, number],
  selectedPos: [number, number],
  chip: { label: string; command: string },
  dnd?: Dnd5eView,
): TacticalPreviewResult | null {
  const cellFt = map.cell_ft || 5;
  const visibleCells = new Map<string, [number, number]>();
  for (const c of map.cells) {
    if (c.visibility !== 'seen') {
      visibleCells.set(posKey(c.pos[0], c.pos[1]), c.pos);
    }
  }
  const blockedEdges = buildBlockingEdges(map.barriers);
  const text = `${chip.label} ${chip.command}`;
  const distFt =
    Math.max(Math.abs(pcPos[0] - selectedPos[0]), Math.abs(pcPos[1] - selectedPos[1])) * cellFt;

  // 1. Lightning Bolt: 100ft x 5ft exact 8-way straight ray (grid.compass_direction + line_cover)
  if (/闪电束/.test(text)) {
    const dir = compassVector(pcPos, selectedPos);
    if (!dir) return null;
    const [vx, vy] = dir;
    const lineCells: [number, number][] = [];
    for (let step = 1; step <= 20; step++) {
      const cell: [number, number] = [pcPos[0] + step * vx, pcPos[1] + step * vy];
      if (!visibleCells.has(posKey(cell[0], cell[1]))) break;
      if (!hasClearRay(pcPos, cell, visibleCells, blockedEdges)) break;
      lineCells.push(cell);
    }
    if (!lineCells.length) return null;
    return {
      tone: 'lightning',
      cells: lineCells,
      line: { from: pcPos, to: lineCells[lineCells.length - 1] },
      summary: `闪电束 100×5ft 直线 · 覆盖可见 ${lineCells.length} 格`,
    };
  }

  // 2. Fog Cloud with upcast radius support (1st=20ft/r4, 2nd=40ft/r8, 3rd=60ft/r12)
  if (/云雾术/.test(text)) {
    const slotLvl = parseSpellSlotLevel(text);
    const radiusCells = slotLvl * 4;
    const radiusFt = radiusCells * cellFt;
    const cells = collectVisibleCircleCells(selectedPos, radiusCells, visibleCells, blockedEdges);
    if (!cells.length) return null;
    return {
      tone: 'fog',
      cells,
      targetCell: selectedPos,
      summary: `云雾术 ${radiusFt}ft 球形 · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 3. Southwest-anchored Square / Cubic AoE spells (Grease 2x2, Web/Entangle/Faerie 4x4, Hypnotic 6x6)
  for (const spec of SQUARE_AOE_SPECS) {
    if (!spec.match.test(text)) continue;
    const cells = collectVisibleAnchoredSquareCells(
      selectedPos,
      spec.sideCells,
      visibleCells,
      blockedEdges,
    );
    if (!cells.length) return null;
    return {
      tone: spec.tone,
      cells,
      targetCell: selectedPos,
      summary: `${spec.name} ${spec.sizeLabel} · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 4. Spherical / Cylindrical AoE spells (exact dx^2 + dy^2 <= r^2 + straight-line LoE, no corner wrap)
  for (const spec of SPHERE_AOE_SPECS) {
    if (!spec.match.test(text)) continue;
    const cells = collectVisibleCircleCells(selectedPos, spec.radiusCells, visibleCells, blockedEdges);
    if (!cells.length) return null;
    return {
      tone: spec.tone,
      cells,
      targetCell: selectedPos,
      summary: `${spec.name} ${spec.sizeLabel} · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 5. Burning Hands: exact 8-way 15ft cone (mirror of grid.cone_cover)
  if (/燃烧之手/.test(text)) {
    const dir = compassVector(pcPos, selectedPos);
    if (!dir) return null;
    const [vx, vy] = dir;
    const length = 3;
    const maxDepthSq = length * length * (vx * vx + vy * vy);
    const cells: [number, number][] = [];
    for (let dx = -length; dx <= length; dx++) {
      for (let dy = -length; dy <= length; dy++) {
        const depth = dx * vx + dy * vy;
        const lateral = Math.abs(dx * vy - dy * vx);
        if (depth > 0 && depth * depth <= maxDepthSq && 2 * lateral <= depth) {
          const cell: [number, number] = [pcPos[0] + dx, pcPos[1] + dy];
          if (visibleCells.has(posKey(cell[0], cell[1])) && hasClearRay(pcPos, cell, visibleCells, blockedEdges)) {
            cells.push(cell);
          }
        }
      }
    }
    if (!cells.length) return null;
    return {
      tone: 'fire',
      cells,
      line: { from: pcPos, to: selectedPos, dashed: true },
      summary: `燃烧之手 15ft 锥形 · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 6. Thunderwave: exact 15ft forward cardinal cube (mirror of grid.forward_cube_cells)
  if (/雷鸣波/.test(text)) {
    let dirX = 0;
    let dirY = 0;
    if (/朝北/.test(text)) dirY = 1;
    else if (/朝南/.test(text)) dirY = -1;
    else if (/朝东/.test(text)) dirX = 1;
    else if (/朝西/.test(text)) dirX = -1;
    else {
      const dx = selectedPos[0] - pcPos[0];
      const dy = selectedPos[1] - pcPos[1];
      if (Math.abs(dy) >= Math.abs(dx) && dy !== 0) dirY = Math.sign(dy);
      else if (dx !== 0) dirX = Math.sign(dx);
    }
    if (dirX === 0 && dirY === 0) return null;
    const cells: [number, number][] = [];
    for (const depth of [1, 2, 3]) {
      for (const side of [-1, 0, 1]) {
        const cell: [number, number] = [
          pcPos[0] + dirX * depth - dirY * side,
          pcPos[1] + dirY * depth + dirX * side,
        ];
        if (visibleCells.has(posKey(cell[0], cell[1])) && hasClearRay(pcPos, cell, visibleCells, blockedEdges)) {
          cells.push(cell);
        }
      }
    }
    if (!cells.length) return null;
    return {
      tone: 'frost',
      cells,
      line: { from: pcPos, to: selectedPos, dashed: true },
      summary: `雷鸣波 15ft 立方 · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 7. Movement / Teleport / Summon repositioning
  if (/移动到|走到|战术转移|迷踪步|移动灵体武器|移动月华/.test(text)) {
    const isTeleport = /迷踪步/.test(text);
    const cells: [number, number][] = visibleCells.has(posKey(selectedPos[0], selectedPos[1]))
      ? [selectedPos]
      : [];
    return {
      tone: 'move',
      cells,
      line: { from: pcPos, to: selectedPos, dashed: true },
      targetCell: selectedPos,
      summary: `${isTeleport ? '迷踪步传送' : '移动引导'} · 目标 (${selectedPos[0]},${selectedPos[1]}) · ${distFt}ft`,
    };
  }

  // 8. Ranged single-target spells & bows / thrown weapons
  if (
    /灼热射线|魔法飞弹|火焰箭|魔能爆|曳光弹|圣火术|恶言相加|星辰微光|冷冻射线|魔杖飞弹|长弓|短弓|射击|投掷|掷出/.test(
      text,
    )
  ) {
    const cells: [number, number][] = visibleCells.has(posKey(selectedPos[0], selectedPos[1]))
      ? [selectedPos]
      : [];
    return {
      tone: /火焰|灼热/.test(text)
        ? 'fire'
        : /冷冻|星辰/.test(text)
          ? 'frost'
          : /圣火|曳光/.test(text)
            ? 'radiant'
            : 'ranged',
      cells,
      line: { from: pcPos, to: selectedPos, dashed: true },
      targetCell: selectedPos,
      summary: `${chip.label} · 目标 (${selectedPos[0]},${selectedPos[1]}) · ${distFt}ft`,
    };
  }

  // 9. Melee reach / cleave / shove / grapple preview (straight-line LoE, no corner wrap)
  if (/攻击|挥砍|推倒|推退|擒抱|迅击|副手|连击|徒手|橡棍|狼咬|噬咬/.test(text)) {
    const hasReach10 =
      /10ft|长柄刀/.test(text) ||
      Boolean(
        dnd?.actor.weapons?.some((w) => (w.reach_ft ?? 5) >= 10 && text.includes(w.name)),
      );
    const reachCells = hasReach10 ? 2 : 1;
    const reachFt = reachCells * cellFt;
    const cells: [number, number][] = [];
    for (let dx = -reachCells; dx <= reachCells; dx++) {
      for (let dy = -reachCells; dy <= reachCells; dy++) {
        if (dx === 0 && dy === 0) continue;
        const cell: [number, number] = [pcPos[0] + dx, pcPos[1] + dy];
        if (visibleCells.has(posKey(cell[0], cell[1])) && hasClearRay(pcPos, cell, visibleCells, blockedEdges)) {
          cells.push(cell);
        }
      }
    }
    return {
      tone: 'reach',
      cells,
      line: { from: pcPos, to: selectedPos, dashed: false },
      targetCell: selectedPos,
      summary: `近战触及 ${reachFt}ft · 可见范围 ${cells.length} 格`,
    };
  }

  return null;
}
