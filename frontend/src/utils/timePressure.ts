import type { ActionOption, WorldView } from '../types';

/**
 * Resolves server-provided action duration in minutes (`minutes` preferred, fallback `cost_minutes`).
 */
export function getActionMinutes(opt?: Pick<ActionOption, 'minutes' | 'cost_minutes'> | null): number | undefined {
  if (!opt) return undefined;
  if (typeof opt.minutes === 'number' && !Number.isNaN(opt.minutes)) return opt.minutes;
  if (typeof opt.cost_minutes === 'number' && !Number.isNaN(opt.cost_minutes)) return opt.cost_minutes;
  return undefined;
}

/**
 * Parses an appointment deadline string (e.g. "今日 02:10", "17:00", "06:00")
 * into minutes since midnight (0..1439). Returns null if no HH:MM time is present.
 */
export function parseDeadlineMinutes(when?: string | null): number | null {
  if (!when) return null;
  const match = when.match(/(\d{1,2})\s*[:：]\s*(\d{2})/);
  if (!match) return null;
  const hours = Number.parseInt(match[1], 10);
  const minutes = Number.parseInt(match[2], 10);
  if (
    Number.isNaN(hours) ||
    Number.isNaN(minutes) ||
    hours < 0 ||
    hours > 23 ||
    minutes < 0 ||
    minutes > 59
  ) {
    return null;
  }
  return hours * 60 + minutes;
}

/**
 * Returns remaining minutes until the active deadline.
 * Prefers authoritative `world.remaining_minutes` from backend; falls back to parsing `appointment.when`.
 */
export function getRemainingMinutes(world: WorldView): number | null {
  if (world.finished) return null;
  if (typeof world.remaining_minutes === 'number' && !Number.isNaN(world.remaining_minutes)) {
    return world.remaining_minutes;
  }
  if (!world.appointment?.when) return null;
  if (typeof world.minute !== 'number' || Number.isNaN(world.minute)) return null;

  const deadlineMinutes = parseDeadlineMinutes(world.appointment.when);
  if (deadlineMinutes === null) return null;

  const isNextDay = /明日|次日|明天/.test(world.appointment.when);
  const adjustedDeadline = isNextDay ? deadlineMinutes + 24 * 60 : deadlineMinutes;
  return adjustedDeadline - world.minute;
}

/**
 * Computes the rising mist veil height (0..18%) for 《灰炬驿路》 (`ember_road`),
 * scaling linearly from 02:40 (minute 160 -> 0%) to 06:00 (minute 360 -> 18%).
 */
export function getEmberFogHeightPercent(world?: WorldView | null): number {
  if (!world || typeof world.minute !== 'number' || Number.isNaN(world.minute)) return 0;
  const startMin = 160; // 02:40
  const endMin = 360; // 06:00
  const progress = Math.max(0, Math.min(1, (world.minute - startMin) / (endMin - startMin)));
  return Math.round(progress * 180) / 10; // 0..18%
}
