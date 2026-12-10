import type { CombatEnemy, CombatState } from '../types';

export interface CombatEstimate {
  playerDmg: number;
  enemyDmg: number;
  hitsToKill: number;
  estimatedLoss: number;
  willLose: boolean;
}

/**
 * Deterministic Magic-Tower (魔塔) combat forecast.
 * Matches backend/app/adventure_combat.py 100%:
 * - Player strikes first each round: damage = max(1, player.attack - enemy.defense)
 * - If enemy survives, enemy retaliates: damage = max(1, enemy.attack - player.defense)
 */
export function estimateCombatOutcome(combat: CombatState, enemy: CombatEnemy): CombatEstimate {
  const playerDmg = Math.max(1, combat.attack - enemy.defense);
  const enemyDmg = Math.max(1, enemy.attack - combat.defense);
  const hitsToKill = Math.max(0, Math.ceil(enemy.hp / playerDmg));
  const estimatedLoss = Math.max(0, hitsToKill - 1) * enemyDmg;
  const willLose = combat.hp <= 0 || estimatedLoss >= combat.hp;
  return {
    playerDmg,
    enemyDmg,
    hitsToKill,
    estimatedLoss,
    willLose,
  };
}
