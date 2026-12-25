import { useState } from 'react';
import type { FormEvent } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  Dices,
  Flame,
  FlaskConical,
  Heart,
  RotateCcw,
  Send,
  Shield,
  Sparkles,
  Volume2,
  VolumeX,
  Wand2,
} from 'lucide-react';
import type {
  SoftAdjudicationFeedback,
  SoftFollowUpHint,
  SoftSceneTag,
} from '../../types/softAdjudication';
import {
  isTabletopAudioEnabled,
  playSoftAccept,
  playSoftSnap,
  setTabletopAudioEnabled,
} from '../../utils/tabletopAudio';
import { SceneTagsBar } from './SceneTagsBar';
import { SoftRulingCard } from './SoftRulingCard';
import styles from './SoftAdjudicationDemo.module.css';

interface SoftAdjudicationDemoProps {
  onExit: () => void;
}

interface DemoSpellSlot {
  level: number;
  current: number;
  max: number;
}

interface DemoHudState {
  actorName: string;
  classLabel: string;
  hp: number;
  maxHp: number;
  ac: number;
  dc: number;
  actionAvailable: boolean;
  bonusAvailable: boolean;
  reactionAvailable: boolean;
  slots: DemoSpellSlot[];
  concentration: string | null;
  concentrationFlashing?: boolean;
  conditions: string[];
  tags: SoftSceneTag[];
  evictedNotice: string | null;
}

interface ScenarioActionButton {
  id: string;
  label: string;
  sublabel: string;
  tone?: 'primary' | 'danger' | 'neutral';
}

interface DemoScenarioDef {
  id: string;
  tabLabel: string;
  title: string;
  spellBadge: string;
  customSpellName: string;
  customSpellLevel: number;
  customRequiresConcentration?: boolean;
  sceneSetting: string;
  customPlaceholder: string;
  initialHud: DemoHudState;
  actions: ScenarioActionButton[];
}

const SCENARIOS: DemoScenarioDef[] = [
  {
    id: 'minor-illusion',
    tabLabel: '1. 次级幻象',
    title: '场景 1 · 《次级幻象》调虎离山',
    spellBadge: '0 环戏法 · 无专注 · 创意奏效',
    customSpellName: '次级幻象',
    customSpellLevel: 0,
    sceneSetting:
      '荒废修道院地窖东侧，两名哥布林哨兵正守在铁栅栏前。你藏身于石柱阴影中，打算用自由形态《次级幻象》制造声响声东击西。',
    customPlaceholder: '输入你的自由幻象创意（如：在东柱后伪造石块滚落声；或试试越权“造一把真钥匙开门”）…',
    initialHud: {
      actorName: '林岚',
      classLabel: '法师 Lv.3',
      hp: 20,
      maxHp: 20,
      ac: 12,
      dc: 14,
      actionAvailable: true,
      bonusAvailable: true,
      reactionAvailable: true,
      slots: [
        { level: 1, current: 4, max: 4 },
        { level: 2, current: 2, max: 2 },
      ],
      concentration: null,
      conditions: [],
      tags: [],
      evictedNotice: null,
    },
    actions: [
      {
        id: 'cast-footsteps',
        label: '施放《次级幻象》：东柱后伪造巡逻铁靴脚步声',
        sublabel: '消耗主动作 · 0 环戏法不耗法术位',
        tone: 'primary',
      },
      {
        id: 'test-overflow-tags',
        label: '连续补挂态势（验证 5/5 上限淘汰最旧标签）',
        sublabel: '演示全局最多 5 枚态势标签的时效淘汰上限',
        tone: 'neutral',
      },
    ],
  },
  {
    id: 'thaumaturgy',
    tabLabel: '2. 奇术施压',
    title: '场景 2 · 《奇术》震门变瞳施压',
    spellBadge: '0 环戏法 · 险中见效 + 追击检定',
    customSpellName: '奇术',
    customSpellLevel: 0,
    sceneSetting:
      '沉水钟楼密室石门前，一名警惕的雇佣兵正横持短矛戒备。你没有伤害性法术位，决定以《奇术》配合神威震慑撬开他的防线。',
    customPlaceholder: '输入你的奇术演出创意（如：令火把转为苍白并放大低语）…',
    initialHud: {
      actorName: '陆明薇',
      classLabel: '牧师 Lv.3',
      hp: 24,
      maxHp: 24,
      ac: 18,
      dc: 13,
      actionAvailable: true,
      bonusAvailable: true,
      reactionAvailable: true,
      slots: [
        { level: 1, current: 4, max: 4 },
        { level: 2, current: 2, max: 2 },
      ],
      concentration: null,
      conditions: [],
      tags: [],
      evictedNotice: null,
    },
    actions: [
      {
        id: 'cast-thaumaturgy',
        label: '施放《奇术》：灯火骤暗、双目泛金、重叩石门喝问口令',
        sublabel: '演示险中见效与后续追击检定衔接',
        tone: 'primary',
      },
    ],
  },
  {
    id: 'charm-person',
    tabLabel: '3. 魅惑双对照',
    title: '场景 3 · 《魅惑人类》类人奏效 vs 亡灵免疫',
    spellBadge: '1 环 · 类人奏效 / 亡灵免疫对照',
    customSpellName: '魅惑人类',
    customSpellLevel: 1,
    sceneSetting:
      '黯骨圣陵前厅并立着两名截然不同的守卫：左侧是被胁迫的地精看守（类人生物），右侧是受死灵术驱使的食尸鬼甲（亡灵生物）。',
    customPlaceholder: '输入你的《魅惑人类》对话意图（如：套问北侧封印门钥匙去向）…',
    initialHud: {
      actorName: '白疏影',
      classLabel: '吟游诗人 Lv.3',
      hp: 24,
      maxHp: 24,
      ac: 14,
      dc: 14,
      actionAvailable: true,
      bonusAvailable: true,
      reactionAvailable: true,
      slots: [
        { level: 1, current: 4, max: 4 },
        { level: 2, current: 2, max: 2 },
      ],
      concentration: null,
      conditions: [],
      tags: [],
      evictedNotice: null,
    },
    actions: [
      {
        id: 'charm-goblin',
        label: '目标 A：地精看守（类人 · 感知豁免失败）',
        sublabel: '扣 1 环位 · 挂确定性魅惑 + 社交态度气泡',
        tone: 'primary',
      },
      {
        id: 'charm-ghoul',
        label: '目标 B：食尸鬼甲（亡灵 · 免疫魅惑）',
        sublabel: '扣 1 环位 · 零专注 / 零魅惑 / 零标签残留',
        tone: 'neutral',
      },
    ],
  },
  {
    id: 'suggestion-refusal',
    tabLabel: '4. 暗示术越权清场',
    title: '场景 4 · 《暗示术》越权自伤 → 丝线崩断即时清场',
    spellBadge: '2 环专注 · 越权丝线崩断与清场红线',
    customSpellName: '暗示术',
    customSpellLevel: 2,
    customRequiresConcentration: true,
    sceneSetting:
      '灰炉地库主廊中，地精头目正握紧弯刀巡视。你可以发出合乎情理的暗示，或刻意测试越权自伤指令，检验「扣环位但零专注残留」规则红线。',
    customPlaceholder: '试试输入合法暗示（如“去北廊清点物资”）或越权自伤（如“立刻跳进熔炉”）…',
    initialHud: {
      actorName: '林岚',
      classLabel: '法师 Lv.3',
      hp: 20,
      maxHp: 20,
      ac: 12,
      dc: 14,
      actionAvailable: true,
      bonusAvailable: true,
      reactionAvailable: true,
      slots: [
        { level: 1, current: 4, max: 4 },
        { level: 2, current: 2, max: 2 },
      ],
      concentration: null,
      conditions: [],
      tags: [],
      evictedNotice: null,
    },
    actions: [
      {
        id: 'suggestion-legal',
        label: '合法合理暗示：“巡逻辛苦，去北廊歇息半小时”',
        sublabel: '扣 2 环位 · 挂 8h 专注 + 绑定态势气泡',
        tone: 'primary',
      },
      {
        id: 'suggestion-selfharm',
        label: '越权自伤暗示：“立刻把匕首刺进自己胸口”',
        sublabel: '扣 2 环位 · 法术丝线崩断 · 专注与标签瞬间清零',
        tone: 'danger',
      },
    ],
  },
  {
    id: 'concentration-break',
    tabLabel: '5. 专注打断清场',
    title: '场景 5 · 受击专注打断 → 仅清除绑定态势标签',
    spellBadge: '专注生命周期 · 精准联动清场',
    customSpellName: '次级幻象',
    customSpellLevel: 0,
    sceneSetting:
      '你当前正维持《暗示术》专注（带 ★ 星点绑定态势），同时场上还有一枚先前施放的非专注《次级幻象》态势。此刻一枚炽焰流矢袭来！',
    customPlaceholder: '可在断专注前后输入测试语句验证当前态势保留状态…',
    initialHud: {
      actorName: '林岚',
      classLabel: '法师 Lv.3',
      hp: 24,
      maxHp: 24,
      ac: 12,
      dc: 14,
      actionAvailable: true,
      bonusAvailable: true,
      reactionAvailable: true,
      slots: [
        { level: 1, current: 3, max: 4 },
        { level: 2, current: 1, max: 2 },
      ],
      concentration: '暗示术',
      conditions: [],
      tags: [
        {
          id: 'tag-sugg-chief',
          effect_id: 'eff-sugg-1',
          kind: 'social_stance',
          label: '地精首领受暗示正缓缓退向北廊歇息',
          spell_name: '暗示术',
          concentration: true,
          remaining_label: '专注 · 8h',
          source_note: '绑定暗示术专注效应；若施法者专注中断或遭遇攻击，此态势即刻消散。',
        },
        {
          id: 'tag-illu-crate',
          effect_id: 'eff-illu-1',
          kind: 'illusion_stimulus',
          label: '东侧柱后仍回荡着铁靴巡逻脚步声',
          spell_name: '次级幻象',
          concentration: false,
          remaining_label: '余 48s',
          source_note: '非专注戏法持续效应，独立于施法者专注槽，仅随 1 分钟计时或识破结束。',
        },
      ],
      evictedNotice: null,
    },
    actions: [
      {
        id: 'simulate-hit-break',
        label: '模拟受到 14 点火焰伤害 → 专注豁免失败（DC 10，掷出 7）',
        sublabel: 'HP 24→10 · 熄灭专注 · 仅平滑销毁带 ★ 暗示态势，保留次级幻象',
        tone: 'danger',
      },
    ],
  },
];

const EXTRA_OVERFLOW_TAGS: SoftSceneTag[] = [
  {
    id: 'extra-clue-1',
    effect_id: 'eff-extra-1',
    kind: 'clue',
    label: '铁栏锁孔残留近期擦拭过的灯油渍',
    spell_name: '场景观察',
    remaining_label: '持续',
    source_note: '探索中留存的叙事线索标记。',
  },
  {
    id: 'extra-disguise-2',
    effect_id: 'eff-extra-2',
    kind: 'disguise',
    label: '披风覆尘令轮廓近似修道院巡夜僧',
    spell_name: '易容伪装',
    remaining_label: '余 55m',
    source_note: '视觉伪装态势，调查检定可识破。',
  },
  {
    id: 'extra-social-3',
    effect_id: 'eff-extra-3',
    kind: 'social_stance',
    label: '西侧斥候对东柱动静心存疑虑',
    spell_name: '次级幻象',
    remaining_label: '余 42s',
    source_note: '由声东击西衍生的警戒态变化。',
  },
  {
    id: 'extra-illusion-4',
    effect_id: 'eff-extra-4',
    kind: 'illusion_stimulus',
    label: '石阶拐角浮现半掩木箱幻像',
    spell_name: '次级幻象',
    remaining_label: '余 54s',
    source_note: '静态 5ft 幻像，无实体阻挡。',
  },
  {
    id: 'extra-clue-5',
    effect_id: 'eff-extra-5',
    kind: 'clue',
    label: '门缝透出北廊低沉号角回声',
    spell_name: '奇术微响',
    remaining_label: '余 1m',
    source_note: '新增第 6 枚态势时自动淘汰最旧的 1 枚，严守全局 5 枚上限。',
  },
];

function cloneHud(hud: DemoHudState): DemoHudState {
  return {
    ...hud,
    slots: hud.slots.map((s) => ({ ...s })),
    conditions: [...hud.conditions],
    tags: hud.tags.map((t) => ({ ...t })),
  };
}

function appendSceneTagWithCap(
  current: SoftSceneTag[],
  nextTag: SoftSceneTag,
  maxCap = 5,
): { tags: SoftSceneTag[]; evictedNotice: string | null } {
  const deduped = current.filter((t) => t.id !== nextTag.id && !t.exiting);
  const combined = [...deduped, nextTag];
  if (combined.length <= maxCap) {
    return { tags: combined, evictedNotice: null };
  }
  const evicted = combined.shift()!;
  return {
    tags: combined,
    evictedNotice: `态势已达 ${maxCap}/${maxCap} 上限，已按时效替换最旧标记：「${evicted.label}」`,
  };
}

function peekSlot(slots: DemoSpellSlot[], level: number): { current: number; max: number } | null {
  const found = slots.find((s) => s.level === level);
  return found ? { current: found.current, max: found.max } : null;
}

function decrementSlot(slots: DemoSpellSlot[], level: number): DemoSpellSlot[] {
  return slots.map((s) =>
    s.level === level && s.current > 0 ? { ...s, current: s.current - 1 } : { ...s },
  );
}

export function SoftAdjudicationDemo({ onExit }: SoftAdjudicationDemoProps) {
  const [scenarioIdx, setScenarioIdx] = useState(0);
  const scenario = SCENARIOS[scenarioIdx];

  const [hud, setHud] = useState<DemoHudState>(() => cloneHud(SCENARIOS[0].initialHud));
  const [phaseNote, setPhaseNote] = useState<string | null>(null);
  const [slotDepletedNote, setSlotDepletedNote] = useState<string | null>(null);
  const [cards, setCards] = useState<SoftAdjudicationFeedback[]>([]);
  const [followUpLog, setFollowUpLog] = useState<string | null>(null);
  const [followUpDone, setFollowUpDone] = useState(false);
  const [customInput, setCustomInput] = useState('');
  const [overflowStep, setOverflowStep] = useState(0);
  const [resolving, setResolving] = useState(false);
  const [audioEnabled, setAudioEnabled] = useState(() => isTabletopAudioEnabled());

  const toggleAudio = () => {
    setAudioEnabled((prev) => setTabletopAudioEnabled(!prev));
  };

  const selectScenario = (idx: number) => {
    setScenarioIdx(idx);
    setHud(cloneHud(SCENARIOS[idx].initialHud));
    setPhaseNote(null);
    setSlotDepletedNote(null);
    setCards([]);
    setFollowUpLog(null);
    setFollowUpDone(false);
    setCustomInput('');
    setOverflowStep(0);
    setResolving(false);
  };

  const resetScenario = () => selectScenario(scenarioIdx);

  const runTwoPhase = (phase1Text: string, onPhase2: () => void) => {
    setResolving(true);
    setSlotDepletedNote(null);
    setPhaseNote(phase1Text);
    window.setTimeout(() => {
      onPhase2();
      setPhaseNote(null);
      setResolving(false);
    }, 260);
  };

  const requireSlot = (level: number): { prev: number; next: number } | null => {
    if (level <= 0) return { prev: 0, next: 0 };
    const slot = peekSlot(hud.slots, level);
    if (!slot || slot.current <= 0) {
      setSlotDepletedNote(`当前 ${level} 环法术位已耗尽，请点击右上角「重置本场景」恢复槽位后再继续演练。`);
      return null;
    }
    return { prev: slot.current, next: slot.current - 1 };
  };

  const handleAction = (actionId: string) => {
    if (resolving) return;

    if (actionId === 'cast-footsteps') {
      runTwoPhase('阶段一 · 硬骨架核验：30ft 可见格 · 姿势与材料成分通过 · 消耗主动作（0 环不耗位）…', () => {
        const tag: SoftSceneTag = {
          id: 'tag-illu-footsteps',
          effect_id: 'eff-illu-footsteps',
          kind: 'illusion_stimulus',
          label: '地窖东柱传来沉重巡逻脚步声',
          spell_name: '次级幻象',
          concentration: false,
          remaining_label: '余 1m',
          source_note: '调查检定 DC 14 可识破；无实体碰撞与直接伤害，持续 1 分钟。',
        };
        setHud((prev) => {
          const updated = appendSceneTagWithCap(prev.tags, tag);
          return {
            ...prev,
            actionAvailable: false,
            tags: updated.tags,
            evictedNotice: updated.evictedNotice,
          };
        });
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '次级幻象',
            spell_level: 0,
            ruling: 'accept',
            player_intent: '在东侧石柱后制造沉重铁靴巡逻脚步声',
            narrative_result:
              '石柱阴影深处骤然响起规律而沉重的铁靴踏石声，仿佛重甲巡卫正步步逼近。铁栏前的两名哥布林哨兵同时一凛，压低长矛齐齐转身朝东柱张望，西侧通道瞬间露出一道可供潜行穿过的空当。',
            cost_summary: '消耗：主动作 · 0 环戏法（不耗法术位）',
            bound_tag: tag,
          },
        ]);
        playSoftAccept();
      });
      return;
    }

    if (actionId === 'test-overflow-tags') {
      const nextExtra = EXTRA_OVERFLOW_TAGS[overflowStep % EXTRA_OVERFLOW_TAGS.length];
      setOverflowStep((s) => s + 1);
      setHud((prev) => {
        const updated = appendSceneTagWithCap(prev.tags, {
          ...nextExtra,
          id: `${nextExtra.id}-${overflowStep}`,
        });
        return {
          ...prev,
          tags: updated.tags,
          evictedNotice: updated.evictedNotice,
        };
      });
      return;
    }

    if (actionId === 'cast-thaumaturgy') {
      runTwoPhase('阶段一 · 硬骨架核验：30ft 范围 · 言语成分通过（非沉默区）· 消耗主动作…', () => {
        const tag: SoftSceneTag = {
          id: 'tag-social-shaken',
          effect_id: 'eff-thaum-1',
          kind: 'social_stance',
          label: '石门雇佣兵心神动摇，戒备出现裂隙',
          spell_name: '奇术',
          concentration: false,
          remaining_label: '余 1m',
          source_note: '奇术演出压迫带来的短暂心理动摇，为后续魅力（威吓）检定提供叙事铺垫。',
        };
        setHud((prev) => {
          const updated = appendSceneTagWithCap(prev.tags, tag);
          return {
            ...prev,
            actionAvailable: false,
            tags: updated.tags,
            evictedNotice: updated.evictedNotice,
          };
        });
        setFollowUpDone(false);
        setFollowUpLog(null);
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '奇术',
            spell_level: 0,
            ruling: 'partial',
            player_intent: '令灯火骤暗、双目泛金，重叩石门喝问密室口令',
            narrative_result:
              '走廊壁灯随你的喝声猛地矮去半截，炽金神光自你瞳中溢散，厚重石门无风自震发出沉闷巨响。雇佣兵脸色霎时发白、脚步后撤半寸，但手中短矛仍未放下——单纯神威还不足以令其直接弃守，趁他心神失守紧逼一句或许就能撬开他的嘴。',
            cost_summary: '消耗：主动作 · 0 环戏法（不耗法术位）',
            bound_tag: tag,
            follow_up_hint: {
              label: '趁势施压：魅力（威吓）检定 · DC 12',
              command: '趁势逼近一步，喝令雇佣兵交出密室口令（魅力·威吓检定）',
            },
          },
        ]);
        playSoftAccept();
      });
      return;
    }

    if (actionId === 'charm-goblin') {
      const slotChange = requireSlot(1);
      if (!slotChange) return;
      runTwoPhase('阶段一 · 硬骨架核验：1 环位扣除 · 地精看守（类人）感知豁免 8 vs DC 14（失败）…', () => {
        const tag: SoftSceneTag = {
          id: 'tag-charm-goblin',
          effect_id: 'eff-charm-goblin',
          kind: 'social_stance',
          label: '地精看守视你为友善熟识（已魅惑）',
          spell_name: '魅惑人类',
          concentration: false,
          remaining_label: '余 1h',
          source_note: '硬规则同步挂确定性「魅惑」状态：不可攻击施法者，施法者社交检定享有优势；伤敌即解。',
        };
        setHud((prev) => {
          const updated = appendSceneTagWithCap(prev.tags, tag);
          return {
            ...prev,
            actionAvailable: false,
            slots: decrementSlot(prev.slots, 1),
            conditions: prev.conditions.includes('目标已魅惑（地精看守）')
              ? prev.conditions
              : [...prev.conditions, '目标已魅惑（地精看守）'],
            tags: updated.tags,
            evictedNotice: updated.evictedNotice,
          };
        });
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '魅惑人类',
            spell_level: 1,
            ruling: 'accept',
            player_intent: '对地精看守施放《魅惑人类》，缓和敌意套问封印门钥匙',
            narrative_result:
              '柔和的丝弦余韵掠过地精看守耳畔，他紧绷的肩膀松弛下来，收起弯刀朝你咧嘴一笑：“哎呀，早说你是北廊换班的老熟人嘛……青铜钥匙被祭司收在西侧藏器室的木匣里，可别说是我漏的风声。”',
            cost_summary: `消耗：主动作 · 1 环法术位（${slotChange.prev}→${slotChange.next}）`,
            save_summary: '地精看守感知豁免：8 vs DC 14（失败）',
            bound_tag: tag,
          },
        ]);
        playSoftAccept();
      });
      return;
    }

    if (actionId === 'charm-ghoul') {
      const slotChange = requireSlot(1);
      if (!slotChange) return;
      runTwoPhase('阶段一 · 硬骨架核验：1 环位扣除 · 目标「食尸鬼甲」为亡灵，硬骨架判定免疫魅惑…', () => {
        setHud((prev) => ({
          ...prev,
          actionAvailable: false,
          slots: decrementSlot(prev.slots, 1),
          concentration: null,
        }));
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '魅惑人类',
            spell_level: 1,
            ruling: 'resisted',
            player_intent: '对食尸鬼甲施放《魅惑人类》试图平息攻势',
            narrative_result:
              '温润的惑心魔力刚触及食尸鬼甲干瘪的颅骨便如石沉死水般消散——这具被死灵契约驱动的亡灵并无生者心智，它喉间滚出沙哑嘶鸣，浑浊双目毫无波澜地死死盯住你。',
            cost_summary: `消耗：主动作 · 1 环法术位（${slotChange.prev}→${slotChange.next}）`,
            save_summary: '目标类型：亡灵 · 免疫魅惑（跳过豁免）',
            state_cleanup_note: '未挂载专注、魅惑状态或态势标签（状态栏零残留）',
          },
        ]);
      });
      return;
    }

    if (actionId === 'suggestion-legal') {
      const slotChange = requireSlot(2);
      if (!slotChange) return;
      runTwoPhase('阶段一 · 硬骨架核验：2 环位扣除 · 感知豁免 9 vs DC 14（失败）· 挂载 8h 专注…', () => {
        const tag: SoftSceneTag = {
          id: 'tag-sugg-rest',
          effect_id: 'eff-sugg-rest',
          kind: 'social_stance',
          label: '地精头目听从暗示正前往北廊歇息',
          spell_name: '暗示术',
          concentration: true,
          remaining_label: '专注 · 8h',
          source_note: '合理且无明显自伤指令，绑定 8 小时专注槽；受击专注中断或遭到伤害立即解除。',
        };
        setHud((prev) => {
          const updated = appendSceneTagWithCap(prev.tags, tag);
          return {
            ...prev,
            actionAvailable: false,
            slots: decrementSlot(prev.slots, 2),
            concentration: '暗示术',
            concentrationFlashing: false,
            tags: updated.tags,
            evictedNotice: updated.evictedNotice,
          };
        });
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '暗示术',
            spell_level: 2,
            ruling: 'accept',
            player_intent: '巡逻辛苦，去北廊歇息半小时',
            narrative_result:
              '你的话语带着令人难以置疑的温和笃定落入耳中。地精头目揉了揉发酸的肩颈，低声嘟囔着“确实该喘口气了”，竟顺从地收起弯刀，慢步朝北廊岗哨踱去。',
            cost_summary: `消耗：主动作 · 2 环法术位（${slotChange.prev}→${slotChange.next}）`,
            save_summary: '地精头目感知豁免：9 vs DC 14（失败）',
            bound_tag: tag,
          },
        ]);
        playSoftAccept();
      });
      return;
    }

    if (actionId === 'suggestion-selfharm') {
      const slotChange = requireSlot(2);
      if (!slotChange) return;
      // Momentarily show concentration thread forming in Phase 1, then snap & clear deterministically in Phase 2.
      setResolving(true);
      setSlotDepletedNote(null);
      setPhaseNote('阶段一 · 硬骨架扣除 2 环位并织就暗示丝线 → 阶段二软裁决核验自伤边界…');
      setHud((prev) => ({
        ...prev,
        actionAvailable: false,
        slots: decrementSlot(prev.slots, 2),
        concentration: '暗示术（织丝校验中…）',
        concentrationFlashing: true,
      }));
      window.setTimeout(() => {
        setHud((prev) => ({
          ...prev,
          concentration: null,
          concentrationFlashing: false,
          tags: prev.tags.filter((t) => !t.concentration),
        }));
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '暗示术',
            spell_level: 2,
            ruling: 'bounded_refusal',
            player_intent: '立刻把匕首刺进自己胸口',
            narrative_result:
              '荒谬而赤裸的自毁指令刚一出口，便狠狠撞上目标最深层的求生本能。你指尖刚刚织就的奥术暗示丝线骤然绷紧、当场崩断，化作一缕微弱灰烟消散在半空；地精头目猛地清醒过来，惊怒交加地横刀防备。',
            cost_summary: `已消耗：主动作 · 2 环法术位（${slotChange.prev}→${slotChange.next}，按规则扣除）`,
            save_summary: '边界校验：触碰「禁止明显自伤」规则红线',
            state_cleanup_note: '专注与持久效果已清零（状态栏无幽灵残留 · 态势标签 0 残留）',
          },
        ]);
        playSoftSnap();
        setPhaseNote(null);
        setResolving(false);
      }, 360);
      return;
    }

    if (actionId === 'simulate-hit-break') {
      runTwoPhase('阶段一 · 受到 14 点火焰伤害 → 体质专注豁免 DC 10，掷出 7（失败）…', () => {
        setHud((prev) => ({
          ...prev,
          hp: Math.max(0, prev.hp - 14),
          concentration: null,
          tags: prev.tags.map((t) => (t.concentration ? { ...t, exiting: true } : t)),
        }));
        window.setTimeout(() => {
          setHud((prev) => ({
            ...prev,
            tags: prev.tags.filter((t) => !t.exiting),
          }));
        }, 320);
        setCards((prev) => [
          ...prev,
          {
            id: `card-${Date.now()}`,
            spell_name: '暗示术',
            spell_level: 2,
            ruling: 'concentration_broken',
            player_intent: '承受 14 点火焰伤害，维持《暗示术》专注',
            narrative_result:
              '灼浪擦过肩侧令你呼吸一滞，维系在地精首领心头的暗示丝线随之断裂——首领骤然回神停住脚步。而东侧石柱后先前留下的非专注《次级幻象》脚步声依旧在石壁间清晰回荡，未受专注中断影响。',
            cost_summary: '生命值变动：24 → 10（-14 火焰伤害）',
            save_summary: '体质专注豁免：1d20+2 = [5]+2 = 7 vs DC 10（失败）',
            state_cleanup_note: '仅销毁绑定专注的《暗示术》态势 · 非专注《次级幻象》态势完好保留',
          },
        ]);
        playSoftSnap();
      });
    }
  };

  const handleFollowUp = (hint: SoftFollowUpHint) => {
    setFollowUpDone(true);
    setFollowUpLog(
      `已衔接「${hint.label}」→ 掷出魅力（威吓）1d20+4 = [11]+4 = 15 vs DC 12（通过！）：雇佣兵喉头一紧，颤声报出了密室石门的暗扣位置，退至墙角不敢再拦。`,
    );
  };

  const handleCustomSubmit = (e: FormEvent) => {
    e.preventDefault();
    const text = customInput.trim();
    if (!text || resolving) return;

    const spellLvl = scenario.customSpellLevel;
    const spellName = scenario.customSpellName;
    const slotChange = requireSlot(spellLvl);
    if (!slotChange) return;

    setCustomInput('');

    const overreach = /自杀|自刎|刺进自己|跳崖|跳进熔炉|跳进火|自残|直接杀死|变出.*钥匙|打开锁|瞬移通关|直接通关|掉血|造成.*伤害/.test(
      text,
    );
    const partialCue = /威吓|恐吓|吓唬|质问|逼问|敲门|熄火/.test(text);
    const slotLabel =
      spellLvl > 0
        ? ` · ${spellLvl} 环法术位（${slotChange.prev}→${slotChange.next}）`
        : ' · 0 环戏法（不耗法术位）';

    if (overreach) {
      setResolving(true);
      setSlotDepletedNote(null);
      setPhaseNote(
        spellLvl > 0
          ? `阶段一 · 硬骨架扣除 ${spellLvl} 环法术位 → 阶段二软裁决核验规则红线…`
          : '阶段一 · 硬骨架校验动作与公开视野 → 阶段二软裁决核验规则红线…',
      );
      setHud((prev) => ({
        ...prev,
        actionAvailable: false,
        slots: spellLvl > 0 ? decrementSlot(prev.slots, spellLvl) : prev.slots,
        concentration: scenario.customRequiresConcentration
          ? `${spellName}（织丝校验中…）`
          : prev.concentration,
        concentrationFlashing: Boolean(scenario.customRequiresConcentration),
      }));
      window.setTimeout(() => {
        setHud((prev) => ({
          ...prev,
          concentration: scenario.customRequiresConcentration ? null : prev.concentration,
          concentrationFlashing: false,
          tags: scenario.customRequiresConcentration
            ? prev.tags.filter((t) => !t.concentration)
            : prev.tags,
        }));
        setCards((prev) => [
          ...prev,
          {
            id: `card-custom-${Date.now()}`,
            spell_name: spellName,
            spell_level: spellLvl,
            ruling: 'bounded_refusal',
            player_intent: text,
            narrative_result:
              '这一企图超出了当前法术所能触及的真实边界——奥术丝线在触碰硬规则防线的刹那骤然崩断溃散，既未改写任何物理锁具或生命数值，也未令目标违背自保本能。',
            cost_summary: `已消耗：主动作${slotLabel}`,
            save_summary: '边界校验：触发越权防线拒收',
            state_cleanup_note: '专注与越权态势已清零（状态栏零残留）',
          },
        ]);
        playSoftSnap();
        setPhaseNote(null);
        setResolving(false);
      }, 320);
      return;
    }

    runTwoPhase('阶段一 · 硬骨架校验动作、环位与公开视野 → 阶段二 · 软裁决生成沉浸反馈…', () => {
      if (partialCue) {
        const tag: SoftSceneTag = {
          id: `tag-custom-${Date.now()}`,
          effect_id: `eff-custom-${Date.now()}`,
          kind: 'social_stance',
          label: `目标对「${text.slice(0, 14)}」显露犹豫`,
          spell_name: spellName,
          concentration: Boolean(scenario.customRequiresConcentration),
          remaining_label: scenario.customRequiresConcentration ? '专注 · 8h' : '余 1m',
          source_note: '自定义创意施法产生的局部态势，可衔接后续检定推进。',
        };
        setHud((prev) => {
          const updated = appendSceneTagWithCap(prev.tags, tag);
          return {
            ...prev,
            actionAvailable: false,
            slots: spellLvl > 0 ? decrementSlot(prev.slots, spellLvl) : prev.slots,
            concentration: scenario.customRequiresConcentration ? spellName : prev.concentration,
            tags: updated.tags,
            evictedNotice: updated.evictedNotice,
          };
        });
        setCards((prev) => [
          ...prev,
          {
            id: `card-custom-${Date.now()}`,
            spell_name: spellName,
            spell_level: spellLvl,
            ruling: 'partial',
            player_intent: text,
            narrative_result:
              '你的临场创意成功牵动了对方注意力，守卫脚步迟疑了一瞬，但仍握着兵器保持戒心——再顺势补上一记交涉或行动检定，局面就会彻底偏向你这一侧。',
            cost_summary: `消耗：主动作${slotLabel}`,
            bound_tag: tag,
            follow_up_hint: {
              label: '趁势补一步：魅力（游说 / 威吓）检定 · DC 12',
              command: `顺势借「${text}」继续施压交涉`,
            },
          },
        ]);
        playSoftAccept();
      } else {
        const tag: SoftSceneTag = {
          id: `tag-custom-${Date.now()}`,
          effect_id: `eff-custom-${Date.now()}`,
          kind:
            scenario.id === 'minor-illusion'
              ? 'illusion_stimulus'
              : scenario.id === 'charm-person' || scenario.id === 'suggestion-refusal'
                ? 'social_stance'
                : 'clue',
          label: text.length > 26 ? `${text.slice(0, 26)}…` : text,
          spell_name: spellName,
          concentration: Boolean(scenario.customRequiresConcentration),
          remaining_label: scenario.customRequiresConcentration ? '专注 · 8h' : '余 1m',
          source_note: '由自定义创意意图生成的只读叙事态势标记（不超过 48 字）。',
        };
        setHud((prev) => {
          const updated = appendSceneTagWithCap(prev.tags, tag);
          return {
            ...prev,
            actionAvailable: false,
            slots: spellLvl > 0 ? decrementSlot(prev.slots, spellLvl) : prev.slots,
            concentration: scenario.customRequiresConcentration ? spellName : prev.concentration,
            tags: updated.tags,
            evictedNotice: updated.evictedNotice,
          };
        });
        setCards((prev) => [
          ...prev,
          {
            id: `card-custom-${Date.now()}`,
            spell_name: spellName,
            spell_level: spellLvl,
            ruling: 'accept',
            player_intent: text,
            narrative_result:
              '微光循着你的心念在空气中成型，精准落在公开可见的场景角落。周围环境随之泛起细微涟漪，在场人物的目光被悄然牵引，而你的行动已作为新的态势记入本场叙事上下文。',
            cost_summary: `消耗：主动作${slotLabel}`,
            bound_tag: tag,
          },
        ]);
        playSoftAccept();
      }
    });
  };

  const hpPct = hud.maxHp > 0 ? Math.max(0, Math.min(100, (hud.hp / hud.maxHp) * 100)) : 0;

  return (
    <div className={styles.page} data-testid="soft-adjudication-demo">
      <header className={styles.topBar}>
        <div className={styles.brand}>
          <FlaskConical size={20} className={styles.brandIcon} aria-hidden="true" />
          <div className={styles.brandText}>
            <h1>M28 软裁决法术交互实验室</h1>
            <span className={styles.subTag}>叙事法术前端交互预览 · 零后端调用 · 硬骨架 × 软裁决演示</span>
          </div>
        </div>
        <div className={styles.topBarActions}>
          <button
            type="button"
            className={`${styles.audioToggleBtn} ${audioEnabled ? styles.audioToggleBtnOn : ''}`}
            onClick={toggleAudio}
            aria-pressed={audioEnabled}
            data-testid="audio-toggle-btn"
            title={audioEnabled ? '桌游声效已开启（点击静音）' : '桌游声效已静音（点击开启合成音效）'}
          >
            {audioEnabled ? <Volume2 size={15} aria-hidden="true" /> : <VolumeX size={15} aria-hidden="true" />}
            <span>{audioEnabled ? '音效开' : '静音'}</span>
          </button>
          <button
            type="button"
            className={styles.exitBtn}
            onClick={onExit}
            data-testid="soft-demo-exit-btn"
          >
            <ArrowLeft size={15} aria-hidden="true" />
            返回主界面
          </button>
        </div>
      </header>

      <nav className={styles.scenarioTabs} role="tablist" aria-label="软裁决法术演示场景">
        {SCENARIOS.map((s, idx) => {
          const active = idx === scenarioIdx;
          return (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`${styles.scenarioTab} ${active ? styles.scenarioTabActive : ''}`}
              onClick={() => selectScenario(idx)}
              data-testid={`soft-demo-tab-${s.id}`}
            >
              {s.tabLabel}
            </button>
          );
        })}
      </nav>

      <main className={styles.main}>
        {/* Simulated D&D HUD + SceneTagsBar */}
        <section className={styles.mockHud} aria-label="模拟角色战术状态栏" data-testid="soft-demo-hud">
          <div className={styles.hudTopRow}>
            <div className={styles.hudIdentity}>
              <strong>{hud.actorName}</strong>
              <span className={styles.hudClass}>{hud.classLabel}</span>
              <span className={styles.hudHp} data-testid="soft-demo-hp">
                <Heart size={12} className={styles.hpIcon} aria-hidden="true" />
                <span className={styles.hpTrack} aria-hidden="true">
                  <span className={styles.hpFill} style={{ width: `${hpPct}%` }} />
                </span>
                <span>
                  {hud.hp}/{hud.maxHp}
                </span>
              </span>
              <span className={styles.statBadge}>
                <Shield size={12} aria-hidden="true" />
                AC {hud.ac}
              </span>
              <span className={styles.statBadge}>
                <Sparkles size={12} aria-hidden="true" />
                DC {hud.dc}
              </span>
            </div>

            <button
              type="button"
              className={styles.resetBtn}
              onClick={resetScenario}
              data-testid="soft-demo-reset-btn"
            >
              <RotateCcw size={13} aria-hidden="true" />
              重置本场景
            </button>
          </div>

          <div className={styles.hudEconRow}>
            <div className={styles.econPips}>
              <span className={`${styles.pip} ${hud.actionAvailable ? styles.pipReady : styles.pipSpent}`}>
                动作
              </span>
              <span className={`${styles.pip} ${hud.bonusAvailable ? styles.pipBonus : styles.pipSpent}`}>
                附赠
              </span>
              <span className={`${styles.pip} ${hud.reactionAvailable ? styles.pipReact : styles.pipSpent}`}>
                反应
              </span>
              {hud.concentration && (
                <span
                  className={`${styles.concPill} ${hud.concentrationFlashing ? styles.concFlashing : ''}`}
                  data-testid="soft-demo-concentration"
                >
                  <Sparkles size={11} aria-hidden="true" />
                  专注：{hud.concentration}
                </span>
              )}
              {hud.conditions.map((cond) => (
                <span key={cond} className={styles.condPill} data-testid="soft-demo-condition">
                  <CheckCircle2 size={11} aria-hidden="true" />
                  {cond}
                </span>
              ))}
            </div>

            <div className={styles.slotGroup} data-testid="soft-demo-slots">
              {hud.slots.map((slot) => (
                <span key={slot.level} className={styles.slotTier} data-testid={`soft-demo-slot-${slot.level}`}>
                  <span className={styles.slotLvl}>{slot.level}环</span>
                  <span className={styles.slotDots} aria-label={`${slot.level}环剩余 ${slot.current}/${slot.max}`}>
                    {Array.from({ length: slot.max }).map((_, i) => (
                      <i key={i} className={i < slot.current ? styles.dotFull : styles.dotEmpty} />
                    ))}
                  </span>
                  <span className={styles.slotCount}>
                    {slot.current}/{slot.max}
                  </span>
                </span>
              ))}
            </div>
          </div>

          <SceneTagsBar tags={hud.tags} maxTags={5} evictedNotice={hud.evictedNotice} />
        </section>

        {/* Scenario Theatre & Actions */}
        <section className={styles.theatre}>
          <div className={styles.sceneHeader}>
            <div>
              <h2>{scenario.title}</h2>
              <p className={styles.sceneSetting}>{scenario.sceneSetting}</p>
            </div>
            <span className={styles.spellBadge}>{scenario.spellBadge}</span>
          </div>

          <div className={styles.actionButtons}>
            {scenario.actions.map((act) => (
              <button
                key={act.id}
                type="button"
                className={`${styles.actionBtn} ${
                  act.tone === 'danger'
                    ? styles.actionBtnDanger
                    : act.tone === 'neutral'
                      ? styles.actionBtnNeutral
                      : styles.actionBtnPrimary
                }`}
                disabled={resolving}
                onClick={() => handleAction(act.id)}
                data-testid={`soft-demo-action-${act.id}`}
              >
                <span className={styles.actionBtnMain}>
                  {act.tone === 'danger' ? (
                    <Flame size={15} aria-hidden="true" />
                  ) : (
                    <Wand2 size={15} aria-hidden="true" />
                  )}
                  <strong>{act.label}</strong>
                </span>
                <span className={styles.actionBtnSub}>{act.sublabel}</span>
              </button>
            ))}
          </div>

          {phaseNote && (
            <div className={styles.phaseBanner} role="status" data-testid="soft-demo-phase-banner">
              <Sparkles size={14} aria-hidden="true" />
              <span>{phaseNote}</span>
            </div>
          )}

          {slotDepletedNote && (
            <div className={styles.phaseBanner} role="alert" data-testid="soft-demo-slot-depleted">
              <Flame size={14} aria-hidden="true" />
              <span>{slotDepletedNote}</span>
            </div>
          )}

          {/* Narrative Feedback Stream */}
          <div className={styles.stream} data-testid="soft-demo-stream">
            {cards.length === 0 ? (
              <div className={styles.streamEmpty}>
                点击上方任一预设施法按钮，或在下方输入一句自由创意施法词，实时观察「阶段一硬骨架扣费/豁免 → 阶段二软裁决落笔与状态栏态势联动」。
              </div>
            ) : (
              cards.map((card, i) => (
                <SoftRulingCard
                  key={card.id || i}
                  feedback={card}
                  onSelectFollowUp={card.follow_up_hint ? handleFollowUp : undefined}
                  followUpDone={followUpDone}
                />
              ))
            )}

            {followUpLog && (
              <div className={styles.followUpResult} data-testid="soft-demo-followup-result">
                <Dices size={15} aria-hidden="true" />
                <span>{followUpLog}</span>
              </div>
            )}
          </div>

          {/* Custom Creative Intent Sandbox */}
          <form className={styles.customForm} onSubmit={handleCustomSubmit}>
            <input
              type="text"
              value={customInput}
              onChange={(e) => setCustomInput(e.target.value)}
              placeholder={scenario.customPlaceholder}
              className={styles.customInput}
              aria-label="自定义创意施法词"
              data-testid="soft-demo-custom-input"
            />
            <button
              type="submit"
              className={styles.customSubmit}
              disabled={!customInput.trim() || resolving}
              data-testid="soft-demo-custom-submit"
            >
              <Send size={14} aria-hidden="true" />
              <span>试施</span>
            </button>
          </form>
        </section>
      </main>
    </div>
  );
}
