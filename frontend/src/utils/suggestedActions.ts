import type { SuggestedAction, WorldView } from '../types';
import { getActionMinutes } from './timePressure';

export function buildSuggestedActions(world: WorldView | null | undefined): SuggestedAction[] {
  if (!world || world.finished || world.probe || world.mode === 'open_trpg') return [];

  if (world.mode === 'dnd5e') {
    const dnd = world.dnd5e;
    if (!dnd || dnd.pending) return [];
    const features = dnd.features ?? [];
    const hasSecondWind = features.some((f) => f.id === 'second_wind' && f.uses > 0);
    const hasActionSurge = features.some((f) => f.id === 'action_surge' && f.uses > 0);
    const weapons = dnd.actor.weapons ?? [];
    const isCaster = Object.keys(dnd.spell_slots).length > 0 || (dnd.actor.cantrips?.length ?? 0) > 0;
    const primaryMelee = weapons.find((w) => w.id === 'longsword') ?? weapons[0];
    const hasLongbow = weapons.some((w) => w.id === 'longbow');
    const hasGrease = (dnd.actor.prepared ?? []).some((s) => s.includes('油腻')) && (dnd.spell_slots['1']?.current ?? 0) > 0;

    if (dnd.mode === 'turn_based') {
      const hostile = dnd.initiative_order.find((e) => e.faction === 'hostile' && (e.hp ?? 1) > 0);
      const chips: SuggestedAction[] = [];
      if (hostile) {
        if (isCaster) {
          chips.push(
            { label: `魔法飞弹 → ${hostile.name}`, text: `用魔法飞弹攻击${hostile.name}`, kind: 'item' },
            { label: `火焰箭 → ${hostile.name}`, text: `用火焰箭攻击${hostile.name}`, kind: 'item' },
          );
          if (hasGrease) {
            chips.push({ label: `油腻术 → ${hostile.name}脚下`, text: `在${hostile.name}脚下施放油腻术`, kind: 'item' });
          }
        } else {
          if (primaryMelee) {
            chips.push({
              label: `${primaryMelee.name} → ${hostile.name}`,
              text: `用${primaryMelee.name}攻击${hostile.name}`,
              kind: 'combat_attack',
            });
          }
          if (hasLongbow) {
            chips.push({
              label: `长弓射击 → ${hostile.name}`,
              text: `用长弓射击${hostile.name}`,
              kind: 'combat_attack',
            });
          }
        }
      }
      if (hasSecondWind && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: '回气自疗', text: '使用回气恢复生命值', kind: 'item' });
      }
      if (hasActionSurge && !dnd.economy.extra_action) {
        chips.push({ label: '动作如潮', text: '使用动作如潮', kind: 'upgrade' });
      }
      chips.push(
        { label: '向西移动 1 格', text: '向西移动1格', kind: 'move' },
        { label: '退出回合制', text: '退出回合制', kind: 'inspect' },
      );
      return chips.slice(0, 5);
    }

    const hand = dnd.summons.find((s) => s.name.includes('法师之手'));
    const hasOil = world.inventory.some((item) => item.name.includes('灯油'));
    const hasKey = world.inventory.some((item) => item.name.includes('铜钥匙'));
    const alcoveOpen = world.location.connections.some((c) => c.id === 'guard_alcove');
    const vaultOpen = world.location.connections.some((c) => c.id === 'altar_vault');
    const objId = dnd.objective?.id;
    const chips: SuggestedAction[] = [];

    if (objId === 'open_vault_door') {
      chips.push({ label: '推开祭坛石门', text: '推开祭坛石门', kind: 'move' });
    } else if (objId === 'claim_sealed_scroll') {
      if (world.location.id === 'altar_vault') {
        // Distance-aware scroll guidance: prompt approaching first if > 5ft away
        const tokens = dnd.tactical_map?.tokens ?? [];
        const pcTok = tokens.find((t) => t.kind === 'pc');
        const scrollTok = tokens.find((t) => t.id === 'sealed_scroll');
        const distFt =
          pcTok && scrollTok
            ? Math.max(Math.abs(pcTok.pos[0] - scrollTok.pos[0]), Math.abs(pcTok.pos[1] - scrollTok.pos[1])) * 5
            : 0;
        if (distFt > 5) {
          chips.push({ label: '走到封印羊皮纸旁', text: '走到封印羊皮纸旁', kind: 'move' });
        } else {
          chips.push({ label: '取走封印羊皮纸', text: '拿起封印羊皮纸', kind: 'item' });
        }
      } else if (vaultOpen) {
        chips.push({ label: '进入祭坛密室', text: '前往祭坛密室', kind: 'move' });
      }
    }

    if (isCaster) {
      if (!hand) {
        chips.push({ label: '法师之手推开偏室木门', text: '用法师之手推开偏室旧木门', kind: 'item' });
      } else if (hand.holding) {
        chips.push({
          label: `法师之手放下${hand.holding}`,
          text: `让法师之手把${hand.holding}放在我脚下`,
          kind: 'item',
        });
      } else {
        if (alcoveOpen && !hasKey) {
          chips.push({ label: '法师之手取铜钥匙', text: '让法师之手拿起铜钥匙', kind: 'item' });
        }
        chips.push({ label: '法师之手拨动铁栏拉杆', text: '让法师之手拨动铁栏后的拉杆机关', kind: 'item' });
      }
      if (hasGrease && world.npcs.length > 0) {
        chips.push({
          label: `油腻术 → ${world.npcs[0].name}脚下`,
          text: `在${world.npcs[0].name}脚下施放油腻术`,
          kind: 'item',
        });
      } else {
        chips.push({ label: '次级幻象造木箱', text: '用次级幻象在(4,4)制造一个木箱', kind: 'inspect' });
      }
    } else {
      if (world.npcs.length > 0 && primaryMelee) {
        chips.push({
          label: `${primaryMelee.name}攻击${world.npcs[0].name}`,
          text: `用${primaryMelee.name}攻击${world.npcs[0].name}`,
          kind: 'combat_attack',
        });
      }
      if (!alcoveOpen) {
        chips.push({ label: '推开偏室旧木门', text: '推开偏室旧木门', kind: 'move' });
      } else if (!hasKey) {
        chips.push({ label: '前往守卫偏室', text: '前往守卫偏室', kind: 'move' });
      } else if (objId === 'unlock_vault_door') {
        chips.push({ label: '铜钥匙解锁祭坛石门', text: '用铜钥匙解锁祭坛石门', kind: 'item' });
      }
      if (hasSecondWind && dnd.actor.hp < dnd.actor.max_hp) {
        chips.push({ label: '回气自疗', text: '使用回气恢复生命值', kind: 'item' });
      }
    }

    if (hasOil) {
      chips.push({ label: '泼洒灯油', text: '把随身灯油泼在(3,4)', kind: 'item' });
    }
    chips.push({
      label: dnd.encounter_status === 'paused' ? '恢复回合制' : '进入回合制',
      text: dnd.encounter_status === 'paused' ? '恢复回合制' : '进入回合制',
      kind: 'move',
    });
    return chips.slice(0, 5);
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
