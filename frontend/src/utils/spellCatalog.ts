export type SpellCostKind = 'action' | 'bonus' | 'reaction';

export interface SpellMeta {
  id: string;
  zh: string;
  level: 0 | 1 | 2 | 3;
  cost: SpellCostKind;
  concentration: boolean;
  rangeFt: number;
  rangeLabel: string;
  components: string;
  silencedSafe: boolean;
  /** Command template builder using optional upcast slot prefix (e.g., "二环" / "三环"). */
  buildPrefillCommand: (slotPrefix: string) => string;
}

const RAW_SPELLS: Omit<SpellMeta, 'silencedSafe' | 'rangeLabel'>[] = [
  // 0-level Cantrips (9)
  {
    id: 'eldritch_blast',
    zh: '魔能爆',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: () => '对目标施放魔能爆',
  },
  {
    id: 'fire_bolt',
    zh: '火焰箭',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: () => '用火焰箭攻击',
  },
  {
    id: 'mage_hand',
    zh: '法师之手',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 30,
    components: 'VS',
    buildPrefillCommand: () => '召唤法师之手',
  },
  {
    id: 'minor_illusion',
    zh: '次级幻象',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 30,
    components: 'SM',
    buildPrefillCommand: () => '用次级幻象制造声响或静物：',
  },
  {
    id: 'ray_of_frost',
    zh: '冷冻射线',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 60,
    components: 'VS',
    buildPrefillCommand: () => '对目标施放冷冻射线',
  },
  {
    id: 'sacred_flame',
    zh: '圣火术',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 60,
    components: 'VS',
    buildPrefillCommand: () => '用圣火术攻击',
  },
  {
    id: 'shillelagh',
    zh: '橡棍术',
    level: 0,
    cost: 'bonus',
    concentration: false,
    rangeFt: 0,
    components: 'VSM',
    buildPrefillCommand: () => '对木棍施放橡棍术',
  },
  {
    id: 'starry_wisp',
    zh: '星辰微光',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 60,
    components: 'VS',
    buildPrefillCommand: () => '对目标施放星辰微光',
  },
  {
    id: 'vicious_mockery',
    zh: '恶言相加',
    level: 0,
    cost: 'action',
    concentration: false,
    rangeFt: 60,
    components: 'V',
    buildPrefillCommand: () => '对目标施放恶言相加',
  },

  // 1st-level Spells (18)
  {
    id: 'bless',
    zh: '祝福术',
    level: 1,
    cost: 'action',
    concentration: true,
    rangeFt: 30,
    components: 'VSM',
    buildPrefillCommand: (p) => `对自己施放${p}祝福术`,
  },
  {
    id: 'burning_hands',
    zh: '燃烧之手',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 0,
    components: 'VS',
    buildPrefillCommand: (p) => `施放${p}燃烧之手朝`,
  },
  {
    id: 'cure_wounds',
    zh: '疗伤术',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 0,
    components: 'VS',
    buildPrefillCommand: (p) => `对自己施放${p}疗伤术`,
  },
  {
    id: 'divine_smite',
    zh: '至圣斩',
    level: 1,
    cost: 'bonus',
    concentration: false,
    rangeFt: 0,
    components: 'V',
    buildPrefillCommand: () => '近战命中后发动至圣斩',
  },
  {
    id: 'entangle',
    zh: '纠缠术',
    level: 1,
    cost: 'action',
    concentration: true,
    rangeFt: 90,
    components: 'VS',
    buildPrefillCommand: (p) => `施放${p}纠缠术在`,
  },
  {
    id: 'faerie_fire',
    zh: '妖火',
    level: 1,
    cost: 'action',
    concentration: true,
    rangeFt: 60,
    components: 'V',
    buildPrefillCommand: (p) => `施放${p}妖火在`,
  },
  {
    id: 'fog_cloud',
    zh: '云雾术',
    level: 1,
    cost: 'action',
    concentration: true,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: (p) => `施放${p}云雾术在`,
  },
  {
    id: 'grease',
    zh: '油腻术',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 60,
    components: 'VSM',
    buildPrefillCommand: (p) => `施放${p}油腻术在`,
  },
  {
    id: 'guiding_bolt',
    zh: '曳光弹',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: (p) => `用${p}曳光弹攻击`,
  },
  {
    id: 'healing_word',
    zh: '治疗真言',
    level: 1,
    cost: 'bonus',
    concentration: false,
    rangeFt: 60,
    components: 'V',
    buildPrefillCommand: (p) => `对自己施放${p}治疗真言`,
  },
  {
    id: 'hellish_rebuke',
    zh: '炼狱叱喝',
    level: 1,
    cost: 'reaction',
    concentration: false,
    rangeFt: 60,
    components: 'VS',
    buildPrefillCommand: () => '',
  },
  {
    id: 'hex',
    zh: '脆弱诅咒',
    level: 1,
    cost: 'bonus',
    concentration: true,
    rangeFt: 90,
    components: 'VSM',
    buildPrefillCommand: () => '对目标施放脆弱诅咒',
  },
  {
    id: 'hunters_mark',
    zh: '猎人印记',
    level: 1,
    cost: 'bonus',
    concentration: true,
    rangeFt: 90,
    components: 'V',
    buildPrefillCommand: () => '对目标施放猎人印记',
  },
  {
    id: 'longstrider',
    zh: '大步奔行',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 5,
    components: 'VSM',
    buildPrefillCommand: (p) => `给自己施放${p}大步奔行`,
  },
  {
    id: 'magic_missile',
    zh: '魔法飞弹',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: (p) => `用${p}魔法飞弹攻击`,
  },
  {
    id: 'shield',
    zh: '护盾术',
    level: 1,
    cost: 'reaction',
    concentration: false,
    rangeFt: 0,
    components: 'VS',
    buildPrefillCommand: () => '',
  },
  {
    id: 'shield_of_faith',
    zh: '虔诚护盾',
    level: 1,
    cost: 'bonus',
    concentration: true,
    rangeFt: 60,
    components: 'VSM',
    buildPrefillCommand: (p) => `对自己施放${p}虔诚护盾`,
  },
  {
    id: 'thunderwave',
    zh: '雷鸣波',
    level: 1,
    cost: 'action',
    concentration: false,
    rangeFt: 0,
    components: 'VS',
    buildPrefillCommand: (p) => `朝北施放${p}雷鸣波`,
  },

  // 2nd-level Spells (12)
  {
    id: 'aid',
    zh: '援助术',
    level: 2,
    cost: 'action',
    concentration: false,
    rangeFt: 30,
    components: 'VSM',
    buildPrefillCommand: (p) => `给自己施放${p}援助术`,
  },
  {
    id: 'hold_person',
    zh: '定身术',
    level: 2,
    cost: 'action',
    concentration: true,
    rangeFt: 60,
    components: 'VSM',
    buildPrefillCommand: (p) => `对目标施放${p}定身术`,
  },
  {
    id: 'lesser_restoration',
    zh: '次级复原术',
    level: 2,
    cost: 'bonus',
    concentration: false,
    rangeFt: 5,
    components: 'VS',
    buildPrefillCommand: (p) => `对自己施放${p}次级复原术`,
  },
  {
    id: 'misty_step',
    zh: '迷踪步',
    level: 2,
    cost: 'bonus',
    concentration: false,
    rangeFt: 30,
    components: 'V',
    buildPrefillCommand: () => '用迷踪步传送到',
  },
  {
    id: 'moonbeam',
    zh: '月华之光',
    level: 2,
    cost: 'action',
    concentration: true,
    rangeFt: 120,
    components: 'VSM',
    buildPrefillCommand: (p) => `施放${p}月华之光在`,
  },
  {
    id: 'scorching_ray',
    zh: '灼热射线',
    level: 2,
    cost: 'action',
    concentration: false,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: (p) => `用${p}灼热射线攻击`,
  },
  {
    id: 'shatter',
    zh: '粉碎音波',
    level: 2,
    cost: 'action',
    concentration: false,
    rangeFt: 60,
    components: 'VSM',
    buildPrefillCommand: (p) => `施放${p}粉碎音波在`,
  },
  {
    id: 'silence',
    zh: '沉默术',
    level: 2,
    cost: 'action',
    concentration: true,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: (p) => `施放${p}沉默术在`,
  },
  {
    id: 'spike_growth',
    zh: '荆棘丛生',
    level: 2,
    cost: 'action',
    concentration: true,
    rangeFt: 150,
    components: 'VSM',
    buildPrefillCommand: (p) => `施放${p}荆棘丛生在`,
  },
  {
    id: 'spiritual_weapon',
    zh: '灵体武器',
    level: 2,
    cost: 'bonus',
    concentration: true,
    rangeFt: 60,
    components: 'VS',
    buildPrefillCommand: (p) => `施放${p}灵体武器攻击`,
  },
  {
    id: 'suggestion',
    zh: '暗示术',
    level: 2,
    cost: 'action',
    concentration: true,
    rangeFt: 30,
    components: 'VM',
    buildPrefillCommand: (p) => `对目标施放${p}暗示术：`,
  },
  {
    id: 'web',
    zh: '蛛网术',
    level: 2,
    cost: 'action',
    concentration: true,
    rangeFt: 60,
    components: 'VSM',
    buildPrefillCommand: (p) => `施放${p}蛛网术在`,
  },

  // 3rd-level Spells (8)
  {
    id: 'counterspell',
    zh: '反制法术',
    level: 3,
    cost: 'reaction',
    concentration: false,
    rangeFt: 60,
    components: 'S',
    buildPrefillCommand: () => '',
  },
  {
    id: 'dispel_magic',
    zh: '解除魔法',
    level: 3,
    cost: 'action',
    concentration: false,
    rangeFt: 120,
    components: 'VS',
    buildPrefillCommand: () => '施放解除魔法解除',
  },
  {
    id: 'fireball',
    zh: '火球术',
    level: 3,
    cost: 'action',
    concentration: false,
    rangeFt: 150,
    components: 'VSM',
    buildPrefillCommand: () => '施放火球术在',
  },
  {
    id: 'haste',
    zh: '加速术',
    level: 3,
    cost: 'action',
    concentration: true,
    rangeFt: 30,
    components: 'VSM',
    buildPrefillCommand: () => '给自己施放加速术',
  },
  {
    id: 'hypnotic_pattern',
    zh: '催眠图纹',
    level: 3,
    cost: 'action',
    concentration: true,
    rangeFt: 120,
    components: 'SM',
    buildPrefillCommand: () => '施放催眠图纹在',
  },
  {
    id: 'lightning_bolt',
    zh: '闪电束',
    level: 3,
    cost: 'action',
    concentration: false,
    rangeFt: 0,
    components: 'VSM',
    buildPrefillCommand: () => '施放闪电束朝',
  },
  {
    id: 'revivify',
    zh: '回生术',
    level: 3,
    cost: 'action',
    concentration: false,
    rangeFt: 5,
    components: 'VSM',
    buildPrefillCommand: () => '施放回生术复活',
  },
  {
    id: 'spirit_guardians',
    zh: '灵体守卫',
    level: 3,
    cost: 'action',
    concentration: true,
    rangeFt: 0,
    components: 'VSM',
    buildPrefillCommand: () => '施放灵体守卫',
  },
];

function formatRange(rangeFt: number, id: string): string {
  if (id === 'burning_hands') return '15ft 锥';
  if (id === 'thunderwave') return '15ft 立方';
  if (id === 'lightning_bolt') return '100ft 线';
  if (id === 'spirit_guardians') return '15ft 随身';
  if (id === 'cure_wounds' || id === 'shillelagh' || id === 'divine_smite') return '触及';
  if (rangeFt === 0) return '自身';
  return `${rangeFt}ft`;
}

export const SPELL_CATALOG: SpellMeta[] = RAW_SPELLS.map((s) => ({
  ...s,
  silencedSafe: !s.components.includes('V'),
  rangeLabel: formatRange(s.rangeFt, s.id),
}));

const BY_ZH = new Map<string, SpellMeta>();
for (const entry of SPELL_CATALOG) {
  BY_ZH.set(entry.zh, entry);
  BY_ZH.set(entry.id, entry);
}

const ALIAS_ZH: Record<string, string> = {
  治愈真言: '治疗真言',
  星光微曳: '星辰微光',
};

export function lookupSpellMeta(rawName: string, fallbackLevel: 0 | 1 | 2 | 3 = 1): SpellMeta {
  const trimmed = rawName.trim();
  const normalized = ALIAS_ZH[trimmed] ?? trimmed;
  const exact = BY_ZH.get(normalized);
  if (exact) return exact;
  for (const entry of SPELL_CATALOG) {
    if (normalized.includes(entry.zh)) return entry;
  }
  return {
    id: normalized,
    zh: trimmed,
    level: fallbackLevel,
    cost: 'action',
    concentration: false,
    rangeFt: 30,
    rangeLabel: '30ft',
    components: 'VS',
    silencedSafe: false,
    buildPrefillCommand: (p) => `施放${p}${trimmed}`,
  };
}

export function spellCostLabel(cost: SpellCostKind): string {
  if (cost === 'bonus') return '附赠';
  if (cost === 'reaction') return '反应';
  return '动作';
}
