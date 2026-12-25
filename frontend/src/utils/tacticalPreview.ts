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
 * Build a set of blocked orthogonal borders strictly from already-revealed barriers.
 * Iron grates are pass-through for line-of-effect spells; solid walls and closed/locked doors block.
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

function isStepBlocked(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  blockedEdges: Set<string>,
): boolean {
  const dx = bx - ax;
  const dy = by - ay;
  if (Math.abs(dx) + Math.abs(dy) === 1) {
    return blockedEdges.has(edgeKey(ax, ay, bx, by));
  }
  if (Math.abs(dx) === 1 && Math.abs(dy) === 1) {
    // Diagonal cannot squeeze through two orthogonal walls forming a corner or solid barrier wall.
    const path1Blocked =
      blockedEdges.has(edgeKey(ax, ay, bx, ay)) || blockedEdges.has(edgeKey(bx, ay, bx, by));
    const path2Blocked =
      blockedEdges.has(edgeKey(ax, ay, ax, by)) || blockedEdges.has(edgeKey(ax, by, bx, by));
    return path1Blocked && path2Blocked;
  }
  return false;
}

/**
 * Strictly zero-leak BFS flood-fill over ONLY currently visible map.cells,
 * stopping cleanly at revealed walls and closed/locked doors.
 */
function collectVisibleAoECells(
  origin: [number, number],
  visibleCells: Map<string, [number, number]>,
  blockedEdges: Set<string>,
  predicate: (x: number, y: number) => boolean,
): [number, number][] {
  const startKey = posKey(origin[0], origin[1]);
  if (!visibleCells.has(startKey)) return [];
  const visited = new Set<string>([startKey]);
  const result: [number, number][] = [origin];
  const queue: [number, number][] = [origin];
  const dirs: [number, number][] = [
    [1, 0],
    [-1, 0],
    [0, 1],
    [0, -1],
    [1, 1],
    [1, -1],
    [-1, 1],
    [-1, -1],
  ];

  while (queue.length > 0) {
    const [cx, cy] = queue.shift()!;
    for (const [dx, dy] of dirs) {
      const nx = cx + dx;
      const ny = cy + dy;
      const nk = posKey(nx, ny);
      if (visited.has(nk)) continue;
      if (!visibleCells.has(nk)) continue;
      if (!predicate(nx, ny)) continue;
      if (isStepBlocked(cx, cy, nx, ny, blockedEdges)) continue;
      visited.add(nk);
      result.push([nx, ny]);
      queue.push([nx, ny]);
    }
  }
  return result;
}

interface AoESpec {
  match: RegExp;
  name: string;
  shape: 'sphere' | 'cube';
  radiusCells: number;
  sizeLabel: string;
  tone: PreviewTone;
}

const AOE_SPECS: AoESpec[] = [
  { match: /火球术/, name: '火球术', shape: 'sphere', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'fire' },
  { match: /沉默术/, name: '沉默术', shape: 'sphere', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'silence' },
  { match: /荆棘丛生/, name: '荆棘丛生', shape: 'sphere', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'nature' },
  { match: /云雾术/, name: '云雾术', shape: 'sphere', radiusCells: 4, sizeLabel: '20ft 球形', tone: 'fog' },
  { match: /催眠图纹/, name: '催眠图纹', shape: 'cube', radiusCells: 2, sizeLabel: '30ft 立方', tone: 'psychic' },
  { match: /蛛网术/, name: '蛛网术', shape: 'cube', radiusCells: 2, sizeLabel: '20ft 立方', tone: 'fog' },
  { match: /纠缠术/, name: '纠缠术', shape: 'cube', radiusCells: 2, sizeLabel: '20ft 方形', tone: 'nature' },
  { match: /妖火/, name: '妖火', shape: 'cube', radiusCells: 2, sizeLabel: '20ft 立方', tone: 'radiant' },
  { match: /粉碎音波/, name: '粉碎音波', shape: 'sphere', radiusCells: 2, sizeLabel: '10ft 球形', tone: 'frost' },
  { match: /大地之助/, name: '大地之助', shape: 'sphere', radiusCells: 2, sizeLabel: '10ft 球形', tone: 'nature' },
  { match: /油腻术/, name: '油腻术', shape: 'cube', radiusCells: 1, sizeLabel: '10ft 方形', tone: 'grease' },
  { match: /月华之光/, name: '月华之光', shape: 'sphere', radiusCells: 1, sizeLabel: '5ft 光柱', tone: 'frost' },
];

/**
 * Pure zero-leak tactical preview calculator.
 * Uses ONLY `map.cells` (currently visible squares) and `map.barriers` (revealed edges).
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

  // 1. Lightning Bolt: 100ft x 5ft 8-way straight line from pcPos toward selectedPos
  if (/闪电束/.test(text)) {
    const dx = selectedPos[0] - pcPos[0];
    const dy = selectedPos[1] - pcPos[1];
    if (dx === 0 && dy === 0) return null;
    const absX = Math.abs(dx);
    const absY = Math.abs(dy);
    let stepX = 0;
    let stepY = 0;
    if (absX > absY * 2) {
      stepX = Math.sign(dx);
    } else if (absY > absX * 2) {
      stepY = Math.sign(dy);
    } else {
      stepX = Math.sign(dx);
      stepY = Math.sign(dy);
    }
    const lineCells: [number, number][] = [];
    let cx = pcPos[0];
    let cy = pcPos[1];
    for (let i = 0; i < 20; i++) {
      const nx = cx + stepX;
      const ny = cy + stepY;
      if (isStepBlocked(cx, cy, nx, ny, blockedEdges)) break;
      if (!visibleCells.has(posKey(nx, ny))) break;
      lineCells.push([nx, ny]);
      cx = nx;
      cy = ny;
    }
    if (!lineCells.length) return null;
    return {
      tone: 'lightning',
      cells: lineCells,
      line: { from: pcPos, to: lineCells[lineCells.length - 1] },
      summary: `闪电束 100×5ft 直线 · 覆盖可见 ${lineCells.length} 格`,
    };
  }

  // 2. Spherical & Cubic AoE spells
  for (const spec of AOE_SPECS) {
    if (!spec.match.test(text)) continue;
    const [ox, oy] = selectedPos;
    const r = spec.radiusCells;
    const cells = collectVisibleAoECells(selectedPos, visibleCells, blockedEdges, (x, y) => {
      const ddx = x - ox;
      const ddy = y - oy;
      if (spec.shape === 'sphere') {
        return ddx * ddx + ddy * ddy <= r * r + 0.25;
      }
      return Math.max(Math.abs(ddx), Math.abs(ddy)) <= r;
    });
    if (!cells.length) return null;
    return {
      tone: spec.tone,
      cells,
      targetCell: selectedPos,
      summary: `${spec.name} ${spec.sizeLabel} · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 3. Burning Hands (15ft cone) / Thunderwave (15ft directional cube)
  if (/燃烧之手|雷鸣波/.test(text)) {
    const isCone = /燃烧之手/.test(text);
    const dx = selectedPos[0] - pcPos[0];
    const dy = selectedPos[1] - pcPos[1];
    const dirX = Math.abs(dx) >= Math.abs(dy) ? Math.sign(dx) : 0;
    const dirY = Math.abs(dy) > Math.abs(dx) ? Math.sign(dy) : 0;
    if (dirX === 0 && dirY === 0) return null;
    const cells = collectVisibleAoECells(pcPos, visibleCells, blockedEdges, (x, y) => {
      const rx = x - pcPos[0];
      const ry = y - pcPos[1];
      if (rx === 0 && ry === 0) return true;
      const forward = rx * dirX + ry * dirY;
      const lateral = Math.abs(rx * dirY - ry * dirX);
      if (forward < 1 || forward > 3) return false;
      return isCone ? lateral <= forward - 1 : lateral <= 1;
    }).filter(([x, y]) => !(x === pcPos[0] && y === pcPos[1]));
    if (!cells.length) return null;
    return {
      tone: isCone ? 'fire' : 'frost',
      cells,
      line: { from: pcPos, to: selectedPos, dashed: true },
      summary: `${isCone ? '燃烧之手 15ft 锥形' : '雷鸣波 15ft 立方'} · 覆盖可见 ${cells.length} 格`,
    };
  }

  // 4. Movement / Teleport / Summon repositioning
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

  // 5. Ranged single-target spells & bows / thrown weapons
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

  // 6. Melee reach / cleave / shove / grapple preview
  if (/攻击|挥砍|推倒|推退|擒抱|迅击|副手|连击|徒手|橡棍|狼咬|噬咬/.test(text)) {
    const hasReach10 =
      /10ft|长柄刀/.test(text) ||
      Boolean(
        dnd?.actor.weapons?.some(
          (w) => (w.reach_ft ?? 5) >= 10 && text.includes(w.name),
        ),
      );
    const reachCells = hasReach10 ? 2 : 1;
    const reachFt = reachCells * cellFt;
    const cells = collectVisibleAoECells(pcPos, visibleCells, blockedEdges, (x, y) => {
      return Math.max(Math.abs(x - pcPos[0]), Math.abs(y - pcPos[1])) <= reachCells;
    }).filter(([x, y]) => !(x === pcPos[0] && y === pcPos[1]));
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
