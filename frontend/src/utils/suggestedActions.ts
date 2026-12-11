import type { SuggestedAction, WorldView } from '../types';
import { getActionMinutes } from './timePressure';

export function buildSuggestedActions(world: WorldView | null | undefined): SuggestedAction[] {
  if (!world || world.finished || world.probe || world.mode === 'open_trpg') return [];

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
