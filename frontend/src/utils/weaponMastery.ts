export type WeaponMasteryKey = 'cleave' | 'graze' | 'topple' | 'slow' | 'vex' | 'sap' | 'nick';

export interface WeaponMasteryMeta {
  key: WeaponMasteryKey;
  label: string;
  shortDesc: string;
  tone: 'cleave' | 'graze' | 'topple' | 'slow' | 'vex' | 'sap' | 'nick';
}

export const WEAPON_MASTERY_META: Record<WeaponMasteryKey, WeaponMasteryMeta> = {
  cleave: {
    key: 'cleave',
    label: '顺劈',
    shortDesc: '近战击中可免费横扫 5ft 内另一敌',
    tone: 'cleave',
  },
  graze: {
    key: 'graze',
    label: '擦伤',
    shortDesc: '攻击失手仍造成属性调整值伤害',
    tone: 'graze',
  },
  topple: {
    key: 'topple',
    label: '绊倒',
    shortDesc: '命中迫使目标体质豁免，失败倒地',
    tone: 'topple',
  },
  slow: {
    key: 'slow',
    label: '减速',
    shortDesc: '命中使目标移速 -10ft 至下回合始',
    tone: 'slow',
  },
  vex: {
    key: 'vex',
    label: '扰乱',
    shortDesc: '命中后下一次对该目标攻击享有优势',
    tone: 'vex',
  },
  sap: {
    key: 'sap',
    label: '削弱',
    shortDesc: '命中使目标下一次攻击检定受劣势',
    tone: 'sap',
  },
  nick: {
    key: 'nick',
    label: '迅击',
    shortDesc: '不占附赠动作追加一次轻型副手击',
    tone: 'nick',
  },
};

export function resolveWeaponMasteryMeta(
  mastery?: string | null,
  masteryLabel?: string | null,
): WeaponMasteryMeta | null {
  if (mastery) {
    const key = mastery.toLowerCase() as WeaponMasteryKey;
    if (key in WEAPON_MASTERY_META) {
      return WEAPON_MASTERY_META[key];
    }
  }
  if (masteryLabel) {
    for (const meta of Object.values(WEAPON_MASTERY_META)) {
      if (masteryLabel.includes(meta.label)) {
        return meta;
      }
    }
  }
  return null;
}
