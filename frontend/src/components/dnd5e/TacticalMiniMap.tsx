import { useMemo, useState } from 'react';
import { Crosshair, X, ZoomIn, ZoomOut } from 'lucide-react';
import type { Dnd5eView, DndTacticalMap, DndTacticalToken } from '../../types/dnd5e';
import {
  canOfferHex,
  canOfferHuntersMarkFree,
  canOfferHuntersMarkPaid,
  canOfferLongstrider,
  canOfferShieldOfFaith,
  explicitSlotZh,
  hasLegalShovePushCell,
  hasteRecoveryCommand,
  isGrateCell,
  lowestAvailableSlot,
  lowestAvailableSlotNoAutoWait,
  oilAt,
  tracksTurnEconomy,
} from '../../utils/suggestedActions';
import { computeZeroLeakPreview } from '../../utils/tacticalPreview';
import styles from './TacticalMiniMap.module.css';

interface TacticalMiniMapProps {
  map: DndTacticalMap;
  dnd?: Dnd5eView;
  busy?: boolean;
  oilName?: string;
  hasThievesTools?: boolean;
  hasHealingPotion?: boolean;
  hasGreaterHealingPotion?: boolean;
  onPrefillCommand?: (text: string) => void;
}

interface TileChip {
  label: string;
  command: string;
}

const CELL_SIZE = 28;
const PAD = 14;

function shortTokenText(label: string, kind: string): string {
  if (kind === 'pc') return '我';
  if (kind === 'ally') return '盟';
  if (kind === 'trap') return '陷';
  if (kind === 'summon') return label.includes('灵体') ? '灵' : '手';
  if (kind === 'hostile') {
    if (label.includes('祭司') || label.includes('狂信')) return '祭';
    if (label.includes('甲') && !label.includes('铠')) return '甲';
    if (label.includes('乙')) return '乙';
    if (label.includes('铠甲')) return '铠';
    if (label.includes('大地精')) return '大';
    if (label.includes('炉工')) return '工';
    if (label.includes('骸骨') || label.includes('骷髅')) return '骸';
    if (label.includes('僵尸') || label.includes('敲钟')) return '尸';
    return label.slice(0, 1) || '敌';
  }
  if (label.includes('火盆') || label.includes('炭盆')) return '火';
  if (label.includes('钥匙')) return '钥';
  if (label.includes('羊皮纸') || label.includes('密卷')) return '卷';
  if (label.includes('镇钟') || label.includes('钟铃')) return '铃';
  if (label.includes('符印') || label.includes('圣印')) return '印';
  if (label.includes('钟绳')) return '绳';
  if (label.includes('拉杆') || label.includes('机关')) return '机';
  if (label.includes('灯油') || label.includes('油壶')) return '油';
  if (label.includes('药水')) return '药';
  if (label.includes('魔杖')) return '杖';
  if (label.includes('长剑')) return '剑';
  if (label.includes('长弓')) return '弓';
  if (label.includes('手斧') || label.includes('巨斧')) return '斧';
  if (label.includes('匕首')) return '匕';
  if (label.includes('标枪')) return '枪';
  return label.slice(0, 1) || '物';
}

function chebyshevFt(a: [number, number], b: [number, number], cellFt: number): number {
  return Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])) * cellFt;
}

const SLOT_ZH: Record<number, string> = { 2: '二环', 3: '三环', 4: '四环', 5: '五环' };
const RESTORE_COND_ZH: Record<string, string> = {
  blinded: '目盲',
  deafened: '耳聋',
  paralyzed: '麻痹',
  poisoned: '中毒',
};

function upcastPrefix(slot: number | null, baseLevel = 1): string {
  if (slot !== null && slot > baseLevel) {
    return SLOT_ZH[slot] ?? `${slot}环`;
  }
  return '';
}

function barrierTargetCell(b: DndTacticalMap['barriers'][number]): [number, number] {
  const [bx, by] = b.pos;
  if (b.side === 'n') return [bx, by + 1];
  if (b.side === 's') return [bx, by - 1];
  if (b.side === 'e') return [bx + 1, by];
  return [bx - 1, by];
}

const DISPEL_NAMES = {
  web: '蛛网术',
  fog_cloud: '云雾术',
  moonbeam: '月华之光',
  spirit_guardians: '灵体守卫',
  silence: '沉默术',
  spike_growth: '荆棘丛生',
  grease: '油腻术',
  entangle: '纠缠术',
  spiritual_weapon: '灵体武器',
};

function buildTileActions(
  pos: [number, number],
  distFt: number,
  tokensAtCell: DndTacticalToken[],
  dnd: Dnd5eView | undefined,
  oil: string | boolean | undefined,
  hasThievesTools: boolean,
  hasHealingPotion: boolean,
  hasGreaterHealingPotion: boolean,
  barriersAtOrNear: DndTacticalMap['barriers'],
  map: DndTacticalMap,
  pcPos: [number, number],
  livingTokens: DndTacticalToken[],
): { title: string; chips: TileChip[]; note?: string } {
  const [x, y] = pos;
  const chips: TileChip[] = [];
  const hostile = tokensAtCell.find((t) => t.kind === 'hostile');
  const ally = tokensAtCell.find((t) => t.kind === 'ally' && !t.dead);
  const fallen = tokensAtCell.find((t) => t.kind === 'ally' && t.dead && t.can_revivify);
  const pc = tokensAtCell.find((t) => t.kind === 'pc');
  const objectsAtCell = tokensAtCell.filter((t) => t.kind === 'object');
  const obj = objectsAtCell[0];
  const trap = tokensAtCell.find((t) => t.kind === 'trap');

  const cantrips = dnd?.actor.cantrips ?? [];
  const prepared = dnd?.actor.prepared ?? [];
  const weapons = dnd?.actor.weapons ?? [];
  const features = dnd?.features ?? [];
  const slot1 = lowestAvailableSlot(dnd, 1);
  const slot2 = lowestAvailableSlot(dnd, 2);
  const slot3 = lowestAvailableSlot(dnd, 3);
  const p1 = upcastPrefix(slot1, 1);
  const p2 = upcastPrefix(slot2, 2);
  const p3 = upcastPrefix(slot3, 3);
  const inCombat = dnd?.mode === 'turn_based';
  const tracked = tracksTurnEconomy(dnd);
  const isDruid = dnd?.actor.class_name === '德鲁伊';
  const inWildShape = Boolean(dnd?.wild_shape_form);
  const isSilenced = Boolean(dnd?.silenced);
  const canAct = (!tracked && !isDruid) || Boolean(dnd?.economy.action);
  const canAnyMagicAct = !inWildShape && canAct;
  const canMagicAct = canAnyMagicAct && !isSilenced;
  const canDruidMagicAct = !inWildShape && !isSilenced && Boolean(dnd?.economy.action);
  const druidSlot1 = lowestAvailableSlotNoAutoWait(dnd, 1);
  const druidSlot2 = lowestAvailableSlotNoAutoWait(dnd, 2);
  const dp1 = upcastPrefix(druidSlot1, 1);
  const dp2 = upcastPrefix(druidSlot2, 2);
  const canMainAct = canAct || Boolean(dnd?.economy.extra_action);
  const canWeaponAct = canMainAct || Boolean(dnd?.economy.attack_action_remaining);
  const canBonusAct = !tracked || Boolean(dnd?.economy.bonus_action);
  // Exploration interactions use elapsed time even while initiative is paused.
  const canInteract = !inWildShape && (!inCombat || canMainAct);
  const cellInfo = map.cells.find((cell) => cell.pos[0] === x && cell.pos[1] === y);
  const cellFt = map.cell_ft || 5;
  const isGrappled = Boolean(dnd?.conditions.some((c) => c.id === 'grappled'));
  const grapplingTargetId = dnd?.grappling_target_id ?? null;
  const spiritualWeapon = (dnd?.summons ?? []).find(
    (s) => s.kind === 'spiritual_weapon' || s.name.includes('灵体武器'),
  );
  const canGreaseAtCell =
    cellInfo?.grease_ok !== undefined
      ? cellInfo.grease_ok
      : canMagicAct && prepared.some((s) => s.includes('油腻')) && slot1 !== null && distFt <= 60;

  const addWebActions = () => {
    if (cellInfo?.web_ok && slot2 !== null) {
      chips.push({ label: `施放${p2}蛛网术`, command: `在(${x},${y})施放${p2}蛛网术` });
    }
    if (!isSilenced && cellInfo?.web_ignitable) {
      chips.push({ label: '点燃蛛网', command: `用火焰箭点燃(${x},${y})的蛛网` });
    }
    if (cellInfo?.entangle_ok && (isDruid ? canDruidMagicAct && druidSlot1 !== null : slot1 !== null)) {
      const ep = isDruid ? dp1 : p1;
      chips.push({ label: `施放${ep}纠缠术`, command: `在(${x},${y})施放${ep}纠缠术` });
    }
    if (cellInfo?.fog_cloud_ok && (isDruid ? canDruidMagicAct && druidSlot1 !== null : slot1 !== null)) {
      const fp = isDruid ? dp1 : p1;
      chips.push({ label: `施放${fp}云雾术`, command: `在(${x},${y})施放${fp}云雾术` });
    }
    if (cellInfo?.faerie_fire_ok && slot1 !== null) {
      chips.push({ label: `施放${p1}妖火`, command: `在(${x},${y})施放${p1}妖火` });
    }
    if (cellInfo?.shatter_ok && slot2 !== null) {
      chips.push({ label: `施放${p2}粉碎音波`, command: `在(${x},${y})施放${p2}粉碎音波` });
    }
    if (cellInfo?.moonbeam_ok && canDruidMagicAct && druidSlot2 !== null) {
      chips.push({ label: `施放${dp2}月华之光`, command: `在(${x},${y})施放${dp2}月华之光` });
    }
    if (cellInfo?.moonbeam_move_ok && dnd?.moonbeam?.can_move) {
      chips.push({ label: '移动月华之光', command: `将月华之光移动到(${x},${y})` });
    }
  };
  const isAvailableWeapon = (w: { quantity?: number }) => w.quantity === undefined || w.quantity > 0;
  const thrownWeapons = weapons.filter(
    (w) => typeof w.thrown_range_ft === 'number' && isAvailableWeapon(w),
  );

  if (dnd && dnd.actor.hp <= 0) {
    if (pc) {
      if (dnd.can_recover_stable) {
        return {
          title: `${pc.label} (${x},${y}) · 昏迷已稳定`,
          chips: [{ label: '等待苏醒', command: '等待苏醒' }],
        };
      }
      if (dnd.can_advance_rescue) {
        return {
          title: `${pc.label} (${x},${y}) · 昏迷待救援`,
          chips: [{ label: '推进救援', command: '推进救援' }],
        };
      }
      return {
        title: `${pc.label} (${x},${y}) · 昏迷`,
        chips: [],
        note: '当前处于昏迷状态，无法采取常规行动',
      };
    }
    return {
      title: hostile
        ? `${hostile.label} (${x},${y}) · ${distFt}ft`
        : ally
          ? `${ally.label} (${x},${y}) · ${distFt}ft`
          : `坐标 (${x},${y}) · 距 ${distFt}ft`,
      chips: dnd.can_advance_rescue ? [{ label: '推进救援', command: '推进救援' }] : [],
      note: dnd.can_advance_rescue ? undefined : '你当前处于昏迷状态，无法采取行动',
    };
  }

  if (dnd?.haste_lethargy) {
    const command = hasteRecoveryCommand(dnd);
    return {
      title: '加速反噬 · 失能，速度为 0',
      chips: command ? [{ label: command, command }] : [],
      note: command ? undefined : '请在状态栏结束回合。',
    };
  }

  // Keep authorized spell targets accessible under creatures, loot and the normal tile chip cap.
  if (canMagicAct && slot3 !== null) {
    // A visible corpse can share its square with a living creature.
    if (fallen) {
      chips.push({ label: `${p3}回生术 · ${fallen.label}`, command: `对${fallen.label}施放${p3}回生术` });
    }
    if (pc?.can_haste) {
      chips.push({ label: `${p3}加速术 · 自身`, command: `给自己施放${p3}加速术` });
    }
    if (pc?.dispel_ok) {
      chips.push({ label: '对自己解除魔法', command: '对自己施放解除魔法' });
    }
    const effects = map.areas
      .filter((a) => a.dispel_ok && a.cells.some(([ax, ay]) => ax === x && ay === y))
      .map((a) => a.kind);
    for (const token of tokensAtCell) {
      if (token.kind === 'summon' && token.dispel_ok) effects.push('spiritual_weapon');
    }
    for (const [kind, name] of Object.entries(DISPEL_NAMES)) {
      // A coordinate plus spell name must identify exactly one visible effect.
      if (effects.filter((k) => k === kind).length !== 1) continue;
      chips.push({ label: `解除${name}`, command: `对(${x},${y})的${name}施放解除魔法` });
    }
    if (!pc && !ally && cellInfo?.fireball_ok) {
      chips.push({ label: `施放${p3}火球术`, command: `在(${x},${y})施放${p3}火球术` });
    }
    if (cellInfo?.lightning_bolt_ok && prepared.some((s) => s.includes('闪电束'))) {
      chips.push({ label: `朝(${x},${y})闪电束`, command: `朝(${x},${y})施放${p3}闪电束` });
    }
  }
  if (canAnyMagicAct && slot3 !== null && cellInfo?.hypnotic_pattern_ok && prepared.some((s) => s.includes('催眠图纹'))) {
    chips.push({ label: `施放${p3}催眠图纹`, command: `在(${x},${y})施放${p3}催眠图纹` });
  }
  const aidSlot = isDruid ? druidSlot2 : slot2;
  const aidP2 = isDruid ? dp2 : p2;
  const canAidMagic = isDruid ? canDruidMagicAct : canMagicAct;
  if (canMagicAct && slot2 !== null && cellInfo?.silence_ok && prepared.some((s) => s.includes('沉默术'))) {
    chips.push({ label: `施放${p2}沉默术`, command: `在(${x},${y})施放${p2}沉默术` });
  }
  if (canAidMagic && aidSlot !== null && cellInfo?.spike_growth_ok && prepared.some((s) => s.includes('荆棘丛生'))) {
    chips.push({ label: `施放${aidP2}荆棘丛生`, command: `在(${x},${y})施放${aidP2}荆棘丛生` });
  }
  if (pc && canAidMagic && aidSlot !== null && dnd?.can_aid) {
    if (dnd.can_aid_ally) {
      chips.push({ label: `${aidP2}援助术 · 全队`, command: `给全队施放${aidP2}援助术` });
    }
    chips.push({ label: `${aidP2}援助术 · 自身`, command: `给自己施放${aidP2}援助术` });
  }
  if (!pc && !ally && !hostile && cellInfo?.tactical_shift_ok && dnd?.can_tactical_shift) {
    chips.push({ label: `回气战术转移(${x},${y})`, command: `回气并战术转移到(${x},${y})` });
  }
  const spellCount = chips.length;

  if (hostile) {
    if (canAct && hostile.can_shake_awake) {
      chips.push({ label: `摇醒${hostile.label}`, command: `摇醒${hostile.label}` });
    }
    if (dnd?.economy.haste_action && distFt <= 5 && !inWildShape) {
      chips.push({ label: '加速动作攻击', command: `用加速动作攻击${hostile.label}` });
    }
    if (!inWildShape && dnd?.can_nick) {
      if (distFt <= 5) {
        chips.push({ label: '匕首迅击', command: `用匕首迅击${hostile.label}` });
      } else if (distFt <= 60) {
        chips.push({ label: '投掷匕首迅击', command: `投掷匕首迅击${hostile.label}` });
      }
    } else if (!inWildShape && dnd?.can_light_offhand && distFt <= 5) {
      for (const lw of weapons) {
        if (!lw.instance_id && lw.light && isAvailableWeapon(lw)) {
          chips.push({ label: `${lw.name}副手攻击`, command: `用${lw.name}副手攻击${hostile.label}` });
        }
      }
    }
    const usableWand = (dnd?.magic_items ?? []).find(
      (it) => it.wand && it.can_use_wand && (it.charges ?? 0) >= 1,
    );
    if (usableWand && distFt <= 120) {
      chips.push({
        label: '魔杖飞弹(1充)',
        command: `使用魔法飞弹魔杖消耗1充能攻击${hostile.label}`,
      });
    }
    const hpNote =
      typeof hostile.hp === 'number' && typeof hostile.max_hp === 'number'
        ? ` · HP ${hostile.hp}/${hostile.max_hp}`
        : '';
    const isMarked = dnd?.hunters_mark_target?.id === hostile.id;
    const isHexed = dnd?.hex_target?.id === hostile.id;
    const title = `${hostile.label} (${x},${y}) · ${distFt}ft${hpNote}${hostile.hypnotized ? ' · 催眠失能' : ''}${hostile.concentration ? ` · 专注:${hostile.concentration.spell_name}` : ''}${isMarked ? ' · 猎人印记' : ''}${isHexed ? ' · 脆弱诅咒' : ''}${hostile.vexed ? ' · 扰乱(优)' : ''}${hostile.sapped ? ' · 削弱(劣)' : ''}${hostile.weapon_slowed ? ' · 减速-10ft' : ''}${hostile.faerie_fire ? ' · 妖火显形' : ''}${hostile.starry_wisp_lit ? ' · 星辰微光' : ''}${hostile.ray_of_frost_slowed ? ' · 冻缓' : ''}${hostile.vicious_mockery_disadvantage ? ' · 恶言劣势' : ''}${hostile.helped ? ' · 已协助(优)' : ''}${hostile.prone ? ' · 倒地' : ''}${hostile.grappled ? ' · 受擒' : ''}${hostile.restrained ? ' · 束缚' : ''}`;

    if (cellInfo?.lands_aid_ok && dnd?.can_lands_aid) {
      const pcInSphere = (pcPos[0] - x) ** 2 + (pcPos[1] - y) ** 2 <= 4;
      const injured = Boolean(dnd && dnd.actor.hp < dnd.actor.max_hp);
      if (pcInSphere && injured) {
        chips.push({
          label: '大地之助(伤敌+自疗)',
          command: `在(${x},${y})施展大地之助攻击${hostile.label}并治疗自己`,
        });
      }
      const visibleAlly = livingTokens.find((t) => t.kind === 'ally' && !t.dead);
      const allyInjured = Boolean(
        visibleAlly && typeof visibleAlly.hp === 'number' && typeof visibleAlly.max_hp === 'number' && visibleAlly.hp < visibleAlly.max_hp,
      );
      if (cellInfo.lands_aid_ally_ok && visibleAlly && allyInjured) {
        chips.push({
          label: `大地之助(伤敌+疗${visibleAlly.label})`,
          command: `在(${x},${y})施展大地之助攻击${hostile.label}并治疗${visibleAlly.label}`,
        });
      }
      chips.push({
        label: '大地之助',
        command: `在(${x},${y})施展大地之助攻击${hostile.label}`,
      });
    }
    if (hostile.can_help) {
      chips.push({
        label: '协助干扰',
        command: `协助战友干扰${hostile.label}`,
      });
    }
    if (inWildShape && cellInfo?.moonbeam_move_ok && dnd?.moonbeam?.can_move) {
      chips.push({ label: '移动月华之光', command: `将月华之光移动到(${x},${y})` });
    }
    if (canMagicAct) {
      if (cantrips.some((s) => s.includes('恶言相加')) && (hostile.vicious_mockery_ok ?? distFt <= 60)) {
        chips.push({ label: '恶言相加', command: `对${hostile.label}施放恶言相加` });
      }
      if (cantrips.some((s) => s.includes('星辰微光') || s.includes('星光微曳')) && distFt <= 60) {
        chips.push({ label: '星辰微光', command: `对${hostile.label}施放星辰微光` });
      }
      if (cantrips.some((s) => s.includes('冷冻射线')) && distFt <= 60) {
        chips.push({ label: '冷冻射线', command: `对${hostile.label}施放冷冻射线` });
      }
      if (prepared.some((s) => s.includes('雷鸣波')) && canDruidMagicAct && druidSlot1 !== null && hostile.thunderwave_ok) {
        const dx = hostile.pos[0] - pcPos[0];
        const dy = hostile.pos[1] - pcPos[1];
        let dirZh: string | null = null;
        if (dy > 0 && dy <= 3 && Math.abs(dx) <= 1) dirZh = '北';
        else if (dy < 0 && dy >= -3 && Math.abs(dx) <= 1) dirZh = '南';
        else if (dx > 0 && dx <= 3 && Math.abs(dy) <= 1) dirZh = '东';
        else if (dx < 0 && dx >= -3 && Math.abs(dy) <= 1) dirZh = '西';
        if (dirZh) {
          chips.push({ label: `${dp1}雷鸣波`, command: `朝${dirZh}施放${dp1}雷鸣波` });
        }
      }
      if (prepared.some((s) => s.includes('解除魔法')) && hostile.dispel_ok && slot3 !== null) {
        chips.push({ label: `${p3}解除魔法`, command: `对${hostile.label}施放${p3}解除魔法` });
      }
      if (prepared.some((s) => s.includes('燃烧之手')) && slot1 !== null && hostile.burning_hands_ok) {
        chips.push({ label: `${p1}燃烧之手`, command: `朝${hostile.label}施放${p1}燃烧之手` });
        const slot1Strict = lowestAvailableSlotNoAutoWait(dnd, 1);
        if (dnd?.can_heighten_spell && dnd.economy.action && slot1Strict !== null) {
          const p1s = slot1Strict > 1 ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[slot1Strict] ?? `${slot1Strict}环`) : '';
          chips.push({
            label: `极效${p1s}燃烧之手`,
            command: `朝${hostile.label}施放极效${p1s}燃烧之手，指定${hostile.label}`,
          });
        }
      }
      if (cantrips.some((s) => s.includes('魔能爆')) && distFt <= 120) {
        chips.push({ label: '魔能爆', command: `对${hostile.label}施放魔能爆` });
        chips.push({ label: '斥力魔能爆', command: `用斥力魔能爆击退${hostile.label}` });
      }
      if (prepared.some((s) => s.includes('灼热射线')) && slot2 !== null && distFt <= 120) {
        chips.push({ label: `${p2}灼热射线`, command: `用${p2}灼热射线攻击${hostile.label}` });
      }
      if (prepared.some((s) => s.includes('曳光')) && slot1 !== null && distFt <= 120) {
        chips.push({ label: `${p1}曳光弹`, command: `用${p1}曳光弹攻击${hostile.label}` });
      }
      if (cantrips.some((s) => s.includes('圣火')) && distFt <= 60) {
        chips.push({ label: '圣火术', command: `用圣火术攻击${hostile.label}` });
      }
      if (prepared.some((s) => s.includes('魔法飞弹')) && slot1 !== null && distFt <= 120) {
        chips.push({ label: `${p1}魔法飞弹`, command: `用${p1}魔法飞弹攻击${hostile.label}` });
      }
      if (cantrips.some((s) => s.includes('火焰箭')) && distFt <= 120) {
        chips.push({ label: '火焰箭', command: `用火焰箭攻击${hostile.label}` });
      }
      addWebActions();
      if (canGreaseAtCell && slot1 !== null) {
        chips.push({ label: `${p1}油腻术脚下`, command: `在${hostile.label}脚下施放${p1}油腻术` });
      }
      const cd = features.find((f) => f.id === 'channel_divinity' && f.uses > 0);
      if (cd && dnd?.economy.action && dnd.actor.class_name !== '圣武士' && distFt <= 30 && /骸骨|骷髅|僵尸|敲钟|不死/.test(hostile.label)) {
        chips.push({ label: '驱散不死', command: `对${hostile.label}使用驱散不死生物` });
      }
    }
    if (canBonusAct) {
      if (spiritualWeapon) {
        const swReachable =
          hostile.spirit_attack_ok ??
          (!spiritualWeapon.pos || chebyshevFt(spiritualWeapon.pos, hostile.pos, cellFt) <= 25);
        if (swReachable) {
          chips.push({ label: '灵体武器攻击', command: `让灵体武器攻击${hostile.label}` });
        }
      } else if (!isSilenced && prepared.some((s) => s.includes('灵体武器')) && slot2 !== null && distFt <= 60) {
        chips.push({ label: `${p2}召唤灵体武器`, command: `对${hostile.label}施放${p2}灵体武器` });
      }
    }
    if (distFt <= 90) {
      if (dnd?.can_move_hunters_mark) {
        chips.push({ label: '转移猎人印记', command: `转移猎人印记至${hostile.label}` });
      } else if (canOfferHuntersMarkFree(dnd)) {
        chips.push({ label: '猎人印记(免费)', command: `对${hostile.label}施放猎人印记` });
      } else if (canOfferHuntersMarkPaid(dnd, slot1) && slot1 !== null) {
        const hmSlot = explicitSlotZh(slot1);
        chips.push({ label: `${hmSlot}猎人印记`, command: `消耗${hmSlot}对${hostile.label}施放猎人印记` });
      }
      if (dnd?.can_move_hex) {
        chips.push({ label: '转移脆弱诅咒', command: `转移脆弱诅咒至${hostile.label}` });
      } else if (canOfferHex(dnd, slot1)) {
        chips.push({ label: '脆弱诅咒', command: `对${hostile.label}施放脆弱诅咒` });
      }
    }
    if (canWeaponAct) {
      if (inWildShape && distFt <= 5) {
        const fid = dnd?.wild_shape_form?.form_id;
        if (fid === 'giant_wolf_spider') {
          chips.push({ label: '巨狼蛛噬咬', command: `用巨狼蛛噬咬攻击${hostile.label}` });
        } else {
          chips.push({ label: '狼咬', command: `用狼咬攻击${hostile.label}` });
        }
      } else if (!inWildShape) {
        const isMonk = dnd?.actor.class_name === '武僧';
        const melee =
          (isMonk
            ? weapons.find((w) => ['quarterstaff', 'shortsword'].includes(w.id) && isAvailableWeapon(w))
            : isDruid
              ? weapons.find((w) => ['quarterstaff', 'dagger'].includes(w.id) && isAvailableWeapon(w))
              : undefined) ??
          weapons.find(
            (w) =>
              ['greataxe', 'longsword', 'mace', 'shortsword', 'handaxe', 'javelin'].includes(w.id) &&
              isAvailableWeapon(w),
          ) ??
          (dnd?.actor.class_name === '吟游诗人'
            ? weapons.find((w) => w.id === 'dagger' && isAvailableWeapon(w))
            : weapons.find(isAvailableWeapon));
        const magicMelees = weapons.filter(
          (w) => w.magical && w.id !== 'longbow' && w.id !== 'shortbow' && isAvailableWeapon(w),
        );
        for (const mw of magicMelees) {
          const mwReach = mw.reach_ft ?? 5;
          if (distFt <= mwReach && mw.name !== melee?.name) {
            chips.push({ label: `${mw.name}攻击`, command: `用${mw.name}攻击${hostile.label}` });
          }
        }
        if (melee && distFt <= (melee.reach_ft ?? 5)) {
          if (isDruid && dnd?.shillelagh && melee.id === 'quarterstaff') {
            chips.push({ label: '橡棍术(力场)', command: `用橡棍术力场攻击${hostile.label}` });
            chips.push({ label: '橡棍术(钝击)', command: `用橡棍术钝击攻击${hostile.label}` });
          } else {
            chips.push({ label: `${melee.name}攻击`, command: `用${melee.name}攻击${hostile.label}` });
          }
          if (isMonk) {
            chips.push({ label: '徒手攻击', command: `徒手攻击${hostile.label}` });
          }
          if (dnd?.can_sacred_weapon && ['longsword', 'javelin', 'mace'].includes(melee.id)) {
            chips.push({ label: `圣化${melee.name}`, command: `圣化${melee.name}攻击${hostile.label}` });
          }
          if (dnd?.can_reckless && ['greataxe', 'handaxe', 'longsword', 'mace'].includes(melee.id)) {
            const recklessCmd =
              melee.id === 'greataxe'
                ? `鲁莽巨斧挥砍${hostile.label}`
                : `鲁莽${melee.name}攻击${hostile.label}`;
            chips.push({ label: `鲁莽${melee.name}`, command: recklessCmd });
          }
        }
        const glaive = weapons.find((w) => w.id === 'glaive' && !w.magical && isAvailableWeapon(w));
        if (glaive && distFt <= (glaive.reach_ft ?? 10) && melee?.id !== 'glaive') {
          chips.push({
            label: distFt > 5 ? `${glaive.name}攻击(${glaive.reach_ft ?? 10}ft)` : `${glaive.name}攻击`,
            command: `用${glaive.name}攻击${hostile.label}`,
          });
        }
        for (const extraMastered of weapons) {
          if (
            extraMastered.mastered &&
            !extraMastered.magical &&
            extraMastered.id !== melee?.id &&
            extraMastered.id !== 'glaive' &&
            extraMastered.id !== 'longbow' &&
            extraMastered.id !== 'shortbow' &&
            isAvailableWeapon(extraMastered) &&
            distFt <= (extraMastered.reach_ft ?? 5)
          ) {
            chips.push({
              label: `${extraMastered.name}攻击${extraMastered.mastery_name ? `(${extraMastered.mastery_name})` : ''}`,
              command: `用${extraMastered.name}攻击${hostile.label}`,
            });
          }
        }
        if (distFt <= 5) {
          if (!hostile.prone) {
            chips.push({ label: '推倒', command: `推倒${hostile.label}` });
          }
          if (hasLegalShovePushCell(map, pcPos, hostile.pos, livingTokens)) {
            chips.push({ label: '推退5ft', command: `把${hostile.label}推退` });
          }
          if (!grapplingTargetId && !hostile.grappled) {
            chips.push({ label: '擒抱', command: `擒抱${hostile.label}` });
          }
        }
        const magicBows = weapons.filter(
          (w) => w.magical && (w.id === 'longbow' || w.id === 'shortbow') && isAvailableWeapon(w),
        );
        for (const mb of magicBows) {
          chips.push({ label: `${mb.name}射击`, command: `用${mb.name}射击${hostile.label}` });
        }
        if (weapons.some((w) => w.id === 'longbow' && !w.magical)) {
          chips.push({ label: '长弓射击', command: `用长弓射击${hostile.label}` });
        } else if (weapons.some((w) => w.id === 'shortbow' && !w.magical)) {
          chips.push({ label: '短弓射击', command: `用短弓射击${hostile.label}` });
        }
        for (const tw of thrownWeapons) {
          const longRange = tw.thrown_long_range_ft ?? tw.thrown_range_ft! * 3;
          if (distFt <= longRange) {
            if (tw.id === 'handaxe') {
              chips.push({ label: '投掷手斧', command: `投掷手斧攻击${hostile.label}` });
              if (dnd?.can_reckless) {
                chips.push({ label: '鲁莽投掷手斧', command: `鲁莽投掷手斧攻击${hostile.label}` });
              }
            } else if (tw.id === 'dagger') {
              chips.push({ label: '掷出匕首', command: `向${hostile.label}掷出匕首` });
            } else {
              chips.push({ label: `投掷${tw.name}`, command: `投掷${tw.name}攻击${hostile.label}` });
            }
          }
        }
      }
    }
    if (
      !isSilenced &&
      dnd?.can_quicken_spell &&
      !dnd.economy.leveled_slot_used_this_turn &&
      !dnd.economy.quickened_used_this_turn
    ) {
      const slot1Strict = lowestAvailableSlotNoAutoWait(dnd, 1);
      if (prepared.some((s) => s.includes('燃烧之手')) && slot1Strict !== null && hostile.burning_hands_ok) {
        const p1s = slot1Strict > 1 ? ({ 2: '二环', 3: '三环', 4: '四环', 5: '五环' }[slot1Strict] ?? `${slot1Strict}环`) : '';
        chips.push({ label: `瞬发${p1s}燃烧之手`, command: `朝${hostile.label}瞬发${p1s}燃烧之手` });
      }
      if (cantrips.some((s) => s.includes('火焰箭')) && distFt <= 120) {
        chips.push({ label: '瞬发火焰箭', command: `瞬发火焰箭攻击${hostile.label}` });
      }
    }
    if (inCombat && distFt <= 5) {
      if (dnd?.can_martial_arts_bonus) {
        chips.push({ label: '附赠徒手打击', command: `附赠徒手打击${hostile.label}` });
      }
      if (dnd?.can_flurry_of_blows) {
        chips.push({ label: '疾风连击', command: `对${hostile.label}发动疾风连击` });
        if (dnd.actor.class_name === '武僧') {
          chips.push({ label: '连击·击倒', command: `疾风连击${hostile.label}并击倒` });
          chips.push({ label: '连击·推击15ft', command: `疾风连击${hostile.label}并推击` });
          chips.push({ label: '连击·扰乱', command: `疾风连击${hostile.label}并扰乱` });
        }
      }
    }
    if (distFt <= 5 && canInteract) {
      for (const item of objectsAtCell) {
        const isMech =
          item.id === 'portcullis_lever' || item.id === 'bell_rope' || /拉杆|钟绳|机关/.test(item.label);
        const isBrazier = item.object_kind === 'brazier' || /火盆|炭盆/.test(item.label);
        if (isBrazier) {
          if (item.light_ok) {
            chips.push({ label: `点燃${item.label}`, command: `点燃${item.label}` });
          } else if (item.extinguish_ok) {
            chips.push({ label: `熄灭${item.label}`, command: `熄灭${item.label}` });
          }
        } else if (!isMech) {
          chips.push({ label: `拿起${item.label}`, command: `拿起${item.label}` });
        }
      }
    }
    if (grapplingTargetId === hostile.id) {
      chips.push({ label: '松开擒抱', command: '松开擒抱' });
    }
    if (!chips.length) {
      if (dnd?.encounter_status === 'paused') {
        return { title, chips: [], note: '主动作已用完。恢复回合制并结束本回合后，可在下回合继续攻击。' };
      }
      return { title, chips: [], note: '本回合主动作已消耗，可先移动、使用附赠动作或结束回合' };
    }
    return { title, chips };
  }

  if (ally) {
    const allyDown = typeof ally.hp === 'number' && ally.hp <= 0;
    const allyInjured =
      typeof ally.hp === 'number' && typeof ally.max_hp === 'number' && ally.hp < ally.max_hp;
    const hpNote =
      typeof ally.hp === 'number' && typeof ally.max_hp === 'number'
        ? ` · HP ${ally.hp}/${ally.max_hp}${(ally.temp_hp ?? 0) > 0 ? `(+${ally.temp_hp})` : ''}`
        : '';
    const downNote = allyDown
      ? ally.stable
        ? ' · 濒死(已稳定)'
        : ' · 濒死未稳定'
      : '';
    const title = `战友 ${ally.label} (${x},${y}) · ${distFt}ft${hpNote}${downNote}${ally.bardic_inspiration ? ` · 激励d${ally.bardic_inspiration.die}` : ''}${ally.shield_of_faith ? ' · 虔诚护盾' : ''}${ally.longstrider ? ' · 大步奔行' : ''}${ally.prone ? ' · 倒地' : ''}`;

    if (ally.can_stabilize) {
      chips.push({ label: '稳定战友', command: '稳定战友' });
    }
    if (ally.can_grant_bardic_inspiration) {
      chips.push({ label: `给予诗人激励(d${dnd?.bardic_inspiration?.die ?? 6})`, command: `给${ally.label}诗人激励` });
    }
    if (ally.healing_word_slots && ally.healing_word_slots.length > 0) {
      const s = Math.min(...ally.healing_word_slots);
      const pref = upcastPrefix(s, 1);
      chips.push({
        label: `${pref}治疗真言`,
        command: `对${ally.label}施放${pref}治疗真言`,
      });
    }
    if (ally.cure_wounds_slots && ally.cure_wounds_slots.length > 0) {
      const s = Math.min(...ally.cure_wounds_slots);
      const pref = upcastPrefix(s, 1);
      chips.push({
        label: `${pref}疗伤术`,
        command: `对${ally.label}施放${pref}疗伤术`,
      });
    }
    if (typeof ally.lay_on_hands_max === 'number' && ally.lay_on_hands_max > 0) {
      chips.push({
        label: `圣手治疗(+${ally.lay_on_hands_max})`,
        command: `用圣手治疗为${ally.label}恢复${ally.lay_on_hands_max}点生命`,
      });
    }
    if (ally.can_lay_on_hands_cure) {
      chips.push({
        label: '圣手解毒',
        command: `用圣手治疗为${ally.label}解除中毒`,
      });
    }
    if (
      ally.lesser_restoration_slots &&
      ally.lesser_restoration_slots.length > 0 &&
      ally.restorable_conditions &&
      ally.restorable_conditions.length > 0
    ) {
      const s = Math.min(...ally.lesser_restoration_slots);
      const pref = upcastPrefix(s, 2);
      for (const cond of ally.restorable_conditions) {
        const zh = RESTORE_COND_ZH[cond] ?? cond;
        chips.push({
          label: `${pref}次级复原(${zh})`,
          command: `对${ally.label}施放${pref}次级复原术解除${zh}`,
        });
      }
    }
    if (ally.shield_of_faith_slots && ally.shield_of_faith_slots.length > 0) {
      const s = Math.min(...ally.shield_of_faith_slots);
      const pref = upcastPrefix(s, 1);
      chips.push({
        label: `${pref}虔诚护盾`,
        command: `对${ally.label}施放${pref}虔诚护盾`,
      });
    }
    if (ally.longstrider_slots && ally.longstrider_slots.length > 0) {
      const s = Math.min(...ally.longstrider_slots);
      const pref = upcastPrefix(s, 1);
      chips.push({
        label: `${pref}大步奔行`,
        command: `对${ally.label}施放${pref}大步奔行`,
      });
    }
    if (ally.longstrider_both_slots && ally.longstrider_both_slots.length > 0) {
      const s = Math.min(...ally.longstrider_both_slots);
      const pref = upcastPrefix(s, 1);
      chips.push({
        label: `${pref}双人大步奔行`,
        command: `用${pref || '二环'}对${ally.label}和自己施放大步奔行`,
      });
    }
    if (cellInfo?.lands_aid_ally_ok && dnd?.can_lands_aid && allyInjured) {
      chips.push({
        label: `大地之助疗${ally.label}`,
        command: `在(${x},${y})施展大地之助治疗${ally.label}`,
      });
    }
    if (canMagicAct && ally.dispel_ok && prepared.some((s) => s.includes('解除魔法')) && slot3 !== null) {
      chips.push({
        label: `${p3}解除魔法`,
        command: `对${ally.label}施放${p3}解除魔法`,
      });
    }
    if (canMagicAct && ally.can_haste && slot3 !== null) {
      chips.push({
        label: `${p3}加速术`,
        command: `对${ally.label}施放${p3}加速术`,
      });
    }
    if (canAidMagic && aidSlot !== null && dnd?.can_aid_ally) {
      chips.push({
        label: `${aidP2}援助术`,
        command: `给${ally.label}施放${aidP2}援助术`,
      });
    }
    if (canAct && ally.can_shake_awake) {
      chips.push({
        label: `摇醒${ally.label}`,
        command: `摇醒${ally.label}`,
      });
    }
    if (!inWildShape && !ally.dead && (allyInjured || allyDown) && distFt <= 5 && (!inCombat || canBonusAct)) {
      if (hasGreaterHealingPotion) {
        chips.push({
          label: `喂强效药水`,
          command: `给${ally.label}喂强效治疗药水`,
        });
      }
      if (hasHealingPotion) {
        chips.push({
          label: `喂治疗药水`,
          command: `给${ally.label}喂治疗药水`,
        });
      }
    }
    if (!chips.length) {
      return {
        title,
        chips: [],
        note: allyDown
          ? `战友「${ally.label}」正处于濒死昏迷状态，靠近至 5ft 可稳定或施放治疗援护。`
          : `战友「${ally.label}」正位于此格（可穿行但不可停留同格）。`,
      };
    }
    return { title, chips };
  }

  const isRogue = dnd?.actor.class_name === '游荡者';
  const isHidden = Boolean(dnd?.conditions.some((c) => c.id === 'hidden'));
  const hasVisibleHostile = (dnd?.tactical_map?.tokens ?? []).some(
    (t) => t.kind === 'hostile' && (typeof t.hp !== 'number' || t.hp > 0),
  );
  const canHideNow =
    dnd?.can_hide !== undefined
      ? dnd.can_hide
      : !isHidden && !hasVisibleHostile && dnd?.encounter_status !== 'ended';
  const lockedDoorHere = barriersAtOrNear.find(
    (b) => b.kind === 'door' && b.state === 'locked' && chebyshevFt(pos, barrierTargetCell(b), cellFt) <= 5,
  );
  const closedUnlockedDoorHere = barriersAtOrNear.find(
    (b) => b.kind === 'door' && b.state === 'closed' && chebyshevFt(pos, barrierTargetCell(b), cellFt) <= 5,
  );

  if (pc) {
    const injured = Boolean(dnd && dnd.actor.hp < dnd.actor.max_hp);
    if (dnd?.can_escape_web) {
      chips.push({ label: '挣脱蛛网', command: '挣脱蛛网' });
    }
    if (dnd?.can_escape_entangle) {
      chips.push({ label: '挣脱纠缠', command: '挣脱纠缠藤蔓' });
    }
    if (isGrappled && canMainAct && inCombat) {
      chips.push({ label: '挣脱擒抱', command: '挣脱擒抱' });
    }
    if (grapplingTargetId) {
      chips.push({ label: '松开擒抱', command: '松开擒抱' });
    }
    if (dnd?.can_steady_aim) {
      chips.push({ label: '稳瞄', command: '使用稳瞄' });
    }
    if (dnd?.can_rage) {
      chips.push({ label: '开启狂暴', command: '开启狂暴' });
    }
    if (dnd?.can_extend_rage) {
      chips.push({ label: '维持狂暴', command: '维持狂暴' });
    }
    if (dnd?.can_end_rage) {
      chips.push({ label: '结束狂暴', command: '结束狂暴' });
    }
    if (dnd?.can_wild_shape) {
      if (dnd.wild_shape_form?.form_id !== 'wolf') {
        chips.push({ label: '荒野形态·狼', command: '使用荒野形态化身为狼' });
      }
      if (dnd.wild_shape_form?.form_id !== 'giant_wolf_spider') {
        chips.push({ label: '荒野形态·巨狼蛛', command: '使用荒野形态化身为巨狼蛛' });
      }
    }
    if (dnd?.can_end_wild_shape && inWildShape) {
      chips.push({ label: '解除荒野形态', command: '解除荒野形态' });
    }
    if (dnd?.can_shillelagh && !inWildShape && !dnd?.shillelagh) {
      chips.push({ label: '橡棍术', command: '对木棍施放橡棍术' });
    }
    if (injured && dnd?.can_lands_aid && cellInfo?.lands_aid_ok) {
      chips.push({ label: '大地之助自疗', command: `在(${x},${y})施展大地之助治疗自己` });
    }
    if (dnd?.moonbeam) {
      chips.push({ label: '结束月华专注', command: '结束月华之光专注' });
    }
    if (dnd?.can_innate_sorcery) {
      chips.push({ label: '开启天生魔力', command: '开启天生魔力' });
    }
    if (dnd?.can_create_spell_slot_levels?.includes(1)) {
      chips.push({ label: '2术法点造1环位', command: '消耗2点术法点创造1环法术位' });
    }
    if (dnd?.can_create_spell_slot_levels?.includes(2)) {
      chips.push({ label: '3术法点造2环位', command: '消耗3点术法点创造2环法术位' });
    }
    if (dnd?.can_create_spell_slot_levels?.includes(3)) {
      chips.push({ label: '5术法点造3环位', command: '消耗5点术法点创造3环法术位' });
    }
    if (dnd?.can_convert_spell_slot_levels?.includes(1)) {
      chips.push({ label: '1环位转1术法点', command: '将1环法术位转为术法点' });
    }
    if (dnd?.can_convert_spell_slot_levels?.includes(2)) {
      chips.push({ label: '2环位转2术法点', command: '将2环法术位转为术法点' });
    }
    if (dnd?.can_convert_spell_slot_levels?.includes(3)) {
      chips.push({ label: '3环位转3术法点', command: '将3环法术位转为术法点' });
    }
    if (dnd?.can_font_of_inspiration_slots && dnd.can_font_of_inspiration_slots.length > 0) {
      const s = Math.min(...dnd.can_font_of_inspiration_slots);
      chips.push({ label: `灵感之源(${s}环回激励)`, command: `消耗${s}环法术位恢复诗人激励` });
    }
    if (dnd?.can_wild_resurgence_shape_slots && dnd.can_wild_resurgence_shape_slots.length > 0) {
      const s = Math.min(...dnd.can_wild_resurgence_shape_slots);
      chips.push({ label: `荒野复苏(${s}环换变形)`, command: `消耗${s}环法术位发动荒野复苏恢复荒野形态` });
    }
    if (dnd?.can_wild_resurgence_slot) {
      chips.push({ label: '荒野复苏(变形换1环)', command: '消耗荒野形态发动荒野复苏恢复1环法术位' });
    }
    if (inCombat) {
      if (dnd?.can_patient_defense) {
        chips.push({ label: '坚毅防御(撤离)', command: '坚毅防御撤离' });
      }
      if (dnd?.can_patient_defense_focus) {
        chips.push({ label: '坚毅防御(撤离+闪避)', command: '坚毅防御，消耗1点专注撤离并闪避' });
      }
      if (dnd?.can_step_of_the_wind) {
        chips.push({ label: '疾步如风(疾走)', command: '疾步如风疾走' });
      }
      if (dnd?.can_step_of_the_wind_focus) {
        chips.push({ label: '疾步如风(疾走+撤离)', command: '疾步如风，消耗1点专注疾走并撤离' });
      }
    }
    if (dnd?.can_lay_on_hands_cure) {
      chips.push({ label: '圣手解毒', command: '用圣手治疗解毒' });
    }
    if (dnd?.can_lay_on_hands_heal) {
      chips.push({ label: '圣手治疗', command: '圣手治疗' });
    }
    if (dnd?.can_end_sacred_weapon) {
      chips.push({ label: '结束圣化武器', command: '结束圣化武器' });
    }
    if (canOfferShieldOfFaith(dnd, slot1)) {
      chips.push({ label: `${p1}虔诚护盾`, command: `对自己施放${p1}虔诚护盾` });
    }
    if (!inWildShape && dnd?.can_lesser_restoration && (isDruid ? dnd.economy.bonus_action && druidSlot2 !== null : slot2 !== null)) {
      const lrp = isDruid ? dp2 : p2;
      chips.push({ label: `${lrp}次级复原术`, command: `对自己施放${lrp}次级复原术` });
    }
    if (!inWildShape && (isDruid ? canDruidMagicAct && druidSlot1 !== null && !dnd?.longstrider && prepared.some((s) => s.includes('大步奔行')) : canOfferLongstrider(dnd, slot1))) {
      const lsp = isDruid ? dp1 : p1;
      chips.push({ label: `${lsp}大步奔行`, command: `对自己施放${lsp}大步奔行` });
    }
    if (dnd?.can_ready && inCombat) {
      if (!isSilenced && cantrips.some((s) => s.includes('火焰箭'))) {
        chips.push({ label: '预备火焰箭', command: '预备火焰箭，有敌人现身就射击' });
      } else if (!isSilenced && cantrips.some((s) => s.includes('魔能爆'))) {
        chips.push({ label: '预备魔能爆', command: '预备魔能爆，有敌人现身就施放' });
      } else if (!isSilenced && cantrips.some((s) => s.includes('圣火'))) {
        chips.push({ label: '预备圣火术', command: '预备圣火术，有敌人现身就施放' });
      }
      const melee = weapons.find(
        (w) =>
          ['greataxe', 'longsword', 'shortsword', 'mace', 'quarterstaff', 'handaxe'].includes(w.id) &&
          isAvailableWeapon(w),
      );
      const bow = weapons.find((w) => w.id === 'longbow' || w.id === 'shortbow');
      if (melee) {
        chips.push({ label: `预备${melee.name}`, command: `预备${melee.name}攻击，有敌人靠近就挥砍` });
      }
      if (bow) {
        chips.push({ label: `预备${bow.name}`, command: `预备${bow.name}，有敌人现身就射击` });
      }
      for (const tw of thrownWeapons) {
        chips.push({ label: `预备投掷${tw.name}`, command: `预备${tw.name}，有敌人现身就投掷` });
      }
    }
    if (hasThievesTools && lockedDoorHere && canInteract) {
      const doorName = lockedDoorHere.name || '祭坛石门';
      chips.push({ label: '盗贼工具撬锁', command: `用盗贼工具撬开${doorName}` });
    }
    if (closedUnlockedDoorHere && canInteract) {
      const doorName = closedUnlockedDoorHere.name || '木门';
      chips.push({ label: `推开${doorName}`, command: `推开${doorName}` });
    }
    if (isRogue) {
      if (inCombat) {
        if (dnd?.economy.bonus_action) {
          if (canHideNow) {
            chips.push({ label: '附赠隐匿', command: '用附赠动作隐匿' });
          }
          chips.push({ label: '附赠撤离', command: '用附赠动作撤离' });
        } else if (canMainAct && canHideNow) {
          chips.push({ label: '隐匿', command: '隐匿' });
        }
      } else if (canHideNow && canMainAct) {
        chips.push({ label: '隐匿', command: '隐匿' });
      }
    }
    if (canMagicAct && prepared.some((s) => s.includes('祝福')) && slot1 !== null && !dnd?.concentration) {
      chips.push({ label: `${p1}祝福自身`, command: `对自己施放${p1}祝福术` });
    }
    if (!inWildShape && injured && (!inCombat || canBonusAct) && hasGreaterHealingPotion) {
      chips.push({ label: '喝强效药水', command: '喝下强效治疗药水' });
    }
    if (!inWildShape && injured && (!inCombat || canBonusAct) && hasHealingPotion) {
      chips.push({ label: '喝治疗药水', command: '喝下治疗药水' });
    }
    if (!inWildShape && !isSilenced && injured && prepared.some((s) => s.includes('治疗真言'))) {
      if (dnd?.actor.class_name === '吟游诗人' || isDruid) {
        const strictSlot1 = lowestAvailableSlotNoAutoWait(dnd, 1);
        if (dnd.economy.bonus_action && strictSlot1 !== null) {
          const bp1 = upcastPrefix(strictSlot1, 1);
          chips.push({ label: `${bp1}治疗真言`, command: `对自己施放${bp1}治疗真言` });
        }
      } else if (canBonusAct && slot1 !== null) {
        chips.push({ label: `${p1}治疗真言`, command: `对自己施放${p1}治疗真言` });
      }
    }
    if (injured && canMagicAct && prepared.some((s) => s.includes('疗伤')) && slot1 !== null) {
      chips.push({ label: `${p1}疗伤术`, command: `对自己施放${p1}疗伤术` });
    }
    if (injured && canBonusAct && features.some((f) => f.id === 'second_wind' && f.uses > 0)) {
      chips.push({ label: '回气自疗', command: '使用回气恢复生命值' });
    }
    if (features.some((f) => f.id === 'action_surge' && f.uses > 0) && !dnd?.economy.extra_action) {
      chips.push({ label: '动作如潮', command: '使用动作如潮' });
    }
    if (!obj) {
      if (!chips.length) {
        if (inCombat && canMainAct) {
          chips.push({ label: '闪避', command: '闪避' });
        } else if (inCombat && dnd?.economy.attack_action_remaining) {
          return { title: `${pc.label} (${x},${y}) · 当前位置`, chips, note: '还可攻击一次。选择敌人继续攻击，或先移动。' };
        } else {
          chips.push({ label: '环顾四周', command: '环顾四周' });
        }
      }
      return { title: `${pc.label} (${x},${y}) · 当前位置`, chips: chips.slice(0, 6 + spellCount) };
    }
    // Moving onto an item must keep both pickup and self actions available.
  }

  const grate = isGrateCell(barriersAtOrNear, x, y);
  const obscured = Boolean(cellInfo?.obscured);
  const canMoveHere = cellInfo?.reachable !== undefined ? cellInfo.reachable : !grate;
  // Moving Hex can spend the bonus without spending a slot. A fresh main
  // action prevents the exploration host from auto-waiting for the bonus.
  const mistyBonus = dnd?.economy.bonus_action || (!tracked && !dnd?.economy.action);
  const canTeleport = !isSilenced && !grate && !obscured && mistyBonus && slot2 !== null &&
    distFt <= 30 && prepared.some((s) => s.includes('迷踪步'));

  if (objectsAtCell.length > 0) {
    const objNames = objectsAtCell.map((item) => item.label).join('、');
    const label = pc ? `${pc.label} · ${objNames}` : objNames;
    const title = `${label} (${x},${y}) · ${distFt}ft`;
    const canUseMageHand = canAnyMagicAct && cantrips.some((s) => s.includes('法师之手')) &&
      (!isSilenced || dnd?.summons?.some((s) => s.kind === 'mage_hand'));
    const relicId = dnd?.objective?.relic_id;
    const watchLever = objectsAtCell.some((item) => item.id === 'gate_lever' || item.id === 'seal_lever');
    const unlocked = ['open_door', 'claim_relic', 'defeat_guardian'].includes(dnd?.objective?.kind ?? '');
    let sawMechanism = false;
    let sawBrazier: DndTacticalToken | null = null;
    let addedMove = false;
    for (const item of objectsAtCell) {
      const isBrazier = item.object_kind === 'brazier' || /火盆|炭盆|墓盆/.test(item.label);
      const isMechanism =
        item.id === 'portcullis_lever' || item.id === 'bell_rope' || /拉杆|钟绳|机关/.test(item.label);
      const isRelic =
        item.id === 'sealed_scroll' ||
        item.id === 'bronze_chime' ||
        item.id === 'frost_relic' ||
        item.id === 'ashen_crown' ||
        (Boolean(relicId) && item.id === relicId);
      if (isBrazier) {
        sawBrazier = item;
        if (item.light_ok) {
          chips.unshift({ label: `点燃${item.label}`, command: `点燃${item.label}` });
        }
        if (item.extinguish_ok) {
          chips.unshift({ label: `熄灭${item.label}`, command: `熄灭${item.label}` });
        }
        if (!isSilenced && item.fire_bolt_light_ok) {
          chips.push({ label: `火焰箭点燃${item.label}`, command: `用火焰箭点燃${item.label}` });
        }
        const canApproachBrazier = cellInfo?.reachable !== undefined ? cellInfo.reachable : !grate;
        if (distFt > 5 && canApproachBrazier && !addedMove) {
          chips.push({ label: `移动到(${x},${y})`, command: `移动到(${x},${y})` });
          addedMove = true;
        }
      } else if (isMechanism) {
        sawMechanism = true;
        if (item.id === 'gate_lever' || item.id === 'seal_lever') {
          if (unlocked) continue;
          if (distFt > 5 && canMoveHere && !addedMove) {
            chips.push({ label: `移动到(${x},${y})`, command: `移动到(${x},${y})` });
            addedMove = true;
          }
        }
        if (canUseMageHand && distFt <= 30) {
          const handVerb = item.label.includes('绳') ? '拉动' : '拨动';
          chips.push({ label: `法师之手${handVerb}`, command: `让法师之手${handVerb}${item.label}` });
        }
        if (distFt <= 5 && canInteract) {
          const pullVerb = item.label.includes('绳') ? '拉动' : '拨动';
          chips.unshift({ label: `${pullVerb}机关`, command: `${pullVerb}${item.label}` });
        } else if (distFt > 5 && canTeleport) {
          chips.push({ label: '迷踪步传送', command: `用迷踪步传送到(${x},${y})` });
        }
      } else if (distFt <= 5) {
        if (canInteract) {
          chips.unshift({ label: `拿起${item.label}`, command: `拿起${item.label}` });
        }
      } else {
        const canApproachObj = cellInfo?.reachable !== undefined ? cellInfo.reachable : !grate || isRelic;
        if (canApproachObj && !addedMove) {
          const move = isRelic ? `走到${item.label}旁` : `移动到(${x},${y})`;
          chips.push({ label: move, command: move });
          addedMove = true;
        }
        const canHandLift =
          item.hand_liftable !== undefined
            ? item.hand_liftable
            : canUseMageHand && distFt <= 30;
        if (canHandLift) {
          chips.push({
            label: objectsAtCell.length > 1 ? `法师之手取${item.label}` : '法师之手拾取',
            command: `让法师之手拿起${item.label}`,
          });
        }
      }
    }
    if (!chips.length) {
      if (sawBrazier) {
        return {
          title: `${title}${sawBrazier.lit ? ' · 已点燃' : ' · 已熄灭'}`,
          chips: [],
          note: sawBrazier.lit
            ? '火盆正在燃烧（明亮 10ft / 微光 15ft），靠近至 5ft 可熄灭'
            : '火盆已熄灭，靠近至 5ft 可用火绒盒点燃，或以火焰箭/燃烧之手引燃',
        };
      }
      if (watchLever) {
        const note = unlocked ? '祭坛霜铁门已解锁' : '靠近至 5ft，使用主动作拨动拉杆';
        return { title, chips: [], note };
      }
      if (sawMechanism) {
        return { title, chips: [], note: '被铁栅栏/钟栏阻隔，需借法师之手、传送或另寻钥匙/撬锁开门' };
      }
      return { title, chips: [], note: '当前无法直接交互或移动至此格，可调整站位或结束回合' };
    }
    const finalTitle = sawBrazier ? `${title}${sawBrazier.lit ? ' · 已点燃' : ' · 已熄灭'}` : title;
    // Keep the same six self actions available when standing on a pickup.
    return { title: finalTitle, chips: chips.slice(0, spellCount + objectsAtCell.length + (pc ? 6 : 3)) };
  }

  // Empty visible square (or discovered trap square)
  const title = trap
    ? `${trap.label}${trap.armed === false ? '（已解除）' : '（已武装）'} (${x},${y}) · ${distFt}ft`
    : `坐标 (${x},${y}) · 距 ${distFt}ft`;
  if (trap?.trap_disarm_ok) {
    chips.push({ label: '解除陷阱', command: `用盗贼工具解除${trap.label}` });
  }
  if (canMoveHere) chips.push({ label: `移动到(${x},${y})`, command: `移动到(${x},${y})` });
  addWebActions();
  if (canGreaseAtCell && slot1 !== null) {
    chips.push({ label: `施放${p1}油腻术`, command: `在(${x},${y})施放${p1}油腻术` });
  }
  if (canTeleport) {
    chips.push({ label: '迷踪步传送', command: `用迷踪步传送到(${x},${y})` });
  }
  if (!grate && !obscured && canBonusAct) {
    if (!isSilenced && !spiritualWeapon && prepared.some((s) => s.includes('灵体武器')) && slot2 !== null && distFt <= 60) {
      chips.push({ label: `${p2}召唤灵体武器`, command: `在(${x},${y})施放${p2}灵体武器` });
    } else if (
      spiritualWeapon?.pos &&
      (cellInfo?.spirit_move_ok ?? (chebyshevFt(spiritualWeapon.pos, [x, y], cellFt) <= 20)) &&
      (spiritualWeapon.pos[0] !== x || spiritualWeapon.pos[1] !== y)
    ) {
      chips.push({ label: '移动灵体武器', command: `让灵体武器移动到(${x},${y})` });
    }
  }
  // Older map callers supply only a starting-flask flag.
  const oilName = oil === true ? '随身灯油' : oil;
  if (!inWildShape && !grate && canMainAct && oilName && distFt <= 5 && !oilAt(map, x, y)) {
    chips.push({ label: '泼洒灯油', command: `把${oilName}泼在(${x},${y})` });
  }
  if (canAnyMagicAct && cantrips.some((s) => s.includes('次级幻象')) && distFt <= 30 && chips.length < 4) {
    chips.push({ label: '次级幻象', command: `用次级幻象在(${x},${y})制造一个木箱` });
  }
  if (grate && !chips.length) return { title, chips, note: '栅栏占据此格，无法在此落脚' };
  if (!canMoveHere && !chips.length) {
    return { title, chips, note: '当前路径受阻或剩余移动力不足，无法抵达此格' };
  }
  return { title, chips: chips.slice(0, 5 + spellCount) };
}

export function TacticalMiniMap({
  map,
  dnd,
  busy = false,
  oilName,
  hasThievesTools = false,
  hasHealingPotion = false,
  hasGreaterHealingPotion = false,
  onPrefillCommand,
}: TacticalMiniMapProps) {
  const [selectedPos, setSelectedPos] = useState<[number, number] | null>(null);
  const [previewChip, setPreviewChip] = useState<TileChip | null>(null);
  const [zoomed, setZoomed] = useState(false);

  const livingTokens = useMemo(
    () =>
      map.tokens.filter(
        (tok) =>
          tok.kind === 'pc' ||
          (tok.kind === 'ally' && !tok.dead) ||
          typeof tok.hp !== 'number' ||
          tok.hp > 0,
      ),
    [map.tokens],
  );
  const corpse = useMemo(
    () => map.tokens.find((tok) => tok.kind === 'ally' && tok.dead && tok.can_revivify),
    [map.tokens],
  );
  const drawableTokens = useMemo(
    () => (corpse ? [corpse, ...livingTokens] : livingTokens),
    [corpse, livingTokens],
  );
  const pcToken = livingTokens.find((t) => t.kind === 'pc');
  const activeTurnActorId = dnd?.initiative_order?.find((entry) => entry.active)?.id ?? null;
  const interactive = Boolean(onPrefillCommand && !busy);

  const visibleCellKeySet = useMemo(
    () =>
      new Set(
        (map.cells ?? [])
          .filter((c) => c.visibility !== 'seen')
          .map((c) => `${c.pos[0]},${c.pos[1]}`),
      ),
    [map.cells],
  );
  const activeSelected =
    onPrefillCommand && selectedPos && visibleCellKeySet.has(`${selectedPos[0]},${selectedPos[1]}`)
      ? selectedPos
      : null;

  const activePreview = useMemo(() => {
    if (!previewChip || !activeSelected || !pcToken) return null;
    return computeZeroLeakPreview(map, pcToken.pos, activeSelected, previewChip, dnd);
  }, [previewChip, activeSelected, pcToken, map, dnd]);

  if (!map.cells || map.cells.length === 0) return null;

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const c of map.cells) {
    const [x, y] = c.pos;
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }

  const cols = maxX - minX + 1;
  const rows = maxY - minY + 1;
  const width = cols * CELL_SIZE + PAD * 2;
  const height = rows * CELL_SIZE + PAD * 2;
  // Adaptively fill the canvas height for compact slices while preserving clean 1.25x zoom.
  const baseScale = height < 210 ? Math.min(1.55, 224 / height) : 1.25;
  const scaleFactor = zoomed ? Math.max(1.65, baseScale * 1.25) : baseScale;

  const toRect = (x: number, y: number) => ({
    rx: PAD + (x - minX) * CELL_SIZE,
    ry: PAD + (maxY - y) * CELL_SIZE,
  });

  const toCenter = (pos: [number, number]) => {
    const { rx, ry } = toRect(pos[0], pos[1]);
    return { cx: rx + CELL_SIZE / 2, cy: ry + CELL_SIZE / 2 };
  };

  const handleSelectCell = (pos: [number, number]) => {
    if (!interactive) return;
    setPreviewChip(null);
    setSelectedPos((prev) => (prev && prev[0] === pos[0] && prev[1] === pos[1] ? null : pos));
  };

  const selectedInfo =
    activeSelected && pcToken
      ? buildTileActions(
          activeSelected,
          chebyshevFt(pcToken.pos, activeSelected, map.cell_ft || 5),
          drawableTokens.filter(
            (t) => t.pos[0] === activeSelected[0] && t.pos[1] === activeSelected[1],
          ),
          dnd,
          oilName,
          hasThievesTools,
          hasHealingPotion,
          hasGreaterHealingPotion,
          map.barriers,
          map,
          pcToken.pos,
          livingTokens,
        )
      : null;

  const hasVexed = livingTokens.some((t) => t.vexed);
  const hasSapped = livingTokens.some((t) => t.sapped);
  const hasSlowed = livingTokens.some((t) => t.weapon_slowed || t.ray_of_frost_slowed);
  const hasSilenced = livingTokens.some((t) => t.silenced);
  const hasHypnotized = livingTokens.some((t) => t.hypnotized);
  const hasAid = livingTokens.some((t) => (t.aid_bonus ?? 0) > 0);
  const quickActors = livingTokens.filter((t) => t.kind === 'hostile' || t.kind === 'ally');

  return (
    <div
      className={styles.wrap}
      data-testid="dnd-tactical-map"
      aria-label={onPrefillCommand ? '2D 战术态势图（点击可见格快速填入指令）' : '2D 战术态势图'}
    >
      <div className={styles.workbench}>
        <div className={styles.mapCol}>
          <div className={styles.mapToolbar} data-testid="dnd-map-toolbar">
            <span className={styles.coordNote}>
              {pcToken ? `(${pcToken.pos[0]},${pcToken.pos[1]}) · ` : ''}
              可见 {map.cells.length} 格 · 1格={map.cell_ft}ft
            </span>
            <button
              type="button"
              className={styles.zoomBtn}
              onClick={() => setZoomed((z) => !z)}
              aria-label={zoomed ? '恢复默认地图缩放' : '放大战术地图'}
              title={zoomed ? '切换为 1× 适配视图' : '切换为 1.25× 放大视图'}
              data-testid="dnd-map-zoom-btn"
            >
              {zoomed ? <ZoomOut size={13} aria-hidden="true" /> : <ZoomIn size={13} aria-hidden="true" />}
              <span>{zoomed ? '1×' : '1.25×'}</span>
            </button>
          </div>

          <div className={styles.canvasFrame}>
            {activePreview && (
              <span
                className={`${styles.previewBadge} ${styles[`previewBadge_${activePreview.tone}`]}`}
                data-testid="dnd-map-preview-badge"
              >
                <Crosshair size={11} aria-hidden="true" />
                {activePreview.summary}
              </span>
            )}
            <div className={styles.canvasBox}>
              <svg
                className={`${styles.svg} ${zoomed ? styles.svgZoomed : ''}`}
                width={Math.round(width * scaleFactor)}
                height={Math.round(height * scaleFactor)}
                viewBox={`0 0 ${width} ${height}`}
                role="img"
                aria-label={`可见格 ${map.cells.length} 格，每格 ${map.cell_ft} 英尺`}
              >
          {/* Floor tiles */}
          {map.cells.map((cell) => {
            const [x, y] = cell.pos;
            const { rx, ry } = toRect(x, y);
            const isSeen = cell.visibility === 'seen';
            const isSelected = Boolean(
              activeSelected && activeSelected[0] === x && activeSelected[1] === y,
            );
            const distLabel = pcToken
              ? ` · ${chebyshevFt(pcToken.pos, [x, y], map.cell_ft || 5)}ft`
              : '';
            return (
              <g
                key={`c-${x}-${y}`}
                className={interactive && !isSeen ? styles.clickableTile : undefined}
                data-testid={`dnd-map-cell-${x}-${y}`}
                onClick={!isSeen ? () => handleSelectCell([x, y]) : undefined}
              >
                <rect
                  x={rx}
                  y={ry}
                  width={CELL_SIZE}
                  height={CELL_SIZE}
                  className={
                    isSeen
                      ? styles.cellSeen
                      : cell.light === 'dark'
                        ? styles.cellDark
                        : cell.light === 'dim'
                          ? styles.cellDim
                          : cell.light === 'bright'
                            ? styles.cellBright
                            : styles.cellVisible
                  }
                >
                  <title>{`(${x},${y})${distLabel}${cell.light === 'bright' ? ' · 明亮光照' : cell.light === 'dim' ? ' · 微光（视觉察觉劣势）' : cell.light === 'dark' ? ' · 黑暗（重度遮蔽）' : ''}${cell.terrain === 'ice' ? ' · 冰面（困难地形）' : cell.difficult ? ' · 困难地形' : ''}${cell.obscured ? ' · 重度遮蔽（浓雾）' : ''}${cell.cover_bonus ? ` · 掩护 +${cell.cover_bonus}` : ''}${cell.hazard === 'ember' ? ' · 炽热炉渣（1d4 火焰）' : ''}`}</title>
                </rect>
                {cell.difficult && (
                  <rect
                    x={rx + 2}
                    y={ry + 2}
                    width={CELL_SIZE - 4}
                    height={CELL_SIZE - 4}
                    rx={3}
                    className={cell.terrain === 'ice' ? styles.cellIce : styles.cellDifficult}
                  />
                )}
                {cell.hazard === 'ember' && (
                  <rect
                    x={rx + 2}
                    y={ry + 2}
                    width={CELL_SIZE - 4}
                    height={CELL_SIZE - 4}
                    rx={3}
                    className={styles.cellEmber}
                  />
                )}
                {cell.cover_bonus && cell.cover_bonus > 0 && (
                  <rect
                    x={rx + 3}
                    y={ry + 3}
                    width={CELL_SIZE - 6}
                    height={CELL_SIZE - 6}
                    rx={2}
                    className={styles.cellCover}
                  />
                )}
                {cell.obscured && (
                  <rect
                    x={rx + 2}
                    y={ry + 2}
                    width={CELL_SIZE - 4}
                    height={CELL_SIZE - 4}
                    rx={4}
                    className={styles.cellObscured}
                  />
                )}
                {isSelected && (
                  <rect
                    x={rx + 1.5}
                    y={ry + 1.5}
                    width={CELL_SIZE - 3}
                    height={CELL_SIZE - 3}
                    rx={3}
                    className={styles.cellSelected}
                  />
                )}
              </g>
            );
          })}

          {/* Area effects (grease / oil / burning_oil / web / burning_web) */}
          {map.areas.map((area, idx) =>
            area.cells.map(([x, y]) => {
              const { rx, ry } = toRect(x, y);
              const cls =
                area.kind === 'burning_oil'
                  ? styles.areaBurning
                  : area.kind === 'burning_web'
                    ? styles.areaBurningWeb
                    : area.kind === 'web'
                      ? styles.areaWeb
                      : area.kind === 'fog_cloud'
                        ? styles.areaFogCloud
                        : area.kind === 'entangle'
                          ? styles.areaEntangle
                          : area.kind === 'moonbeam'
                            ? styles.areaMoonbeam
                            : area.kind === 'spirit_guardians'
                              ? styles.areaSpiritGuardians
                              : area.kind === 'silence'
                                ? styles.areaSilence
                                : area.kind === 'spike_growth'
                                  ? styles.areaSpikeGrowth
                                  : area.kind === 'oil'
                                    ? styles.areaOil
                                    : styles.areaGrease;
              const areaName =
                area.kind === 'burning_oil'
                  ? '燃烧灯油'
                  : area.kind === 'burning_web'
                    ? '燃烧蛛网（回合始 2d4 火焰）'
                    : area.kind === 'web'
                      ? '蛛网术（困难地形·束缚·可燃）'
                      : area.kind === 'fog_cloud'
                        ? '云雾术（动态重度遮蔽·盲视可穿透）'
                        : area.kind === 'entangle'
                          ? '纠缠术（困难地形·力量豁免束缚·不可燃）'
                          : area.kind === 'moonbeam'
                            ? '月华之光（5ft 光柱·体质豁免 2d10 光耀）'
                            : area.kind === 'spirit_guardians'
                              ? `灵体守卫（15ft 散发·敌方移速减半·感知豁免 ${dnd?.spirit_guardians?.dice ?? '3d8'}）`
                              : area.kind === 'silence'
                                ? '沉默术（20ft 球形静默·耳聋·免雷鸣·禁V成分法术）'
                                : area.kind === 'spike_growth'
                                  ? '荆棘丛生（20ft 困难地形·每行进 5ft 受 2d4 穿刺伤）'
                                  : area.kind === 'oil'
                                    ? '地面灯油'
                                    : '油腻术（困难地形·不可燃）';
              return (
                <rect
                  key={`a-${idx}-${x}-${y}`}
                  x={rx + 2}
                  y={ry + 2}
                  width={CELL_SIZE - 4}
                  height={CELL_SIZE - 4}
                  rx={4}
                  className={`${cls} ${styles.areaOverlay}`}
                >
                  <title>
                    {areaName}
                    {typeof area.remaining_sec === 'number' ? ` · 余 ${area.remaining_sec}s` : ''}
                  </title>
                </rect>
              );
            }),
          )}

          {/* Zero-leak live AoE / Line / Reach / Move Preview Layer (strictly visible cells) */}
          {activePreview && (
            <g className={styles.previewLayer} data-testid="dnd-map-preview-layer">
              {activePreview.cells.map(([px, py]) => {
                const { rx, ry } = toRect(px, py);
                return (
                  <rect
                    key={`pv-${px}-${py}`}
                    x={rx + 1.5}
                    y={ry + 1.5}
                    width={CELL_SIZE - 3}
                    height={CELL_SIZE - 3}
                    rx={3.5}
                    className={`${styles.previewCell} ${styles[`preview_${activePreview.tone}`]}`}
                  />
                );
              })}
              {activePreview.line && (() => {
                const from = toCenter(activePreview.line.from);
                const to = toCenter(activePreview.line.to);
                return (
                  <line
                    x1={from.cx}
                    y1={from.cy}
                    x2={to.cx}
                    y2={to.cy}
                    className={`${styles.previewLine} ${styles[`previewLine_${activePreview.tone}`]} ${
                      activePreview.line.dashed ? styles.previewLineDashed : ''
                    }`}
                  />
                );
              })()}
              {activePreview.targetCell && (() => {
                const tc = toCenter(activePreview.targetCell);
                return (
                  <circle
                    cx={tc.cx}
                    cy={tc.cy}
                    r={11.5}
                    className={`${styles.previewReticle} ${styles[`previewLine_${activePreview.tone}`]}`}
                  />
                );
              })()}
            </g>
          )}

          {/* Barriers (walls / doors / grates strictly on visible sides) */}
          {map.barriers.map((b, idx) => {
            const [x, y] = b.pos;
            const { rx, ry } = toRect(x, y);
            let x1 = rx;
            let y1 = ry;
            let x2 = rx + CELL_SIZE;
            let y2 = ry;
            if (b.side === 's') {
              y1 = ry + CELL_SIZE;
              y2 = ry + CELL_SIZE;
            } else if (b.side === 'e') {
              x1 = rx + CELL_SIZE;
              x2 = rx + CELL_SIZE;
              y2 = ry + CELL_SIZE;
            } else if (b.side === 'w') {
              x2 = rx;
              y2 = ry + CELL_SIZE;
            }
            const cls =
              b.kind === 'grate'
                ? styles.barrierGrate
                : b.kind === 'door'
                  ? b.state === 'locked'
                    ? styles.barrierDoorLocked
                    : b.state === 'closed'
                      ? styles.barrierDoorClosed
                      : styles.barrierDoorOpen
                  : styles.barrierWall;
            const stateLabel =
              b.kind === 'grate'
                ? '铁栅栏（透视阻行）'
                : b.kind === 'door'
                  ? b.state === 'locked'
                    ? '上锁'
                    : b.state === 'closed'
                      ? '关闭'
                      : '开启'
                  : '石墙';
            return (
              <line
                key={`b-${idx}-${x}-${y}-${b.side}`}
                x1={x1}
                y1={y1}
                x2={x2}
                y2={y2}
                className={cls}
              >
                <title>{`${b.name || (b.kind === 'wall' ? '墙体' : b.kind)}（${stateLabel}）`}</title>
              </line>
            );
          })}

          {/* Tokens: traps & objects first, then summons, then living actors so PC/enemies sit cleanly on top */}
          {[...drawableTokens]
            .sort((a, b) => {
              const rank = (k: string) =>
                k === 'trap' ? 0 : k === 'object' ? 1 : k === 'summon' ? 2 : k === 'hostile' ? 3 : 4;
              return (a.dead ? 2 : rank(a.kind)) - (b.dead ? 2 : rank(b.kind));
            })
            .map((tok) => {
              const [x, y] = tok.pos;
              const { rx, ry } = toRect(x, y);
              const cx = rx + CELL_SIZE / 2;
              const cy = ry + CELL_SIZE / 2;
              const glyph = tok.dead ? '亡' : shortTokenText(tok.label, tok.kind);
              const isBrazierTok =
                tok.kind === 'object' && (tok.object_kind === 'brazier' || /火盆|炭盆/.test(tok.label));
              const tooltip = [
                `${tok.label} (${x},${y})`,
                typeof tok.hp === 'number' && typeof tok.max_hp === 'number' ? `HP ${tok.hp}/${tok.max_hp}` : '',
                tok.dead ? '已阵亡' : '',
                tok.hypnotized ? '催眠失能' : '',
                tok.silenced ? '沉默中' : '',
                (tok.aid_bonus ?? 0) > 0 ? `援助 +${tok.aid_bonus} 上限` : '',
                tok.vexed ? '扰乱（下击优势）' : '',
                tok.sapped ? '削弱（下击劣势）' : '',
                tok.weapon_slowed ? '武器减速（-10ft）' : '',
                tok.concentration ? `专注：${tok.concentration.spell_name}` : '',
                tok.bardic_inspiration ? `持有诗人激励 d${tok.bardic_inspiration.die}` : '',
                isBrazierTok ? (tok.lit ? '已点燃（明亮10ft/微光15ft）' : '已熄灭') : '',
                tok.prone ? '倒地' : '',
                tok.grappled ? '受擒' : '',
                tok.restrained ? '束缚' : '',
                dnd?.hunters_mark_target?.id === tok.id ? '猎人印记' : '',
                dnd?.hex_target?.id === tok.id ? '脆弱诅咒' : '',
                tok.faerie_fire ? '妖火显形（攻击优势）' : '',
                tok.starry_wisp_lit ? '星辰微光（微光·抑隐形）' : '',
                tok.ray_of_frost_slowed ? '冷冻减速（-10ft）' : '',
                tok.vicious_mockery_disadvantage ? '恶言相加（下击劣势）' : '',
                tok.kind === 'trap' ? (tok.armed === false ? '已解除' : '已武装') : '',
              ]
                .filter(Boolean)
                .join(' · ');

              if (tok.kind === 'trap') {
                return (
                  <g
                    key={`t-${tok.id}`}
                    className={interactive ? styles.clickableToken : undefined}
                    data-testid={`dnd-map-token-${tok.id}`}
                    onClick={() => handleSelectCell([x, y])}
                  >
                    <polygon
                      points={`${cx},${cy - 8} ${cx + 8},${cy} ${cx},${cy + 8} ${cx - 8},${cy}`}
                      className={tok.armed === false ? styles.tokTrapDisarmed : styles.tokTrap}
                    >
                      <title>{tooltip}</title>
                    </polygon>
                    <text x={cx} y={cy + 3.2} className={styles.tokText}>
                      {tok.armed === false ? '解' : glyph}
                    </text>
                  </g>
                );
              }

              if (tok.kind === 'object') {
                return (
                  <g
                    key={`t-${tok.id}`}
                    className={interactive ? styles.clickableToken : undefined}
                    data-testid={`dnd-map-token-${tok.id}`}
                    onClick={() => handleSelectCell([x, y])}
                  >
                    <rect
                      x={cx - 6}
                      y={cy - 6}
                      width={12}
                      height={12}
                      rx={isBrazierTok ? 3.5 : 2}
                      className={
                        isBrazierTok
                          ? tok.lit
                            ? styles.tokBrazierLit
                            : styles.tokBrazierUnlit
                          : styles.tokObject
                      }
                    >
                      <title>{tooltip}</title>
                    </rect>
                    <text
                      x={cx}
                      y={cy + 3.2}
                      className={isBrazierTok && !tok.lit ? styles.tokText : styles.tokTextDark}
                    >
                      {glyph}
                    </text>
                  </g>
                );
              }

              const circleClass =
                tok.kind === 'pc'
                  ? styles.tokPc
                  : tok.kind === 'hostile'
                    ? styles.tokHostile
                    : tok.kind === 'summon'
                      ? styles.tokSummon
                      : tok.kind === 'ally' && typeof tok.hp === 'number' && tok.hp <= 0
                        ? styles.tokAllyDown
                        : styles.tokAlly;

              const isLivingCreature =
                (tok.kind === 'pc' || tok.kind === 'hostile' || tok.kind === 'ally') &&
                !tok.dead;
              const showHpBar =
                isLivingCreature &&
                typeof tok.hp === 'number' &&
                typeof tok.max_hp === 'number' &&
                tok.max_hp > 0;
              const hpRatio = showHpBar ? Math.max(0, Math.min(1, tok.hp! / tok.max_hp!)) : 0;
              const hpBarClass =
                hpRatio <= 0.25
                  ? styles.tokHpCritical
                  : hpRatio <= 0.5
                    ? styles.tokHpWarn
                    : tok.kind === 'hostile'
                      ? styles.tokHpHostile
                      : styles.tokHpFriendly;
              const isActiveTurn = Boolean(activeTurnActorId && tok.id === activeTurnActorId && !tok.dead);
              const isSlowed = Boolean(tok.weapon_slowed || tok.ray_of_frost_slowed);
              const hasAidBonus = (tok.aid_bonus ?? 0) > 0;

              return (
                <g
                  key={`t-${tok.id}`}
                  className={interactive ? styles.clickableToken : undefined}
                  data-testid={`dnd-map-token-${tok.id}`}
                  onClick={() => handleSelectCell([x, y])}
                >
                  {isActiveTurn && (
                    <circle
                      cx={cx}
                      cy={cy}
                      r={12.8}
                      className={styles.activeTurnRing}
                      data-testid={`dnd-map-active-turn-${tok.id}`}
                    />
                  )}
                  <circle cx={cx} cy={cy} r={9.2} className={circleClass}>
                    <title>{tooltip}</title>
                  </circle>
                  {dnd?.hunters_mark_target?.id === tok.id && (
                    <circle cx={cx} cy={cy} r={11.5} className={styles.markedRing} />
                  )}
                  {dnd?.hex_target?.id === tok.id && (
                    <circle cx={cx} cy={cy} r={11.5} className={styles.hexRing} />
                  )}
                  {(tok.faerie_fire || tok.starry_wisp_lit) && (
                    <circle cx={cx} cy={cy} r={12.2} className={styles.faerieFireRing} />
                  )}
                  {tok.concentration && (
                    <circle cx={cx} cy={cy} r={11.9} className={styles.concRing} />
                  )}
                  {tok.bardic_inspiration && (
                    <circle cx={cx} cy={cy} r={11.9} className={styles.inspRing} />
                  )}
                  {tok.silenced && (
                    <circle cx={cx} cy={cy} r={11.2} className={styles.silencedRing}>
                      <title>沉默中（禁V/耳聋/免雷鸣）</title>
                    </circle>
                  )}
                  {tok.hypnotized && (
                    <circle cx={cx} cy={cy} r={12.1} className={styles.hypnotizedRing}>
                      <title>催眠失能</title>
                    </circle>
                  )}
                  <text x={cx} y={cy + 3.2} className={styles.tokText}>
                    {glyph}
                  </text>

                  {/* Micro HP Bar for living creatures */}
                  {showHpBar && (
                    <g className={styles.tokHpGroup} data-testid={`dnd-map-hpbar-${tok.id}`}>
                      <rect
                        x={cx - 10}
                        y={cy + 9.2}
                        width={20}
                        height={3}
                        rx={1.5}
                        className={styles.tokHpTrack}
                      />
                      <rect
                        x={cx - 10}
                        y={cy + 9.2}
                        width={Math.max(1.5, Math.round(20 * hpRatio * 10) / 10)}
                        height={3}
                        rx={1.5}
                        className={hpBarClass}
                      />
                    </g>
                  )}

                  {/* M27 Weapon Mastery & M26 Direct Micro-Badges */}
                  {tok.vexed && (
                    <polygon
                      points={`${cx + 8.5},${cy - 11.2} ${cx + 11.2},${cy - 8.5} ${cx + 8.5},${cy - 5.8} ${cx + 5.8},${cy - 8.5}`}
                      className={styles.badgeVex}
                    >
                      <title>扰乱（下一次攻击优势）</title>
                    </polygon>
                  )}
                  {tok.sapped && (
                    <circle cx={cx + 8.5} cy={cy + 5.2} r={3.1} className={styles.badgeSap}>
                      <title>削弱（下一次攻击劣势）</title>
                    </circle>
                  )}
                  {isSlowed && (
                    <circle cx={cx - 8.5} cy={cy + 5.2} r={3.1} className={styles.badgeSlow}>
                      <title>减速（移速 -10ft）</title>
                    </circle>
                  )}
                  {hasAidBonus && (
                    <g className={styles.badgeAid}>
                      <circle cx={cx - 8.5} cy={cy - 8.5} r={3.3} className={styles.badgeAidBg} />
                      <line x1={cx - 10.3} y1={cy - 8.5} x2={cx - 6.7} y2={cy - 8.5} className={styles.badgeAidCross} />
                      <line x1={cx - 8.5} y1={cy - 10.3} x2={cx - 8.5} y2={cy - 6.7} className={styles.badgeAidCross} />
                      <title>{`援助术 +${tok.aid_bonus} 生命上限`}</title>
                    </g>
                  )}
                  {tok.prone && (
                    <circle
                      cx={tok.vexed ? cx + 10.5 : cx + 8}
                      cy={tok.vexed ? cy - 2 : cy - 8}
                      r={3.2}
                      className={styles.proneDot}
                    >
                      <title>倒地（Prone）</title>
                    </circle>
                  )}
                </g>
              );
            })}
              </svg>
            </div>
          </div>
        </div>

        <aside className={styles.sideCol} aria-label="选格战术操作与图例">
          {selectedInfo && interactive && onPrefillCommand ? (
            <div className={styles.actionBar} data-testid="dnd-map-action-bar">
              <div className={styles.actionHead}>
                <span className={styles.actionTitle}>{selectedInfo.title}</span>
                <button
                  type="button"
                  className={styles.actionClose}
                  aria-label="收起选格操作"
                  onClick={() => {
                    setPreviewChip(null);
                    setSelectedPos(null);
                  }}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
              {selectedInfo.chips.length > 0 ? (
                <div className={styles.actionChips}>
                  {selectedInfo.chips.map((chip) => (
                    <button
                      key={chip.command}
                      type="button"
                      className={`${styles.actionChip} ${
                        previewChip?.command === chip.command ? styles.actionChipPreviewing : ''
                      }`}
                      data-testid="dnd-map-action-chip"
                      disabled={busy}
                      onMouseEnter={() => setPreviewChip(chip)}
                      onMouseLeave={() =>
                        setPreviewChip((cur) => (cur?.command === chip.command ? null : cur))
                      }
                      onFocus={() => setPreviewChip(chip)}
                      onBlur={() =>
                        setPreviewChip((cur) => (cur?.command === chip.command ? null : cur))
                      }
                      onClick={() => onPrefillCommand(chip.command)}
                      title={`填入输入框：${chip.command}`}
                    >
                      {chip.label}
                    </button>
                  ))}
                </div>
              ) : (
                selectedInfo.note && (
                  <div className={styles.actionNote} data-testid="dnd-map-action-note">
                    {selectedInfo.note}
                  </div>
                )
              )}
              <p className={styles.previewHint}>
                悬停或聚焦芯片可实时预览可见范围（严守视野零泄露）
              </p>
            </div>
          ) : (
            <div className={styles.idlePanel}>
              <p className={styles.idleHint}>
                {interactive
                  ? '点击左侧任意可见格或下方目标，查看移动、攻击与施法芯片，悬停可实时预览可见 AoE / 触及范围。'
                  : '当前展示主角视野内可见格网与实体分布。'}
              </p>
              {interactive && quickActors.length > 0 && (
                <div className={styles.quickTargetList}>
                  {quickActors.slice(0, 6).map((tok) => {
                    const dist = pcToken
                      ? chebyshevFt(pcToken.pos, tok.pos, map.cell_ft || 5)
                      : null;
                    return (
                      <button
                        key={tok.id}
                        type="button"
                        className={`${styles.quickTargetBtn} ${
                          tok.kind === 'hostile' ? styles.quickTargetHostile : styles.quickTargetAlly
                        }`}
                        onClick={() => handleSelectCell(tok.pos)}
                      >
                        <span>{tok.label}</span>
                        {typeof tok.hp === 'number' && typeof tok.max_hp === 'number' && (
                          <span className={styles.quickTargetMeta}>
                            {tok.hp}/{tok.max_hp}
                          </span>
                        )}
                        {dist !== null && <span className={styles.quickTargetMeta}>{dist}ft</span>}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          <div className={styles.metaBar}>
            <span className={styles.legend}>
              <i className={styles.legPc} />我
              {(livingTokens.some((t) => t.kind === 'ally') || Boolean(dnd?.companion)) && (
                <>
                  <i className={styles.legAlly} />盟
                </>
              )}
              <i className={styles.legHostile} />敌
              <i className={styles.legObj} />物
              <i className={styles.legGrease} />油腻
              {map.areas.some((a) => a.kind === 'web' || a.kind === 'burning_web') && (
                <>
                  <i className={styles.legWeb} />蛛网
                </>
              )}
              {map.areas.some((a) => a.kind === 'entangle') && (
                <>
                  <i className={styles.legEntangle} />藤蔓
                </>
              )}
              {map.areas.some((a) => a.kind === 'moonbeam') && (
                <>
                  <i className={styles.legMoonbeam} />月华
                </>
              )}
              {map.areas.some((a) => a.kind === 'spirit_guardians') && (
                <>
                  <i className={styles.legSpiritGuardians} />灵体守卫
                </>
              )}
              {livingTokens.some((t) => t.kind === 'trap') && (
                <>
                  <i className={styles.legTrap} />陷阱
                </>
              )}
              {map.cells.some((c) => Boolean(c.cover_bonus)) && (
                <>
                  <i className={styles.legCover} />掩体
                </>
              )}
              {map.cells.some((c) => c.hazard === 'ember') && (
                <>
                  <i className={styles.legEmber} />炉渣
                </>
              )}
              {map.cells.some((c) => c.terrain === 'ice') && (
                <>
                  <i className={styles.legIce} />冰面
                </>
              )}
              {livingTokens.some(
                (t) => t.kind === 'object' && (t.object_kind === 'brazier' || /火盆|炭盆|墓盆/.test(t.label)),
              ) && (
                <>
                  <i className={styles.legBrazier} />火盆
                </>
              )}
              {map.cells.some((c) => c.light === 'dim') && (
                <>
                  <i className={styles.legDim} />微光
                </>
              )}
              {map.cells.some((c) => c.light === 'dark') && (
                <>
                  <i className={styles.legDark} />黑暗
                </>
              )}
              {(map.cells.some((c) => c.obscured) || map.areas.some((a) => a.kind === 'fog_cloud')) && (
                <>
                  <i className={styles.legObscured} />浓雾
                </>
              )}
              {hasVexed && (
                <>
                  <i className={styles.legVex} />扰乱
                </>
              )}
              {hasSapped && (
                <>
                  <i className={styles.legSap} />削弱
                </>
              )}
              {hasSlowed && (
                <>
                  <i className={styles.legSlow} />减速
                </>
              )}
              {hasSilenced && (
                <>
                  <i className={styles.legSilence} />沉默
                </>
              )}
              {hasHypnotized && (
                <>
                  <i className={styles.legHypno} />催眠
                </>
              )}
              {hasAid && (
                <>
                  <i className={styles.legAid} />援助
                </>
              )}
              <i className={styles.legDoor} />锁门
            </span>
          </div>
        </aside>
      </div>
    </div>
  );
}
