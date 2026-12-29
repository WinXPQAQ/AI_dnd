import type { CharacterPresetInfo, CompanionPresetInfo, StoryInfo } from '../types';

/**
 * Blacklist of internal engineering / debug / rule-track jargon that must never
 * appear in player-facing UI copy.
 */
export const FORBIDDEN_DEV_JARGON_RE =
  /SRD\s*5\.2\.1|srd-5\.2\.1|垂直切片|试玩版|确定性推演|规则轨|开放跑团轨|通用世界轨|灰烬灯节轨|六种职业|全六职业|M28|Tier-[12]|多\s*Agent|实验室|CR\s*\d+/i;

export interface StoryPresentation {
  cleanTitle: string;
  moodTag: string;
  eyebrow: string;
  hook: string;
  difficultyLabel: string;
}

const STORY_PRESENTATION_MAP: Record<string, StoryPresentation> = {
  ruin_cellar_dnd5e: {
    cleanTitle: '遗迹地窖',
    moodTag: '暴雨夜 · 荒废修道院',
    eyebrow: '暗夜奇幻冒险 · 烛火与铁栏之后',
    hook: '暴雨夜你躲进荒废修道院的地窖避雨，潮湿石阶深处却传来窃笑与铁链拖曳声。两道鬼祟身影把守着铁栅后的密室——正面突入、巧用机括，还是另寻生路？',
    difficultyLabel: '经典起程',
  },
  sunken_belfry_dnd5e: {
    cleanTitle: '沉水钟楼',
    moodTag: '江雾夜 · 荒废古钟',
    eyebrow: '暗夜奇幻冒险 · 浓雾与沉钟残响',
    hook: '暴涨的江水漫过荒废钟楼的石阶，西侧浓雾沉沉压在浅水上。水面下藏着缓慢逼近的亡灵脚步，钟座密室紧锁的铁门后似乎仍回荡着百年前的钟声。',
    difficultyLabel: '迷雾探索',
  },
  ember_forge_dnd5e: {
    cleanTitle: '灰炉地库',
    moodTag: '余烬厅 · 矮人锻库',
    eyebrow: '暗夜奇幻冒险 · 锻砧与赤红火池',
    hook: '地下矮人锻厅的余烬尚未熄灭，滚烫炉渣映出披甲守卫的冷硬剪影。借锻砧遮挡锋芒、绕开灼热火槽，炉心秘库里的古老锻造秘藏就在火光尽头。',
    difficultyLabel: '热战突围',
  },
  frost_watch_dnd5e: {
    cleanTitle: '寒鸦哨塔',
    moodTag: '风雪夜 · 山巅孤塔',
    eyebrow: '暗夜奇幻冒险 · 冰面与暗影火盆',
    hook: '暴风雪封锁了荒岭孤塔，幽暗卫厅里只有几座半熄火盆在冰面上投出长影。塔顶传来阴冷的祷念——在火光彻底熄灭前，看清潜伏暗影中的寒鸦教徒。',
    difficultyLabel: '暗影夜袭',
  },
  ashen_crypt_dnd5e: {
    cleanTitle: '黯骨圣陵',
    moodTag: '深陵夜 · 古王墓室',
    eyebrow: '高阶奇幻冒险 · 幽火与圣陵死战',
    hook: '幽暗古陵的骨柱间弥漫着刺骨寒意，食尸鬼在残破石棺旁徘徊，主墓室深处更沉睡着执掌死灵之剑的圣陵领主。每前进一步，都是生死攸关的博弈。',
    difficultyLabel: '高危挑战',
  },
};

export interface ClassPresentation {
  roleLabel: string;
  oneLiner: string;
  flavorNote: string;
}

const CLASS_PRESENTATION_MAP: Record<string, ClassPresentation> = {
  wizard: {
    roleLabel: '奥术控场',
    oneLiner: '执掌法术与奇谋，以火光和幻影改写战局',
    flavorNote: '擅长在战局外围掌控局势，善用控场法术、精准奥术打击与灵巧戏法破解机关。',
  },
  fighter: {
    roleLabel: '重甲前锋',
    oneLiner: '铁甲长剑立于阵前，攻守沉稳一击制胜',
    flavorNote: '拥有扎实护甲与强劲爆发，既能顶住正面对撞，也能在关键回合连斩破局。',
  },
  cleric: {
    roleLabel: '圣光援护',
    oneLiner: '借圣焰驱散污秽，以祷言守护同伴生机',
    flavorNote: '身披重甲兼通神术，既能在危急时刻稳住防线与伤势，也能唤出圣光制裁亡灵。',
  },
  rogue: {
    roleLabel: '影刃机巧',
    oneLiner: '隐匿暗处寻找破绽，撬锁拆陷一击致命',
    flavorNote: '行动如风且精通机括，借掩体与队友牵制打出凌厉偷袭，是地牢潜行的多面手。',
  },
  barbarian: {
    roleLabel: '狂怒猛将',
    oneLiner: '燃起战血硬撼强敌，巨斧所至势不可挡',
    flavorNote: '体魄强悍、越战越勇，狂暴状态下能大幅削减刀剑创伤并以狂猛劈砍撕裂敌阵。',
  },
  paladin: {
    roleLabel: '圣誓骑士',
    oneLiner: '誓言之盾与圣炎斩击，绝境之中一步不退',
    flavorNote: '集重甲防卫、圣手疗伤与光耀重斩于一身，面对黑暗强敌时爆发力尤为惊人。',
  },
  ranger: {
    roleLabel: '荒野猎手',
    oneLiner: '百步穿杨锁定猎物，借藤蔓地利克敌制胜',
    flavorNote: '远程狙杀精准稳定，能用自然法术迟滞敌群并在复杂地形中游刃有余。',
  },
  warlock: {
    roleLabel: '幽暗契约',
    oneLiner: '借异界契约施展魔能，诅咒与斥力交织压制',
    flavorNote: '短暂喘息即可重蓄法力，善用连发魔能光束击退强敌，以诡谲诅咒左右战况。',
  },
  monk: {
    roleLabel: '疾风武者',
    oneLiner: '步法如电拳影连环，卸劲反制化险为夷',
    flavorNote: '机动性冠绝全队，能以疾风连击扰乱敌阵，甚至徒手拨挡来袭锋刃并顺势反击。',
  },
  sorcerer: {
    roleLabel: '龙脉炽焰',
    oneLiner: '天生魔血奔涌不息，瞬发奇术倾泻烈焰',
    flavorNote: '能以血脉魔力强行扭转施法节奏，在瞬息之间倾斜灼热火浪摧毁密集防线。',
  },
  bard: {
    roleLabel: '巧舌乐师',
    oneLiner: '琴音妙语扰乱敌心，激励同伴化解危机',
    flavorNote: '进退自如的战术枢纽，既能以毒舌嘲弄打断敌人要害一击，又能随时出声急救。',
  },
  druid: {
    roleLabel: '自然化身',
    oneLiner: '唤月华寒霜塑战局，化身荒野灵兽突袭',
    flavorNote: '能自由切换荒野兽形与自然法术，兼具前排承伤、控场压制与团队续航。',
  },
};

export interface CompanionPresentation {
  oneLiner: string;
  flavorNote: string;
}

const COMPANION_PRESENTATION_MAP: Record<string, CompanionPresentation> = {
  fighter: {
    oneLiner: '沉稳持盾的铁卫，总在危急时刻替你挡下锋刃',
    flavorNote: '擅长前排扛线、替队友创造夹击良机，并在你倒地时第一时间近身护持。',
  },
  cleric: {
    oneLiner: '温润果决的随行牧师，以圣光与药理护全队周全',
    flavorNote: '时刻关注伤势与异常状态，既能远程圣火牵制，也能第一时间把倒下的同伴拉回战线。',
  },
  rogue: {
    oneLiner: '眼毒手快的暗影斥候，专挑敌阵破绽补上致命一刀',
    flavorNote: '擅长配合你的牵制打出高频偷袭，亦能灵活绕后骚扰敌方施法者。',
  },
  bard: {
    oneLiner: '口舌犀利的游吟乐师，关键时刻总能用曲调救场',
    flavorNote: '远程压制敌方节奏，用附赠真言及时稳住血线，并赋予全队鼓舞增益。',
  },
};

/**
 * Filter stories for the unified flagship entry: prefer D&D 5e modules when present.
 */
export function filterFlagshipStories(stories: StoryInfo[]): StoryInfo[] {
  const dndStories = stories.filter((s) => s.engine === 'dnd5e');
  return dndStories.length > 0 ? dndStories : stories;
}

/**
 * Strip internal version/mode/tier suffixes from story titles.
 */
export function cleanStoryTitle(rawTitle: string, storyId?: string): string {
  if (storyId && STORY_PRESENTATION_MAP[storyId]) {
    return STORY_PRESENTATION_MAP[storyId].cleanTitle;
  }
  const byKnownPrefix = Object.values(STORY_PRESENTATION_MAP).find((item) =>
    rawTitle.startsWith(item.cleanTitle),
  );
  if (byKnownPrefix) {
    return byKnownPrefix.cleanTitle;
  }
  return rawTitle
    .replace(/\s*[·|]\s*D&D\s*5e.*$/i, '')
    .replace(/\s*Tier-[12]\s*/gi, ' ')
    .replace(/\s*(试玩版|垂直切片|模组)\s*$/g, '')
    .replace(FORBIDDEN_DEV_JARGON_RE, '')
    .replace(/\s{2,}/g, ' ')
    .trim() || rawTitle;
}

/**
 * Strip legacy dev/mode labels from persisted archive display names while
 * keeping story title, party info, and timestamps intact.
 */
export function cleanArchiveName(rawName: string): string {
  const cleaned = rawName
    .replace(/\s*[·|]\s*D&D\s*5e(?:\s*Tier-[12])?(?:\s*(?:试玩版|垂直切片|模组))?/gi, '')
    .replace(new RegExp(FORBIDDEN_DEV_JARGON_RE.source, 'gi'), '')
    .replace(/\s*·\s*·\s*/g, ' · ')
    .replace(/^\s*·\s*|\s*·\s*$/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
  return cleaned || '冒险存档';
}

/**
 * Resolve player-facing presentation copy for a story.
 * Uses backend summary when it is clean of dev jargon; otherwise falls back to
 * curated dark-fantasy hooks.
 */
export function getStoryPresentation(story?: StoryInfo | null): StoryPresentation {
  if (!story) {
    return {
      cleanTitle: '暗夜冒险剧场',
      moodTag: '烛火奇幻',
      eyebrow: '暗夜奇幻跑团',
      hook: '翻开冒险手记，在烛火摇曳的幽暗石厅中写下你的每一步抉择。',
      difficultyLabel: '冒险启程',
    };
  }
  const preset = STORY_PRESENTATION_MAP[story.id];
  const backendSummaryClean =
    Boolean(story.summary?.trim()) && !FORBIDDEN_DEV_JARGON_RE.test(story.summary);

  if (preset) {
    return {
      ...preset,
      hook: backendSummaryClean ? story.summary.trim() : preset.hook,
    };
  }

  return {
    cleanTitle: cleanStoryTitle(story.title, story.id),
    moodTag: '奇幻冒险',
    eyebrow: '暗夜奇幻跑团',
    hook: backendSummaryClean
      ? story.summary.trim()
      : '步入未知险境，以智慧、法术与胆识改写命运走向。',
    difficultyLabel: '冒险启程',
  };
}

export interface ParsedCharacterSpecs {
  headline: string;
  traits: string[];
}

/**
 * Parse verbose backend preset summary (e.g. "3 级法师 · ...（云雾术 / ...）")
 * into structured detail chips for the on-demand Character Details modal.
 */
export function parsePresetSpecs(summary: string): ParsedCharacterSpecs {
  const cleaned = summary.replace(FORBIDDEN_DEV_JARGON_RE, '').trim();
  const parenStart = cleaned.indexOf('（');
  const parenEnd = cleaned.lastIndexOf('）');

  if (parenStart > 0 && parenEnd > parenStart) {
    const headline = cleaned.slice(0, parenStart).trim();
    const inside = cleaned.slice(parenStart + 1, parenEnd);
    const traits = inside
      .split(/\s*[/／]\s*/)
      .map((item) => item.trim())
      .filter(Boolean);
    return { headline, traits };
  }

  const semiIdx = cleaned.indexOf('；');
  if (semiIdx > 0) {
    const firstPart = cleaned.slice(0, semiIdx);
    const tail = cleaned.slice(semiIdx + 1).trim();
    const parts = firstPart
      .split(/\s*[/／·]\s*/)
      .map((item) => item.trim())
      .filter(Boolean);
    return {
      headline: tail || parts[0] || cleaned,
      traits: parts.slice(1),
    };
  }

  return {
    headline: cleaned,
    traits: [],
  };
}

export function getClassPresentation(preset: CharacterPresetInfo): ClassPresentation {
  const mapped = CLASS_PRESENTATION_MAP[preset.id];
  if (mapped) return mapped;
  const specs = parsePresetSpecs(preset.summary);
  const shortHeadline = specs.headline.replace(/^\d+\s*级[^\s·]*\s*·\s*/, '').trim();
  return {
    roleLabel: preset.class_name,
    oneLiner: shortHeadline || `${preset.class_name}冒险者，随时准备启程`,
    flavorNote: specs.headline || preset.summary,
  };
}

export function getCompanionPresentation(comp: CompanionPresetInfo): CompanionPresentation {
  const mapped = COMPANION_PRESENTATION_MAP[comp.id];
  if (mapped) return mapped;
  const specs = parsePresetSpecs(comp.summary);
  return {
    oneLiner: specs.headline || `${comp.role_label || comp.class_name}同行伙伴`,
    flavorNote: comp.summary,
  };
}
