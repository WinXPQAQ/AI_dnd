import type { WorldView } from '../types';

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
 * Calculates remaining minutes until the active appointment deadline.
 * Returns null if the story is finished, has no appointment time, or lacks minute tracking.
 */
export function getRemainingMinutes(world: WorldView): number | null {
  if (world.finished || !world.appointment?.when) return null;
  if (typeof world.minute !== 'number' || Number.isNaN(world.minute)) return null;

  const deadlineMinutes = parseDeadlineMinutes(world.appointment.when);
  if (deadlineMinutes === null) return null;

  const isNextDay = /明日|次日|明天/.test(world.appointment.when);
  const adjustedDeadline = isNextDay ? deadlineMinutes + 24 * 60 : deadlineMinutes;
  return adjustedDeadline - world.minute;
}
