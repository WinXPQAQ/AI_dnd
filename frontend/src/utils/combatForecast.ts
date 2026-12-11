import type { CombatEnemy, CombatState } from '../types';

export type CombatStanceLevel = 'advantage' | 'even' | 'perilous';

export interface CombatStance {
  level: CombatStanceLevel;
  label: '占上风' | '势均力敌' | '凶险';
  advice: string;
}

export interface CombatEstimate {
  playerDmg: number;
  enemyDmg: number;
  hitsToKill: number;
  estimatedLoss: number;
  willLose: boolean;
  stance: CombatStance;
}

/**
 * Deterministic combat forecast with an intuitive narrative stance tier.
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

  let stance: CombatStance;
  if (willLose) {
    stance = {
      level: 'perilous',
      label: '凶险',
      advice: '先寻绕路或提升实力',
    };
  } else if (estimatedLoss === 0 || estimatedLoss <= combat.hp * 0.25) {
    stance = {
      level: 'advantage',
      label: '占上风',
      advice: '稳妥出招即可压制',
    };
  } else {
    stance = {
      level: 'even',
      label: '势均力敌',
      advice: '会有一番缠斗损耗',
    };
  }

  return {
    playerDmg,
    enemyDmg,
    hitsToKill,
    estimatedLoss,
    willLose,
    stance,
  };
}
