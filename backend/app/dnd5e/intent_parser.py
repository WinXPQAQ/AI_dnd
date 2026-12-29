"""D&D clause grammar. Only the first clause can produce a command.

World references preserve unavailable identities. Inventory commands bind only
known items. This module never grants access, substitutes targets or rolls dice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from unicodedata import normalize

from . import minor_illusion
from .compendium import DEFAULT_RULES

_NUMBERS = {ch: i for i, ch in enumerate("零一二三四五六七八九十")}
_NUMBERS.update({"两": 2, "十五": 15, "二十": 20})
_N = r"(?:[0-9]{1,4}|[一二两三四五六七八九十])"
_POINT = re.compile(r"(?<![\d.-])(-?\d{1,3})\s*[,，]\s*(-?\d{1,3})(?![\d.])")
_OFFSET = re.compile(rf"(?:向|往|朝)?([东西南北左右上下])(?:方|边)?(?:移动|走|移|退|挪|跨|跳|传送)*({_N})(格|步|英尺|尺)")
_DIRECTIONS = {"东": (1, 0), "右": (1, 0), "西": (-1, 0), "左": (-1, 0),
               "北": (0, 1), "上": (0, 1), "南": (0, -1), "下": (0, -1)}
_NAMES = {
    "guard_door": ("偏室木门", "偏室的旧木门", "偏室门", "旧木门", "木门", "偏室的门",
                   "东侧的偏室门", "东侧偏室门"),
    "vault_door": ("祭坛门", "石门", "密室门", "祭坛的门", "祭坛的石门"),
    "portcullis_lever": ("铁栏后的拉杆机关", "铁栏拉杆", "铁栏后的拨杆", "铁栏后的拉杆",
                         "拉杆机关", "拉杆", "拨杆", "机关", "扳手"),
    "bronze_key": ("铜钥匙", "钥匙", "桌角的钥匙", "桌上的钥匙", "桌边的铜钥匙"), "heavy_chest": ("石匣", "石箱"),
    "unknown_weight_slab": ("石板",), "goblin_pouch": ("皮袋", "腰包"),
    "oil_flask_pc": ("随身灯油", "我的灯油"), "oil_flask_table": ("桌上灯油", "桌上的灯油", "桌上的那瓶灯油", "桌边灯油"),
    "goblin_1": ("斥候甲", "哥布林甲", "斥候", "一号哥布林"),
    "goblin_2": ("哨兵乙", "哥布林乙", "哨兵", "二号哥布林"),
    "vault_skeleton": ("祭坛骸骨守卫", "骸骨守卫", "骷髅守卫", "骷髅", "骸骨", "守卫", "骨架"),
    "sealed_scroll": ("封印羊皮纸", "羊皮纸", "密卷", "卷轴"),
}
_LEGACY_WEAPONS = {
    "quarterstaff": "短棍|法杖|木杖|木棍|长棍|手杖", "dagger": "匕首|短刀",
    "handaxe": "手斧", "greataxe": "巨斧", "javelin": "标枪",
    "shortsword": "短剑", "longsword": "长剑", "shortbow": "短弓|弓箭", "longbow": "长弓|弓箭",
    "mace": "钉头锤|战锤", "unarmed": "徒手|拳",
}
_WEAPONS = {**_LEGACY_WEAPONS, "glaive": "长柄刀|长柄大刀|glaive"}
M27_INSTANCES = {"longsword_plus_1": "longsword", "longbow_plus_1": "longbow"}


def m27_enabled(state):
    return (state.get("meta") or {}).get("m27_rules") is True


def _weapon_names(state):
    return _WEAPONS if m27_enabled(state) else _LEGACY_WEAPONS


THROWABLE = ("handaxe", "dagger", "javelin")
_HANDS = r"(?:圣手治疗|圣手解毒|lay_?on_?hands)"
_SACRED = r"(?:圣化|光耀|sacred_?weapon)"
_FAITH = r"(?:虔诚护盾术?|shield_?of_?faith)"
_RESTORE = r"(?:次级复原术|lesser_?restoration)"
_SMITE = re.compile(r"至圣斩|divine_?smite|smite_(?:slot|free)|pass_smite", re.IGNORECASE)
_DEVOTION = re.compile(rf"{_HANDS}|{_SACRED}|{_FAITH}|{_RESTORE}", re.IGNORECASE)
RESTORABLE = {
    "poisoned": "中毒|毒素|毒", "blinded": "目盲|失明|致盲",
    "deafened": "耳聋|失聪|致聋", "paralyzed": "麻痹|麻痺|瘫痪|定身",
}
RAGE_FEATURES = ("rage", "extend_rage", "end_rage")
_THROW = r"(?:投掷|投出|掷出|抛出|扔出|掷|扔|抛|投向)"
_FOG = r"(?:云雾术|fog_?cloud)"
_MARK = r"(?:猎人印记|猎人标记|hunter['’]?s_?mark)"
_ENTANGLE = r"(?:纠缠术|entangle)"
_STRIDER = r"(?:大步奔行|longstrider)"
_RANGER = re.compile(rf"{_MARK}|印记|宿敌|巨像杀手|{_ENTANGLE}|纠缠|藤蔓|{_STRIDER}", re.IGNORECASE)
_BLAST = r"(?:(?:普通)?魔能爆|苦痛魔能?爆|eldritch_?blast)"
_REPELLING = r"(?:斥力魔能?爆|repelling_?blast)"
_FIREBALL = r"(?:火球术?|fire_?ball)"
_DISPEL = r"(?:解除魔法|dispel_?magic)"
_MACE_PLUS = r"(?:\+1钉头锤|加一钉头锤|魔法钉头锤|mace_plus_1)"
_MACE_LABEL = rf"(?:{_MACE_PLUS}|普通钉头锤)"
_QUALIFIED_MACE = re.compile(rf"{_MACE_LABEL}|\+[^,。;]{{0,5}}钉头锤|钉头锤\+", re.IGNORECASE)
_INSPIRATION = r"(?:灵感之源|font_?of_?inspiration)"
_INSPIRATION_GAIN = r"(?:恢复|回复|回补|换取?|转换为)(?:[1一]次)?(?:诗人)?激励"
_M23_WINDOW = re.compile(r"震慑击|直觉闪避|stunning_?strike|uncanny_?dodge", re.IGNORECASE)
_GUARDIANS = r"(?:灵体守卫|spirit_?guardians)"
_SHIELD_PLUS = r"(?:\+1盾牌?|加一盾牌|魔法盾牌|shield_plus_1)"
_COUNTERSPELL = r"(?:反制法术|法术反制|放弃反制|跳过反制|counter_?spell)"
_M24 = re.compile(rf"(?P<counterspell>{_COUNTERSPELL})|(?P<spirit_guardians>{_GUARDIANS})"
                  rf"|(?P<shield_plus_1>{_SHIELD_PLUS}|盾牌?\+|\+[^,。;]{{1,5}}盾|shield_plus_\d+)", re.IGNORECASE)
_HEX = r"(?:脆弱诅咒|hex)"
_SLOT_SUFFIX = r"(?:(?:契约)?(?:法术)?位)?"
_HEX_ABILITIES = {"力量": "str", "敏捷": "dex", "体质": "con", "智力": "int", "感知": "wis", "魅力": "cha"}
_ABILITY_LABEL = "(?:" + "|".join((*_HEX_ABILITIES, *_HEX_ABILITIES.values())) + ")"
_HEX_CHOICE = re.compile(
    rf"(?:,?(?:并且?)?(?:指定|选择|选定)(?:属性)?[:为]?|,)({_ABILITY_LABEL})(?:属性)?(?:检定)?$"
    rf"|\((?:指定|选择)?({_ABILITY_LABEL})(?:属性)?(?:检定)?\)$", re.IGNORECASE,
)
_REBUKE = re.compile(r"炼狱叱喝|hellish_?rebuke|pass_rebuke", re.IGNORECASE)
_WARLOCK = re.compile(rf"{_BLAST}|{_REPELLING}|斥力|repel|{_HEX}|诅咒|{_REBUKE.pattern}|苏醒|恢复意识|醒来", re.IGNORECASE)
_MOCKERY = r"(?:恶言相加|vicious_?mockery)"
_HEALING_WORD = r"(?:治[疗愈]真言|healing_?word)"
_FAERIE_FIRE = r"(?:妖火术?|faerie_?fire)"
_SHATTER = r"(?:粉碎音波|shatter)"
_BARD_SPELL = re.compile(rf"{_MOCKERY}|{_HEALING_WORD}|{_FAERIE_FIRE}|{_SHATTER}", re.IGNORECASE)
_BARD_FEATURE = re.compile(
    r"(?P<cutting_words>尖刻嘲弄|cutting_?words)|(?P<bardic_inspiration>诗人激励|bardic_?inspiration)"
    r"|万事通|jack_?of_?all_?trades", re.IGNORECASE,
)
_SHAPE = r"(?:荒野形态|野性变身|wild_?shape)"
_RESURGENCE = re.compile(r"荒野复苏|wild_?resurgence", re.IGNORECASE)
_AID = r"(?:大地之助|land['’]?s_?aid)"
_SHILLELAGH = r"(?:橡棍术?|shillelagh)"
_WISP = r"(?:星辰微光|星光微曳|starry_?wisp)"
_FROST = r"(?:冷冻射线|冰冻射线|ray_?of_?frost)"
_WAVE = r"(?:雷鸣波|thunderwave)"
_MOON = r"(?:月华(?:之光|光柱|术)?|月光柱|moonbeam)"
_CHANGE_FORM = r"(?:化身[为成]?|变身[为成]?|变成|变为|切换[为到])"
_DRUID = re.compile(
    rf"{_SHAPE}|{_RESURGENCE.pattern}|{_AID}|{_SHILLELAGH}|{_WISP}|{_FROST}|{_WAVE}|{_MOON}"
    rf"|荒野(?:次数|变身|伙伴)|兽形|恢复人形|变回人形|{_CHANGE_FORM}(?:巨狼蛛|狼)"
    r"|狼(?:蛛)?(?:撕|噬)?咬|wolf_?bite|wolf_?spider_?bite|力场|钝击|尖刺生长|spike_?growth", re.IGNORECASE,
)
SUPPORT_SPELLS = frozenset({"bless", "healing_word", "cure_wounds"})
READY_CANTRIPS = ("fire_bolt", "sacred_flame", "eldritch_blast", "vicious_mockery", "starry_wisp", "ray_of_frost")
_FEATURES = {
    "second_wind": r"(?:回气|重振精神|second_?wind)(?:恢复生命值|疗伤|自疗)?",
    "action_surge": r"(?:动作如潮|action_?surge)",
}
_ACTION_LEAD = r"(?:我|想|要|先|现在|请|直接|立刻|立即|再次?|尝试|试着|原地)*"
_LANDMARK_MOVE = re.compile(rf"{_ACTION_LEAD}(?:前往|走到|走向|走进|进入|回到|返回|去|移动到|靠近|走近)(.+)")
_HIDE = "隐匿|潜行|躲藏|躲藏?起来|藏起来|隐藏自己"
_DASH = "疾走|疾跑|冲刺"
_DISENGAGE = "撤离|脱离接触"
_MANEUVER_WORDS = rf"附赠|灵巧动作|{_HIDE}|{_DASH}|{_DISENGAGE}"
_MANEUVER = re.compile(
    rf"{_ACTION_LEAD}(?:使用|用|发动|消耗|选择)?"
    r"(?:(?P<bonus>附赠(?:动作)?|灵巧动作)|普通动作|动作)?[:,]?(?:进行|执行|使用|来)?(?:一次)?"
    rf"(?:(?P<hide>{_HIDE})|(?P<dash>{_DASH})|(?P<disengage>{_DISENGAGE}))"
    r"(?:动作|一下|一次)?"
)
_ACTIONS = {
    "unlock": "解锁|开锁|打开.{0,5}门锁",
    "open": "打开|推开|开启|拉开|开(?=.{0,8}门)|推(?=门)",
    "pull": r"拉动|拨动|扳动|扳下|拉下|拨开|拉(?!杆|开)|扳(?!手)|拨(?!杆)",
    "take": "拿起?|取走?|捡回|拾回|回收|捡起?|拾起|拾取?|抓起?|勾起?|提起|拎起|带回|够到|捞起?",
}
_MODES = {"enter_turn_based": "进入|切到|切换到|开启|开始|打开",
          "exit_turn_based": "退出|关闭|结束|离开|取消"}
_SPIRIT = r"(?:灵体武器|spiritual_?weapon)"
_ALLY_ROLE = r"(?:(?:我的?)?(?:战友|队友|同伴|盟友))"
_ALLY_MENTION = rf"(?:{_ALLY_ROLE}|顾砚|沈清和|夜雀|江弦|ally)"
_DELEGATE = rf"(?:让|叫|命令|指挥|指使|派|操控|控制)(?!{_SPIRIT}|法[师术]之手|mage_?hand|它|手|那只手)"
_CURE = r"(?:疗伤术|治疗术|cure_?wounds)"
_BLESS = r"(?:祝福术|bless)"
_SUPPORT = rf"(?:{_CURE}|{_BLESS}|{_HEALING_WORD}|{_RESTORE}|{_FAITH}|{_HANDS}|{_STRIDER}|{_AID})"
_COMPANION = re.compile(rf"{_ALLY_MENTION}|{_DELEGATE}|协助|干扰|稳定(?!瞄准)|救援|{_SUPPORT}", re.I)
_STANCES = {"均衡": "balanced", "护卫": "guard", "进攻": "aggressive"}
_BRAZIER = re.compile(r"火盆|炭盆|墓盆|brazier", re.IGNORECASE)
_FIRE_BOLT = r"(?:火焰箭|《火焰箭》|「火焰箭」|fire_?bolt)"
_IGNITE = r"(?:点燃|点亮|引燃|重新点燃)"
_IGNITION_COORD = re.compile(rf"{_FIRE_BOLT}(?:远程)?{_IGNITE}(?:坐标|[-(\[\d])", re.IGNORECASE)
_AIM = r"(?:稳瞄|稳定瞄准|steady_?aim)"
_GRAB = r"(?:擒抱|擒住|抓住|抱住|擒拿)"
_LET_GO = r"(?:放开|松开|松手|解除擒抱)"
_DRAG = r"(?:拖着|拖动|拖行|拖拽|拖带)"
_WRESTLE = rf"(?:{_GRAB}|{_LET_GO}|挣脱|{_DRAG})"
_BONUS_LEAD = rf"{_ACTION_LEAD}(?:(?:使用|用|消耗)?附赠(?:动作)?(?:来)?)?"
_DENY = re.compile(
    r'不(?:要|想|能|会|打|准备|动手|攻|施|拿|用|开|拉|碰|使|放|去|捡|移动|走|进入|结束|休|切换|再|急|是|必|做)'
    r'|(?<!分)别|没有(?:用|拿|施|打)|禁止|取消施法|如果|假如|假装|假设|能否|能不能|考虑|想知道|问问|说(?!话声)'
    r'|准备(?:施|使用)|命令(?!灵体武器)|[?？]|吗[。!！]?$|(?:告诉|询问|让)哥布林|喊道|问道|查看|看看|看了看|回顾|怎么|如何'
    r'|介绍|规则|说明|能做什么|打算|观察|描述|[「“"]|放弃(?!专注)|躲开.{0,8}攻击|(?:哥布林|敌人).{0,6}攻击我'
)
_HAND_REFERENCE = re.compile("控制(?:它|手|那只手)|操控(?:它|手|那只手)|让它|让手|指挥它|那只手|魔法手|操纵它")
_HAND_LEAD = (rf"(?:(?:使用|用|让|操控|控制|施放|施展|释放|召唤|指挥|重新)*(?:法[术师]之手|mage_hand|magehand)"
              rf"|{_HAND_REFERENCE.pattern})(?:来|去|帮我)?")
_HAND_DROP = r"(?:放下|放在|放到|丢下|松开|放开|放回|送回)"
_ILLUSION_DOOR = re.compile(r"(?:在|到)([^,，。()]{1,24}?门)(?:口|边|前|旁|外|后)")
_OIL = re.compile("灯油|油迹|油渍|油洼|油面|地上的油|地面上的油")
_DRINK = r"(?:喝下?|饮用|饮下?|服用|服下)"
_POTION_USE = re.compile(rf"喂|(?<!叱){_DRINK}")
_PROGRESSION = re.compile(
    rf"升级|升[到至]?{_N}级|升[到至][^,。;]{{0,8}}级|属性提升|专长|同调|level_?up|attune_?item|ability_?score_?improvement",
    re.IGNORECASE,
)
_PRIMARY_ABILITY = {
    "barbarian": "str", "fighter": "str", "paladin": "str",
    "ranger": "dex", "rogue": "dex", "monk": "dex",
    "cleric": "wis", "druid": "wis", "wizard": "int",
    "bard": "cha", "sorcerer": "cha", "warlock": "cha",
}
_SHOVE = r"(?:推倒|推退|推开|推进|推入|推到|推至|推撞|击退)"
MONK_FEATURES = ("martial_arts", "flurry_of_blows", "patient_defense", "step_of_the_wind")
_DEFLECT = re.compile(r"拨挡|拨档|格挡攻击|偏转攻击|反制|deflect_?(?:attacks|redirect)|pass_?(?:deflect|redirect)", re.I)
_MONK = re.compile(
    rf"武艺|疾风连击|散打技法|扰乱|推击|击倒|坚毅防御|疾步如风|奇异代谢|专注点|点专注|{_DEFLECT.pattern}"
    rf"|附赠.*(?:徒手|拳|{_GRAB}|{_SHOVE})|{'|'.join(MONK_FEATURES)}", re.I,
)
_FOCUS_COST = r"(?:消耗|花费|耗费|花|耗|用|使用)?[1一]点(?:武僧)?专注点?"
_TECHNIQUES = {"击倒": "topple", "扰乱": "addle", "推击": "push", "击退": "push", "推退": "push", "推": "push"}
_TECHNIQUE = "(?:" + "|".join(_TECHNIQUES) + ")"
_PUSH_DISTANCE = re.compile(r"(?<![\d.一二两三四五六七八九十])(?:(15|十五|10|十|5|五)(?:英?尺|ft)|([123一二两三])格)$", re.I)
_RAY = r"(?:灼热射线|scorching_?ray)"
SORCERER_FEATURES = ("innate_sorcery", "create_spell_slot", "convert_spell_slot")
_INNATE = r"(?:天生魔力|innate_?sorcery)"
_BURNING_HANDS = r"(?:燃烧之手|burning_?hands)"
_METAMAGIC = re.compile(
    r"(?:使用|用|发动)?(?:超魔(?:法术)?[:,]?)?"
    r"(?:(?P<quickened>瞬发|quickened(?:_?spell)?)|(?P<heightened>极效|heightened(?:_?spell)?))"
    r"(?:法术(?!之手))?[:,]?", re.I,
)
_SAVE_AREAS = ("burning_hands", "grease", "web", "entangle", "shatter", "fireball")
_SAVE_SINGLES = ("hold_person", "sacred_flame")
_META_SPELLS = (*_SAVE_AREAS, *_SAVE_SINGLES, "fire_bolt", "mage_hand", "minor_illusion", "magic_missile",
                "scorching_ray", "ray_of_frost", "dispel_magic")
_META_NAMES = "|".join((
    "燃烧之手", "法术之手", "冰冻射线", "解除魔法",
    *(DEFAULT_RULES.spells[key].zh for key in _META_SPELLS if key not in ("burning_hands", "dispel_magic")),
    *(key.replace("_", "_?") for key in _META_SPELLS),
))
_MAKE_SLOT = r"(?:创造|创建|制造|造出|生成|造)"
_SPEND = r"(?:消耗|耗费|花费|使用|用|花|耗|以)"
_SORCERER = re.compile(
    rf"{_INNATE}|{_BURNING_HANDS}|{_METAMAGIC.pattern}|超魔|天生魔法|魔力之源|术法点|点术法|术法本源"
    rf"|造位|化位|转点|化点|{_MAKE_SLOT}.{{0,8}}?(?:法术位|契约位|环位)|(?:法术位|环位)(?:转|换|化)"
    r"|(?:孪生|双生|远距|延长|谨慎|精妙|隐微|强化|求准)法术"
    r"|font_?of_?magic|sorcery_?points?|metamagic|(?:create|convert)_?spell_?slot|heightened_?target", re.I,
)
_CONE_DIRECTIONS = {
    "北": "n", "上": "n", "东北": "ne", "右上": "ne", "东": "e", "右": "e", "东南": "se", "右下": "se",
    "南": "s", "下": "s", "西南": "sw", "左下": "sw", "西": "w", "左": "w", "西北": "nw", "左上": "nw",
}
_TRAP = r"(?:机械)?(?:绊索(?:陷阱)?|陷阱)"
_SEARCH = re.compile(
    rf"{_ACTION_LEAD}(?:仔细|认真|小心)?(?:搜索|搜查|搜寻|排查|检查|调查|寻找|察觉)(?:一下)?"
    rf"(?:(?:周围|四周|附近|周边|这里|地面)(?:的?(?:隐藏的?)?{_TRAP})?|(?:隐藏的?)?{_TRAP})"
)
_SHORT_REST = r"(?:短休息?|短暂休息)(?:[一1]小时)?(?:一下|一次)?"
_REST_LEAD = r"(?:我|在这里|在此|原地|就地|现在|进行|来|想|先|要|一次|一下|休整)*"
_READY = re.compile(
    rf"{_ACTION_LEAD}预备(?:动作[:,]?)?(?:一次)?(?:使用|用|(?P<cast>施放|释放))?(?P<label>[^,:]{{1,24}}?)"
    r"(?P<attack>攻击|射击)?,?(?:当|如果|一旦|只要)?有?(?:敌人|敌方生物|敌对生物|敌方单位|敌军)"
    r"(?:(?P<near>靠近我?|近身|贴身|进入(?:我的?)?近战(?:攻击|触及)?范围内?)"
    r"|现身|出现|进入(?:我的?)?(?:视野|视线|射程|正常射程)(?:内)?)"
    r"时?(?:,?(?:我)?(?:就|便|则|立即|立刻)(?P<response>挥砍|挥击|砍|刺击|射击|攻击|反击|施放|释放|投掷))?"
)
CONTROLS = {"dnd5e_end_turn": "end_turn"}


def _number(s):
    return int(s) if s.isdecimal() else _NUMBERS[s]


def _label_index(rows):
    """Literal spellings, including unavailable identities. Preserve ties at the best rank."""
    index = {}
    for key, row in rows.items():
        aliases = row.get("aliases")
        legacy = () if aliases else _NAMES.get(key, _ZONE_ALIASES.get(key, ()))
        for rank, labels in enumerate(((row.get("name"), key), aliases, legacy)):
            if not isinstance(labels, (list, tuple)):
                continue
            for raw in labels:
                if not isinstance(raw, str) or not raw.strip():
                    continue
                label = re.sub(r"\s+", "", normalize("NFKC", raw))
                # A generic noun or a command in the seed's aliases must not
                # bind an arbitrary fixture, including as a movement landmark.
                if rank and row.get("kind") == "brazier" and label in ("火盆", "炭盆", "熄灭火盆"):
                    continue
                if label not in index or index[label][0] > rank:
                    index[label] = (rank, [])
                best, keys = index[label]
                if rank == best and key not in keys:
                    keys.append(key)
    return {label: keys for label, (_, keys) in index.items()}


def _mentions(text, rows):
    """Consume longer spans first (铁木门 contains 木门), never discard distinct mentions."""
    index = _label_index(rows)
    hits = {}
    for label in sorted(index, key=len, reverse=True):
        if label in text:
            for key in index[label]:
                hits.setdefault(key, label)
            text = text.replace(label, " ")
    return hits


def _actor_rows(state):
    # Templates reserve their names but never authorize an action. A live actor
    # supersedes its own template, including metadata restored from an old save.
    rows = {key: row for encounter in state.get("encounters", {}).values()
            for key, row in encounter.get("spawn_actors", {}).items()}
    rows.update(state["actors"])
    return rows


def object_rows(state):
    return {**state["objects"], **{e["id"]: e for e in state["grid"].get("edges", ())}}


def _relative_point(text, origin):
    if re.search("自己脚|我(?:的)?(?:脚下|脚边|身边|这里|这儿|身旁)|原地|放回来|带回来|放到身边", text):
        return tuple(origin)
    match = _OFFSET.search(text)
    if match:
        direction, n, unit = match.groups()
        steps = _number(n)
        if unit.endswith("尺"):
            if steps % 5:
                return None
            steps //= 5
        return tuple(v + d * steps for v, d in zip(origin, _DIRECTIONS[direction]))
    return None


def named_targets(text, rows):
    return list(_mentions(re.sub(r"\s+", "", text), rows))


def unique(keys):
    return keys[0] if len(keys) == 1 else None


_GENERIC_ENEMIES = frozenset({"敌人", "哥布林", "怪物", "守卫", "对方", "它", "他", "目标"})
_BARE_ENEMY_FILLERS = frozenset({
    "我", "现在", "先", "再", "继续", "想", "要", "请", "帮我", "直接", "立刻", "马上", "尝试", "试试",
    "用", "使用", "施放", "施展", "释放", "把", "将", "向", "对", "对着", "朝", "朝着", "往", "挥", "挥击", "挥杖", "在",
    "攻击", "偷袭", "打", "打向", "打击", "砍", "砍向", "刺", "刺向", "捅", "射击", "射向", "射", "敲打", "扔", "扔向", "砸", "砸向", "投掷", "抛", "瞄准",
    "敲击", "锤击", "挥动", "挥舞", "猛砸", "刺击", "一下",
    "靠近", "走近", "前往", "走到", "走向", "移动到", "泼", "泼洒", "泼在", "泼向", "倒", "倒在", "洒", "点燃",
    "一环", "二环", "三环", "1环", "2环", "3环", "升环",
    "随身", "我的", "灯油瓶", "灯油", "油瓶", "脚下", "脚边", "身上", "附近", "旁边", "身边", "面前", "跟前", "最近", "眼前",
    "的", "那只", "那个", "那名", "这只", "这个", "这名", "一只", "一名", "橡木短棍", "飞刀", "武器", "法术之手",
})


def _normalize_enemy_refs(text):
    # Strip spaces and normalize bracketed/numbered enemy qualifiers before binding.
    # Preserve role-vs-ordinal conflicts so "哥布林哨兵1号" can never silently bind to "斥候甲".
    compact = re.sub(r"\s+", "", text)
    compact = re.sub(r"[（(]([甲乙丙丁戊己庚辛壬癸])[）)]", r"\1", compact)
    num_pat = r"([一二两三四五六七八九十0-9]+)"

    def to_cn(raw):
        return {"1": "一", "2": "二", "两": "二", "3": "三", "4": "四", "5": "五"}.get(raw, raw)

    def numbered(match):
        raw = next(g for g in match.groups() if g)
        label = to_cn(raw) + "号哥布林"
        role = re.search("斥候|哨兵", match[0])
        if role and not any(role[0] in aliases and label in aliases for aliases in _NAMES.values()):
            return match[0]
        return label

    noun = r"(?:(?:哥布林)?(?:斥候|哨兵)|哥布林)"
    compact = re.sub(
        rf"第{num_pat}[只个名位]?{noun}|{noun}第{num_pat}[只个名位]?|"
        rf"{num_pat}号{noun}|{noun}{num_pat}号|{noun}{num_pat}(?![,，0-9])",
        numbered,
        compact,
    )
    return compact


def _area_clause(clause, location):
    """Accept one complete location, either a literal point or a bound creature's square."""
    lead = r"(?:我|现在|先|再|请|直接|立刻|尝试|帮我)*"
    level = rf"(?:(?:升环(?:到|至)?)?{_N}环(?:法术位)?(?:施放|施展|的)?)?"
    cast = rf"(?:使用|用|施放|释放|施展|施法|放|把|将)?{level}(?:油腻术|grease|蛛网术|web)"
    aim = r"(?:施放在|释放在|放在|放到|覆盖|选点|在|向|对|往|到)?"
    return bool(re.fullmatch(rf"{lead}(?:{cast}{aim}{location}|{aim}{location}{cast})", clause, re.IGNORECASE))


_ENEMY_NOUN = "(?:" + "|".join(map(re.escape, sorted(_GENERIC_ENEMIES))) + ")"
_ENEMY_LABEL = rf"(?:在)?(?:最近|眼前|面前|身边|旁边)?的?(?:[那这一][只个名])?{_ENEMY_NOUN}"


def _spell_creature_clause(clause, spell):
    # After binding names and locations, require the creature to occupy the
    # direct target slot. Equipment and environmental nouns have no implicit owner target.
    target = _ENEMY_LABEL
    if spell in ("油腻术", "蛛网术"):
        return _area_clause(clause, rf"{target}的?脚下")
    if spell == "火焰箭":
        target += r"(?:脚下的?(?:灯油|油迹|油渍|油洼|油面)|身上的?灯油)?"
    cast = rf"(?:使用|用|施放|释放|施展)?(?:升环)?(?:{_N}环)?{re.escape(spell)}"
    if "点燃" in clause and spell != "火焰箭":
        return False
    aim = r"(?:攻击|打击|打向|打|射向|瞄准|点燃|对着|朝着|向|对|朝|往)?"
    lead = r"(?:(?:我|现在|先|再|继续|想|要|请|帮我|直接|立刻|马上|尝试|试试))*"
    return bool(re.fullmatch(rf"{lead}(?:{cast}{aim}{target}|{aim}{target}{cast})", clause))


def _target_action(text):
    """Classify the non-spell target action ONCE on the original clause so target
    validation and command dispatch always agree (no duplicate verb tables)."""
    if re.search("灯油|油瓶", text) and re.search("泼|倒|洒|扔|掷|砸", text):
        return "throw" if re.search("扔|掷|砸", text) else "pour"
    # Target identity belongs to TargetRef. The verb works for any spawned
    # creature, while 打开 remains an object interaction.
    if re.search(r"射击|射向|弓\s*射", text):
        return "shoot"
    if re.search("攻击|偷袭|刺向|刺击|砍|捅|挥击|挥杖|打(?!开)", text) or (
            re.search(_WEAPONS["mace"], text) and re.search("砸|敲击|锤击", text)):
        return "attack"
    return None


def _direct_reference(compact, spell, actor_weapons, action, weapon_names):
    """Verify the entire clause decomposes cleanly into known action/spell/weapon words
    plus exactly one enemy reference in a valid target role (either direct creature target
    or explicit oil-pour/fire-bolt location anchor). Equipment/possessed-object suffixes
    like '的武器'/'的匕首'/'的灯油瓶' never degrade into targeting the owner."""
    if action in ("shove", "scorching_ray", "grapple", "spiritual_weapon", "weapon_target", "hunters_mark",
                  "eldritch_blast", "hex", "vicious_mockery"):
        # These grammars already isolate each individual creature argument.
        return bool(re.fullmatch(_ENEMY_LABEL, compact))
    cleaned = compact.rstrip("。！!，,")
    if spell:
        return _spell_creature_clause(cleaned, spell.zh)
    tokens = set(_BARE_ENEMY_FILLERS)
    for base in actor_weapons:
        if pattern := weapon_names.get(base):
            tokens.update(pattern.split("|"))
    vocab = sorted(tokens | _GENERIC_ENEMIES, key=len, reverse=True)
    rest = cleaned
    refs = 0
    while rest:
        tok = next((w for w in vocab if w and rest.startswith(w)), None)
        if tok is None:
            return False
        if tok in _GENERIC_ENEMIES:
            tail = rest[len(tok):]
            if (action in ("attack", "throw") and tail
                    and not re.fullmatch(r"(?:身上|(?:发起)?(?:攻击|偷袭|打击|挥击|射击))", tail)):
                return False
            if action == "pour" and tail and not re.fullmatch(r"(?:的)?(?:脚下|脚边|身边|位置|所在|处)", tail):
                return False
            refs += 1
        rest = rest[len(tok):]
    return refs == 1


_ZONE_ALIASES = {
    "entry_stairs": ("石阶", "台阶"),
    "cellar_hall": ("门厅", "大厅"),
    "guard_alcove": ("偏室", "守卫室"),
    "altar_vault": ("祭坛", "密室"),
    "lever_cage": ("机关间", "铁栏后"),
}


_LOOK_QUERY = re.compile(
    r"(?:观察|环顾|看看|查看|看一看|打量)(?:一下)?(?:四周|周围|周边|环境|现场)"
    r"|(?:有|还有)(?:什么|哪些)(?:地方|区域|路|出口|门)(?:能走|可以走|能去|可走|可去)"
    r"|(?:能|可以)(?:去|走到|走向|前往)(?:哪里|哪儿|哪些地方)"
    r"|(?:我|自己)(?:现在|当前|目前)?在(?:哪(?:里|儿|一格|个位置|个区域)?|什么(?:地方|位置))"
)
_ACTION_MIX = re.compile(
    rf"狂暴|鲁莽|标枪|{_THROW}|{_FOG}|"
    r"预备|短休|生命骰|搜索|搜查|解除|拆除|蛛网|绊索|陷阱|"
    rf"{_SHOVE}|{_DRINK}|{_RAY}|{_WRESTLE}|{_AIM}|{_SPIRIT}|"
    r"攻击|施放|施展|使用|打开|解锁|拨动|拉动|扳动|拿起|取走|放下|泼洒|点燃|进入回合|退出回合|结束回合|休息|移动|走到|前往"
)


def _normalize(text):
    # Machine IDs are opaque. Unicode folding applies only to human language.
    if text.startswith("dnd5e_"):
        return text
    normalized = normalize("NFKC", text).strip()
    return "" if normalized.startswith("dnd5e_") else normalized


M25_SPELLS = {
    "hypnotic_pattern": r"(?:催眠图纹|hypnotic_?pattern)",
    "haste": r"(?:加速术|haste)",
    "revivify": r"(?:回生术|revivify)",
}
_HASTE_SOURCE = r"加速术?的?(?:额外)?动作"
_M25 = re.compile(
    r"(?P<cunning_strike>诡诈打击|cunning_?strike)"
    rf"|(?P<haste_action>{_HASTE_SOURCE}|haste_?action|action_source)"
    r"|(?P<shake_awake>摇醒|shake_?awake)"
    r"|(?P<tactical_shift>战术转移|tactical_?shift|shift_to|回气|重振精神|second_?wind)"
    r"|(?P<ring>戒指|ring_?of_?protection)|"
    + "|".join(f"(?P<{key}>{label})" for key, label in M25_SPELLS.items()), re.IGNORECASE,
)


def m25_clause(state, text):
    """Inspect the whole order before look/control dispatch or splitting off a tail."""
    if (state.get("meta") or {}).get("m25_rules") is True:
        match = _M25.search(re.sub(r"\s+", "", normalize("NFKC", text)))
        return match.lastgroup if match else None
    return None


M26_SPELLS = {
    "lightning_bolt": r"(?:闪电束|lightning_?bolt)",
    "silence": r"(?:沉默术|silence)",
    "spike_growth": r"(?:荆棘丛生|尖刺生长|spike_?growth)",
    "aid": r"(?:援助术|(?a:(?<![a-z0-9_])aid(?![a-z0-9_])))",
}
_WAND_ID = "wand_of_magic_missiles"
_WAND = r"(?:(?:魔法)?飞弹魔杖|魔杖|wand_?of_?magic_?missiles)"
_M26 = re.compile("|".join(f"(?P<{key}>{label})" for key, label in M26_SPELLS.items()), re.I)


def m26_clause(state, text):
    """Reserve the original order, even when an earlier verb would be executable."""
    if (state.get("meta") or {}).get("m26_rules") is not True:
        return None
    normalized = normalize("NFKC", text)
    compact = re.sub(r"\s+", "", normalized)
    if (re.search(rf"{_WAND}|充能|use_?wand", compact, re.I)
            or re.search(r"(?<![a-z_])(?:wand|charges?)(?![a-z_])", normalized, re.I)):
        return "wand"
    if match := _M26.search(compact):
        return match.lastgroup
    # Preserve the boundary in "cast Aid" without capturing the druid's Land's Aid.
    if re.search(M26_SPELLS["aid"], re.sub(r"land\s*['’]?\s*s\s*_?\s*aid", "", normalized, flags=re.I), re.I):
        return "aid"
    return None


_LONG_WEAPON = r"(?:长剑|长弓|long_?sword|long_?bow)"
_M27_LABEL = re.compile(
    rf"(?:\+1|加[一1]|魔法|普通|plus_?1){_LONG_WEAPON}|{_LONG_WEAPON}(?:\+1|_?plus_?1)"
    rf"|long_?(?:sword|bow)|{_WEAPONS['glaive']}", re.I,
)
_M27 = re.compile(
    r"(?P<cleave>顺劈|cleave)"
    r"|(?P<offhand>迅击|副手|轻型(?:武器)?(?:追加|额外)攻击|nick|off[-_]?hand|light_?attack)"
    r"|(?P<mastery>精通|换备|master(?:y|ies)|长休.*(?:换成|改为))"
    rf"|(?P<weapon>{_M27_LABEL.pattern}|(?:\+[^,。;]{{0,5}}|加[一二三\d]){_LONG_WEAPON}|{_LONG_WEAPON}\+)", re.I,
)


def m27_clause(state, text):
    """Reserve even malformed orders before a control, rest or attack prefix can execute."""
    if not m27_enabled(state):
        return None
    normalized = normalize("NFKC", text)
    compact = re.sub(r"\s+", "", normalized)
    if "精通" in compact:
        return "mastery"
    if match := _M27.search(compact):
        return match.lastgroup
    if re.search(r"(?<![a-z])light(?![a-z])", normalized, re.I):
        return "offhand"
    return None


def _spell_ids(text, rules):
    # New spells have their own exact grammar. The shared rules catalogue
    # must not change old saves' generic verb detection or clause boundaries.
    return [key for key, spell in rules.spells.items()
            if key not in M25_SPELLS and key not in M26_SPELLS
            and (spell.zh in text or key in text or spell.name.casefold() in text.casefold()
            or key == "mage_hand" and "法术之手" in text
            or key == "minor_illusion" and re.search(r"(?:用|施放|施展|释放)幻象(?:制造|造出|变出)", text))]


# A conjunction can describe one stimulus ("木箱并发出声音") or multiple objects.
# Split it only when the right side starts a separate action. Keep the tail verbatim.
_NEXT_ACTION = (r"(?:用|使用|施放|施展|拿|攻击|取|开门|打开|拉动|拨动|走|移动|前往|进入|放下|结束回合|观察|环顾"
                rf"|狂暴|维持狂暴|结束狂暴|鲁莽|{_THROW}|{_FOG}|拾取|捡起"
                r"|预备|短休|短暂休息|(?:仔细)?(?:搜索|搜查|搜寻)|解除|拆除|蛛网术"
                rf"|{_SHOVE}|{_DRINK}|{_RAY}|(?:把|将).{{1,32}}?{_SHOVE}"
                rf"|{_WRESTLE}|{_AIM}|{_SPIRIT}|召唤|指挥|操控"
                rf"|{_MANEUVER_WORDS}|撬|解锁|射击|偷袭"
                r"|发动|开启|回气|重振精神|动作如潮|恢复回合制|继续战斗|回到回合制|起身|站起来"
                rf"|驱散|引导神力|祝福术|疗伤术|{_BARD_SPELL.pattern}|圣火术|曳光弹"
                r"|[向往朝][东西南北左右](?:方|边)?(?:走|移动|退|挪))")
_BOUNDARY = re.compile(
    rf"[。；;！!]+|然后|接着|之后再|随后|接下来|并(?:且)?(?!使?用奥术回想)(?=\s*(?:趁机|立即|立刻|再)?{_NEXT_ACTION})"
    rf"|再(?=\s*(?:{_NEXT_ACTION}|开|拉|放|施|瞬发|极效|燃烧之手))"
)
_EXCLUSION = re.compile(r"除了?|以外|之外|排除|而非|而不是|的同伴|不包括|不含")
_M26_NEXT = re.compile(
    rf"{_ACTION_LEAD}(?:{_NEXT_ACTION}|等待|长休|结束|退出|切换|查看|释放|摇醒"
    r"|关门|关闭|同调|升至|升到|升级|装备|卸下|戴上|点燃|熄灭"
    r"|[对给向为在朝].+?(?:施放|施展|释放|攻击|使用)|dnd5e_)", re.I,
)


def m26_compound(text):
    """Diagnose rejected protected orders only. Lists and costs aren't extra actions."""
    compact = re.sub(r"\s+", "", normalize("NFKC", text))
    if re.search(rf"(?:{'|'.join(_MODES.values())})(?:战斗)?回合制|继续战斗|恢复回合制|回到回合制", compact):
        return True
    lead = re.match(_ACTION_LEAD, compact).end()
    for boundary in re.finditer(r"然后|接着|之后|随后|接下来|再+|并且?|后|且|[。;!,]+", compact):
        if boundary.start() > lead and _M26_NEXT.match(compact, boundary.end()):
            return True
    return False


def m23_clause(text: str) -> bool:
    """Keep prices, effect selectors, explicit beam counts and item identities atomic."""
    compact = re.sub(r"\s+", "", normalize("NFKC", text))
    return bool(_M23_WINDOW.search(compact) or _RESURGENCE.search(compact) or _QUALIFIED_MACE.search(compact)
                or re.search(rf"{_INSPIRATION}|{_INSPIRATION_GAIN}|{_DISPEL}|{_FIREBALL}", compact, re.IGNORECASE)
                or re.search(rf"{_HANDS}.*二十[一二三四五]|{_MAKE_SLOT}[3三]环", compact, re.IGNORECASE)
                or re.search(r"[3三]环(?:法术)?位.*术法点|术法点.*[3三]环", compact)
                or re.search(rf"{_BLAST}|{_REPELLING}", compact, re.IGNORECASE)
                and re.search(r"束|分射|分别|双发|、|和|与|及", compact))


def m24_clause(text: str) -> str | None:
    match = _M24.search(re.sub(r"\s+", "", normalize("NFKC", text)))
    return match.lastgroup if match else None


def _sorcerer_extension(first, tail, connector):
    """Keep a grant and its restrictions together, even if a modifier is invalid."""
    if not tail or not _SORCERER.search(first + tail):
        return False
    # Only inspect the immediate continuation. A later spell can't turn an
    # earlier extra target or payment into an independent order.
    boundary = _BOUNDARY.search(tail, 1)
    fragment = normalize("NFKC", tail[:boundary.start()] if boundary else tail)
    if not _SORCERER.search(first + fragment):
        return False
    if connector.startswith("并") or _METAMAGIC.fullmatch(first) or re.match(
            r"(?:再|并且?|改为|改用)?(?:指定|选择|选定|目标|追加|加上|还有|另一个)", fragment):
        return True
    if re.search(_BURNING_HANDS, fragment, re.I) or _spell_ids(fragment, DEFAULT_RULES) or _sorcerer_feature(fragment):
        return False
    if _SORCERER.search(fragment) or re.match(
            rf"(?:再|改为|改用)?(?:朝|向|往|对|免费|消耗|花费|耗费|获得|得到|恢复|鲁莽|预备|狂暴|"
            rf"(?:用|使用)?(?:{_N}(?:环|点)|术法点|专注点|契约)|{_CELL}|[东西南北左右上下])", fragment):
        return True
    return bool("指定" in first and not re.match(rf"{_ACTION_LEAD}(?:{_NEXT_ACTION}|等待|长休|闪避)", fragment))


def _bard_extension(first, tail, connector):
    """Keep an attached second target, level or payment with the original cast."""
    if not tail or not _BARD_SPELL.search(first + tail):
        return False
    boundary = _BOUNDARY.search(tail, 1)
    fragment = normalize("NFKC", tail[:boundary.start()] if boundary else tail)
    if connector.startswith("并") and _BARD_SPELL.search(first + fragment):
        return True
    if not _BARD_SPELL.search(first):
        return False
    return bool(re.match(
        rf"(?:再|改为|改用)?(?:追加|指定|选定|目标|还有|免费|升环|消耗|花费|(?:用|使用)?{_N}环|{_CELL})", fragment,
    ) or re.match(r"(?:再)?(?:给|为|对|向|在)", fragment) and not re.search(_NEXT_ACTION, fragment))


def _druid_extension(first, tail, connector):
    """Keep an attached heal, damage choice, form or area restriction on its command."""
    if not tail or not _DRUID.search(first + tail):
        return False
    boundary = _BOUNDARY.search(tail, 1)
    fragment = normalize("NFKC", tail[:boundary.start()] if boundary else tail)
    if connector.startswith("并"):
        return bool(_DRUID.search(first + fragment))
    if re.match(r"[朝向往]?[东西南北](?:方|边)?(?:施放|施展|释放|走|移动|前往|攻击)", fragment):
        return False
    return bool(_DRUID.search(first) and re.match(
        rf"(?:再|改为|改用)?(?:指定|选择|目标|追加|还有|治疗|自疗|恢复自己|击退|推退|"
        rf"免费|消耗|花费|升环|(?:用|使用)?{_N}环|力场|钝击|{_CELL}|[朝向往]?[东西南北])", fragment,
    ))


def _companion_extension(first, tail, connector):
    """An appended order, beneficiary or payment cannot leave a cheaper executable prefix."""
    remaining = normalize("NFKC", tail)
    if re.search(rf"{_ALLY_MENTION}|{_DELEGATE}", remaining, re.I):
        return True
    return companion_clause(first) and bool(connector.startswith(("并", "再")) or re.match(
        rf"(?:再)?(?:改为|改成|改用|换成|追加|还有|自己|给|为|对|向|目标|指定|治疗|恢复|解除|免费|"
        rf"消耗|花费|升环|(?:用|使用)?{_N}(?:环|点))", remaining,
    ))


def _brazier_clause(compact):
    return _BRAZIER.search(compact) or (_IGNITION_COORD.search(compact)
                                        and "蛛网" not in compact and not _OIL.search(compact))


def split_clauses(text: str, *, companion=False) -> tuple[str, str | None]:
    """Normalize only the executable human clause. Control IDs stay byte-exact."""
    normalized = _normalize(text)
    if normalized.startswith("dnd5e_") or not normalized:
        return normalized, None
    # Keep a reaction request, second target or competing stance attached so
    # a malformed instruction cannot leave an executable prefix.
    compact = re.sub(r"\s+", "", normalized)
    if (_PROGRESSION.search(compact) or _POTION_USE.search(compact) or m23_clause(compact) or _M24.search(compact)
            or _SMITE.search(compact) or _REBUKE.search(compact) or _DEFLECT.search(compact)
            or _BARD_FEATURE.search(compact) or "姿态" in compact or _brazier_clause(compact)):
        return normalized, None
    # Leading 再 is a fresh attempt ("再撬锁"), not an empty first clause.
    lead = re.match(r"\s*(?:我\s*)?再", text)
    for match in _BOUNDARY.finditer(text, lead.end() if lead else 0):
        head = text[:match.start()].rstrip().rstrip("，,")
        tail = text[match.end():].strip().lstrip("，,").strip()
        # The attack and its consecration, or the condition to remove, form
        # one instruction. A malformed modifier must not authorize the prefix.
        first, next_part = (re.sub(r"\s+", "", part) for part in (head, tail))
        if companion and next_part and _companion_extension(first, next_part, match[0]):
            return normalized, None
        if (_sorcerer_extension(first, next_part, match[0]) or _bard_extension(first, next_part, match[0])
                or _druid_extension(first, next_part, match[0])):
            continue
        # A second strike, technique or payment belongs to the same grant.
        # Even an invalid qualifier must not leave an executable cheaper prefix.
        if (match[0].startswith(("并", "再")) and _MONK.search(first + next_part)
                or _MONK.search(first) and re.match(
                    rf"(?:再)?(?:第[一二三123](?:击|拳)|{_TECHNIQUE}|{_SHOVE}|{_GRAB}|{_FOCUS_COST}|免费|消耗|花费)",
                    next_part)):
            continue
        if (re.search(_HANDS, first, re.IGNORECASE)
                and re.match(rf"(?:只|仅|再|给自己)*(?:解毒|解除|清除|净化|移除|恢复|回复|治疗|消耗|花费|补充|{_N}点)", next_part)):
            continue
        if (re.search(_RESTORE, first, re.IGNORECASE)
                and re.match(r"(?:只|仅|再)*(?:解除|清除|净化|移除|治疗|解毒)", next_part)):
            continue
        # A trailing payment or throwing modifier isn't a second action.
        # Keeping it on the first clause prevents a cheaper or melee fallback.
        if ((_RANGER.search(first) or _WARLOCK.search(first)) and re.fullmatch(
            rf"(?:再|改为)?(?:用|使用|消耗|花费)?(?:免费(?:次数)?|{_N}环{_SLOT_SUFFIX})[。!！]?", next_part,
        )):
            continue
        # Never silently drop a push distance, a conflicting modifier or a
        # chosen check ability while keeping the cast.
        if _WARLOCK.search(first) and re.match(r"(?:击退|推退|推开|指定|选择|斥力|使用斥力)", next_part):
            continue
        if match[0].startswith(("并", "再")) and (
            re.search(_SACRED, first, re.IGNORECASE)
            or "标枪" in first and re.match(_THROW, next_part)
            or re.search("匕首|短刀|短剑|长弓", first) and re.fullmatch(rf"{_THROW}[。!！]?", next_part)
            or re.match(r"(?:发动|开启|使用)?(?:圣化|光耀|转为光耀)", next_part)
        ):
            continue
        # A requested die count, even an invalid one, belongs to this rest.
        if match[0].startswith(("并", "再")) and re.search("短休|短暂休息", first):
            # Check only the next phrase. A later rest cannot supply this
            # one's arguments. Skip a leading 再 in 并再用….
            boundary = _BOUNDARY.search(next_part, 1)
            if re.search("生命骰|奥术回想", next_part[:boundary.start()] if boundary else next_part):
                continue
        # Moving the spiritual weapon and making its attack is ONE bonus
        # action. Keep even an invalid attack attached so it can't become
        # an unintended move-only or cast-only command.
        if (match[0].startswith("并") and tail.startswith("攻击")
                and re.search(_SPIRIT, _normalize(head).replace(" ", ""), re.IGNORECASE)):
            continue
        return _normalize(head), tail or None
    return normalized, None


def devotion_clause(clause):
    compact = re.sub(r"\s+", "", clause)
    return bool(_DEVOTION.search(compact) or _SMITE.search(compact))


def ranger_clause(clause):
    return bool(_RANGER.search(re.sub(r"\s+", "", clause)))


def warlock_clause(clause):
    return bool(_WARLOCK.search(re.sub(r"\s+", "", clause)))


def monk_clause(clause):
    return bool(_MONK.search(re.sub(r"\s+", "", clause)))


def sorcerer_clause(text: str) -> bool:
    return bool(_SORCERER.search(re.sub(r"\s+", "", normalize("NFKC", text))))


def bard_clause(text: str) -> bool:
    compact = re.sub(r"\s+", "", normalize("NFKC", text))
    return bool(_BARD_SPELL.search(compact) or _BARD_FEATURE.search(compact))


def mentions_druid(text: str) -> bool:
    return bool(_DRUID.search(re.sub(r"\s+", "", normalize("NFKC", text))))


def companion_clause(text: str) -> bool:
    return bool(_COMPANION.search(re.sub(r"\s+", "", normalize("NFKC", text))))


def progression_clause(text: str) -> bool:
    return bool(_PROGRESSION.search(re.sub(r"\s+", "", normalize("NFKC", text))))


def potion_clause(text: str) -> bool:
    return bool(_POTION_USE.search(re.sub(r"\s+", "", normalize("NFKC", text))))


def tactical_clause(text: str) -> bool:
    """Include malformed attempts so they cannot be replaced by an unrelated action."""
    compact = re.sub(r"\s+", "", normalize("NFKC", text))
    return bool(_brazier_clause(compact) or "姿态" in compact
                or re.search(r"诗人激励|bardic_?inspiration", compact, re.IGNORECASE))


def is_look(clause):
    return bool(_LOOK_QUERY.search(clause) and not _ACTION_MIX.search(clause) and not tactical_clause(clause)
                and not progression_clause(clause) and not potion_clause(clause) and not m23_clause(clause)
                and not m24_clause(clause)
                and not devotion_clause(clause) and not ranger_clause(clause) and not warlock_clause(clause)
                and not monk_clause(clause) and not sorcerer_clause(clause) and not bard_clause(clause)
                and not mentions_druid(clause))


@dataclass(frozen=True)
class TargetRef:
    names: tuple[str, ...] = ()
    zones: tuple[str, ...] = ()
    coords: tuple[tuple[int, int], ...] = ()
    creature_kind: str | None = None
    nearest: bool = False
    direct: bool = False
    # A surface is explicit. Never infer one when a creature reference fails.
    ground: str | None = None


@dataclass(frozen=True)
class Strike:
    target: TargetRef
    technique: str | None = None
    push_ft: int | None = None


@dataclass(frozen=True)
class ParsedIntent:
    clause: str
    unexecuted_clause: str | None
    action: str | None = None
    target: TargetRef = TargetRef()
    exclusions: tuple[str, ...] = ()
    spell_id: str | None = None
    slot_level: int | None = None
    feature_id: str | None = None
    verb: str | None = None
    point: tuple[int, int] | None = None
    destination_zone: str | None = None
    destination_object: str | None = None
    seconds: int | None = None
    recover_slots: tuple[int, ...] = ()
    weapons: tuple[str, ...] = ()
    throwing: bool = False
    bonus: bool = False
    item_id: str | None = None
    terrain: str | None = None
    ray_targets: tuple[TargetRef, ...] = ()
    drag: bool = False
    path: tuple[tuple[int, int], ...] = ()
    hit_dice: int | None = None
    trigger: str | None = None
    reckless: bool = False
    sacred_weapon: bool = False
    sacred_radiant: bool = False
    amount: int | None = None
    condition: str | None = None
    free: bool = False
    repel: bool = False
    repel_ft: int | None = None
    ability: str | None = None
    strikes: tuple[Strike, ...] = ()
    spend_focus: bool | None = None
    metamagic: str | None = None
    heightened_target: TargetRef | None = None
    direction: str | None = None
    form_id: str | None = None
    damage_type: str | None = None
    shillelagh: bool = False
    damage_targets: tuple[TargetRef, ...] = ()
    heal_self: bool = False
    heal_ally: bool = False
    stance: str | None = None
    feat_id: str | None = None
    ability_increases: tuple[tuple[str, int], ...] = ()
    beneficiary: str | None = None
    target_level: int | None = None
    weapon_instance_id: str | None = None
    beams: tuple[tuple[TargetRef, int], ...] = ()
    dispel_area: str | None = None
    excluded_actor_ids: tuple[str, ...] = ()
    action_source: str | None = None
    charges: int | None = None
    dart_targets: tuple[TargetRef, ...] = ()
    mastery_swaps: tuple[tuple[str, str], ...] = ()


def _ready_args(compact, state, rules):
    """Bind one held attack to a future condition, never to a present target."""
    match = _READY.fullmatch(compact)
    if not match:
        return {}
    label, near = match["label"], bool(match["near"])
    trigger = "hostile_enters_reach" if near else "hostile_visible"
    response = match["response"]
    pc = state["actors"][state.get("player_id", "pc")]
    for key in READY_CANTRIPS:
        spell = rules.spells.get(key)
        if ((spell and label == spell.zh) or (key == "eldritch_blast" and re.fullmatch(_BLAST, label, re.IGNORECASE))
                or (key == "vicious_mockery" and re.fullmatch(_MOCKERY, label, re.IGNORECASE))
                or (key == "starry_wisp" and re.fullmatch(_WISP, label, re.IGNORECASE))
                or (key == "ray_of_frost" and re.fullmatch(_FROST, label, re.IGNORECASE))):
            if near or key not in pc.get("spells", ()) or match["attack"] == "射击":
                return {}
            if response not in (None, "攻击", "反击", "施放", "释放") and not (
                key == "fire_bolt" and response == "射击"
            ):
                return {}
            return {"action": "ready", "trigger": trigger, "spell_id": key}

    # Ranged aliases in old sheets never become public command IDs.
    prefix = re.match(_THROW, label)
    throwing = bool(prefix or response == "投掷")
    if prefix:
        label = label[prefix.end():]
    if match["cast"] or (near or throwing) and match["attack"] == "射击":
        return {}
    if near and throwing:
        return {}
    allowed = ("挥砍", "挥击", "砍", "刺击") if near else ("投掷" if throwing else "射击",)
    if response not in (None, "攻击", "反击", *allowed):
        return {}
    if near and re.fullmatch(_MACE_PLUS, label, re.IGNORECASE):
        return {"action": "ready", "trigger": trigger, "weapons": ("mace",), "weapon_instance_id": "mace_plus_1"}
    if m27_enabled(state) and label in M27_INSTANCES:
        base = M27_INSTANCES[label]
        if throwing or near != (base == "longsword"):
            return {}
        return {"action": "ready", "trigger": trigger, "weapons": (base,), "weapon_instance_id": label}
    attacks = {p["id"]: p for p in pc.get("attacks", ())}
    for key in pc.get("weapons", ()):
        attacks.setdefault(key, rules.weapons.get(key, {}))
    names = []
    for key, profile in attacks.items():
        if key == "unarmed" or ":" in key:
            continue
        if throwing:
            if key not in THROWABLE:
                continue
        elif not profile.get("reach_ft" if near else "range_ft") or not near and key in THROWABLE:
            continue
        if label and (label == profile.get("name") or re.fullmatch(_weapon_names(state).get(key, ""), label)):
            names.append(key)
    if len(names) == 1:
        return {"action": "ready", "trigger": trigger, "weapons": tuple(names), "throwing": throwing}
    return {}


def _lockpick_ref(compact, state):
    """Only a bare pick request may infer a door. Bind explicit names before visibility."""
    tools = r"(?:使用|用|拿出|拿)?(?:我的|随身的?)?盗贼工具"
    pick = rf"(?:(?:{tools})?撬(?:开|动)?|{tools}(?:解锁|开|打开))"
    if re.fullmatch(rf"{_ACTION_LEAD}(?:{pick}(?:门)?锁|{tools}解锁)", compact):
        return TargetRef(direct=True)
    for pattern in (rf"{_ACTION_LEAD}{pick}(?:锁)?(.+?)(?:的?锁|的门锁)?",
                    rf"{_ACTION_LEAD}(?:对|给|为)(.+?)(?:{pick}锁|{tools}解锁)"):
        if match := re.fullmatch(pattern, compact):
            label = match[1]
            rows = object_rows(state)
            door = unique(_label_index(rows).get(label, ()))
            if door and rows[door].get("kind") == "door":
                return TargetRef(names=(door,), direct=True)
    return TargetRef()


def _interaction_ref(compact, state, verb, *, fixed_id=None):
    """Bind the entire object slot, including an optional key. Unknown modifiers
    must not turn an unavailable door or item into a shorter, familiar alias.
    """
    # A specific magic weapon is a vocabulary entry, even on another map.
    # Its presence and visibility are checked only after the order is bound.
    index = {fixed_id: [fixed_id]} if fixed_id else _label_index(object_rows(state))
    if verb == "unlock":
        match = re.fullmatch(
            rf"{_ACTION_LEAD}(?:(?:使用|用|拿)(.+?))?(?:解锁|打开|开锁|开)(.+?)(?:的?锁|的门锁)?", compact,
        )
        if match:
            key, door = match.groups()
            item = unique(index.get(key, ()))
            if door in index and (not key or item):
                return TargetRef(names=tuple(index[door]), direct=True), item
        return TargetRef(), None

    lead = rf"{_ACTION_LEAD}(?:{_HAND_LEAD}(?:隔着?栏杆?|隔着?铁栅栏)?)?"
    op = rf"(?:{_ACTIONS[verb]})"
    if verb == "take" and (points := _POINT.findall(compact)):
        # A square qualifies a named item. It must never be treated as a
        # movement request or authorize an unrelated object on that square.
        if len(points) != 1:
            return TargetRef(), None
        location = rf"(?:位于|在|从)?{_CELL}(?:处|上)?"
        for pattern in (rf"{op}{location}的?(?P<label>.+)", rf"{location}{op}(?P<label>.+)",
                        rf"{op}(?P<label>.+?){_CELL}", rf"(?:把|将){location}的?(?P<label>.+?){op}"):
            if match := re.fullmatch(lead + pattern, compact, re.IGNORECASE):
                names = tuple(index.get(match["label"], ()))
                coords = (tuple(map(int, points[0])),)
                return TargetRef(names=names, coords=coords, direct=bool(names)), None
        return TargetRef(), None
    for pattern in (rf"{lead}{op}(?:一下)?(.+?)(?:一下|起来|回来)?",
                    rf"{lead}(?:把|将)(.+?){op}(?:一下|起来|回来)?"):
        if match := re.fullmatch(pattern, compact, re.IGNORECASE):
            label = match[1]
            if label in index:
                return TargetRef(names=tuple(index[label]), direct=True), None
            if verb == "take" and label in ("灯油", "油瓶"):
                return TargetRef(direct=True, ground="oil"), None
            if verb == "open" and label in ("门", "未上锁的门", "没上锁的门"):
                return TargetRef(direct=True), None
    return TargetRef(), None


def _ally_label(state):
    """Only a saved companion can supply names. Bind even when out of sight."""
    ally = state.get("actors", {}).get("ally")
    if not state.get("companion_id") or not ally or not ally.get("name"):
        return r"(?!)"
    name = re.escape(ally["name"])
    return rf"(?:{_ALLY_ROLE}?{name}|{_ALLY_ROLE}|ally)"


def _actor_list(labels, state):
    """Bind every complete name before visibility filtering. Never drop a bad list member."""
    actor = state.get("player_id", "pc")
    index = _label_index(_actor_rows(state))
    if state.get("companion_id"):
        # In 沈清和和自己 only the second 和 separates the two recipients.
        labels = re.sub(_ally_label(state), "ally", labels)
    names = []
    for label in ([labels] if labels in index else re.split(r"、|,|和|与|以及|及", labels)):
        if label in ("我", "自己", "我自己", "自身", "本人"):
            key = actor
        else:
            key = unique(index.get(label, ()))
        if key not in state["actors"] or key in names:
            return TargetRef()
        names.append(key)
    return TargetRef(names=tuple(names), direct=True)


def _support_ref(compact, state, spell_id, spell):
    # Only Bless defaults to self. A failed name match never becomes a self-cast.
    if spell_id == "healing_word":
        level = rf"(?:升环(?:到|至)?)?{_N}环(?:法术位|位)?"
        lead = rf"(?:帮我)?{_BONUS_LEAD}(?:(?:用|使用|消耗)?{level})?"
        cast = rf"(?:使用|用|施放|释放|施展|来个)?(?:{level}(?:施放|释放|施展|的)?)?{_HEALING_WORD}"
    else:
        lead = r"(?:我|现在|先|再|请|直接|立刻|立即|尝试|帮我)*"
        name = "(?:" + "|".join(map(re.escape, (spell.zh, spell_id, spell.name.replace(" ", "")))) + ")"
        cast = rf"(?:使用|用|施放|释放|施展|来个)?(?:升环)?(?:{_N}环)?{name}"
    healing = spell_id != "bless"
    self_only = r"(?:自疗|回血)" if healing else ""
    if re.fullmatch(lead + cast + self_only, compact, re.IGNORECASE):
        return _actor_list("自己", state)
    before = rf"{lead}(?:给|对|为|向)(.+?){cast}"
    recipient = (r"(?:给|对|为|治疗|治愈)?(.+?)(?:治疗|疗伤|回血)?" if healing else
                 r"(?:施加给|施放给|施放在|给|对|为)?(.+?)(?:身上)?")
    after = lead + cast + recipient
    for pattern in (before, after):
        if match := re.fullmatch(pattern, compact, re.IGNORECASE):
            return _actor_list(match[1], state)
    return TargetRef()


def _slot_cap(state):
    pc = state["actors"][state.get("player_id", "pc")]
    return 3 if pc.get("level", 1) >= 5 else 2


def _pact_default(state, base):
    pc = state["actors"][state.get("player_id", "pc")]
    return 3 if pc.get("class_id") == "warlock" and _slot_cap(state) == 3 else base


def _devotion_support(compact, state):
    """Bind the recipient before interpreting healing points or a condition."""
    actor = state.get("player_id", "pc")
    prefix = rf"{_BONUS_LEAD}(?:(?:给|对|为|向)(?P<who>.+?))?"
    hands = re.fullmatch(
        rf"{prefix}(?:使用|用|发动|施展)?(?P<hands>{_HANDS})(?P<rest>.*)", compact, re.IGNORECASE,
    )
    spell = re.fullmatch(
        rf"{prefix}(?:使用|用|施放|释放|施展)?(?:(?P<level>{_N})环(?:法术位)?(?:施放|释放)?)?"
        rf"(?P<spell>{_FAITH}|{_RESTORE})(?P<rest>.*)", compact, re.IGNORECASE,
    )
    match = hands or spell
    if not match:
        return {}
    label = match["who"]
    rest = match["rest"]
    if not label and (suffix := re.match(rf"(?:给|对|为)?(我自己|自己|自身|本人|{_ally_label(state)})", rest)):
        label, rest = suffix[1], rest[suffix.end():]
    recipient = _actor_list(label or "自己", state)
    if recipient.names != (actor,) and not (state.get("companion_id") and recipient.names == ("ally",)):
        return {}
    args = {"target": recipient}
    if hands:
        args.update(action="use_feature", feature_id="lay_on_hands")
        if hands["hands"] == "圣手解毒":
            return dict(args, verb="cure_poison") if not rest else {}
        if re.fullmatch(r"(?:解毒|(?:解除|清除|净化|移除)中毒(?:状态)?)", rest):
            return dict(args, verb="cure_poison")
        if not rest:
            return dict(args, verb="heal")
        amount = re.fullmatch(r"(?:恢复|回复|治疗|消耗|花费|补充)?([1-9]\d{0,3}|二十[一二三四五]?|十[一二三四五六七八九]?|"
                              r"[一二两三四五六七八九])点(?:生命值?|血量?|HP)?", rest, re.IGNORECASE)
        if not amount:
            return {}
        n = amount[1]
        if "十" in n and not n.endswith("十"):
            return dict(args, verb="heal", amount=_number(n[:-1]) + _number(n[-1]))
        return dict(args, verb="heal", amount=_number(n))
    faith = re.fullmatch(_FAITH, spell["spell"], re.IGNORECASE)
    base = 1 if faith else 2
    level = _number(spell["level"]) if spell["level"] else base
    if not base <= level <= _slot_cap(state):
        return {}
    args.update(action="cast_spell", spell_id="shield_of_faith" if faith else "lesser_restoration", slot_level=level)
    if not rest:
        return args
    if not faith:
        for key, aliases in RESTORABLE.items():
            if re.fullmatch(rf",?(?:并且?)?(?:解除|清除|净化|移除|治疗|解)?(?:{aliases}|{key})(?:状态)?", rest, re.IGNORECASE):
                return dict(args, condition=key)
    return {}


def _sacred_args(compact, state, rules):
    """Both activating Sacred Weapon and selecting Radiant bind to a single strike."""
    if re.fullmatch(rf"{_ACTION_LEAD}(?:结束|解除|停止|取消)圣化(?:武器)?", compact):
        return {"action": "use_feature", "feature_id": "end_sacred_weapon"}
    activation = r"(?:(?:使用|用|发动|开启|激活)?(?:引导神力[:，,]?)?圣化(?:武器)?(?:,?并且?)?)"
    light = r"(?:(?:,?并且?)?(?:以|转为|改用|使用|用)?光耀(?:伤害)?)"
    names = _weapon_names(state)
    named = "|".join(names.values())
    strike = (rf"(?P<start>{activation})?(?:使用|用)?(?P<pre>{_THROW})?(?P<weapon>{named})"
              rf"(?P<post>,?(?:并且?)?{_THROW}向?)?(?P<light>{light})?"
              r"(?:(?:,?并且?)?(?P<hit>攻击|打击|挥砍|砍向|刺向|刺击|打向))?")
    match = re.fullmatch(rf"{_ACTION_LEAD}{strike}(?P<target>.+)", compact)
    if not match:
        match = re.fullmatch(rf"{_ACTION_LEAD}(?:向|对着?|朝着?)(?P<target>.+?){strike}", compact)
    if not match or not (match["start"] or match["light"]) or match["pre"] and match["post"]:
        return {}
    weapon = unique([k for k, pattern in names.items() if re.fullmatch(pattern, match["weapon"])])
    throwing = bool(match["pre"] or match["post"])
    if not weapon or weapon == "unarmed":
        return {}
    if (throwing and weapon not in THROWABLE) or (not throwing and not match["hit"]):
        return {}
    ref = _target(match["target"], state, "weapon_target", None, rules)
    if not ref.direct or len(ref.coords) > 1:
        return {}
    return {"action": "attack", "target": ref, "weapons": (weapon,), "throwing": throwing,
            "sacred_weapon": bool(match["start"]), "sacred_radiant": bool(match["light"])}


def _turn_undead_ref(compact, state):
    use = r"(?:使用|用|发动|施放|施展|激活)?"
    lead = rf"(?:我|请|现在|先|再|立即|立刻)*{use}"
    channel = r"(?:引导神力[:,]?)?"
    undead = r"(?:不死(?:生物)?|亡灵)"
    feature = rf"(?:引导神力(?:[:,]?驱散)?|{channel}驱散(?:所有|全部)?(?:可见的?)?{undead})"
    if re.fullmatch(lead + feature, compact):
        return TargetRef(direct=True, creature_kind="undead")
    # Explicit selection is disjoint from the generic form. Unknown, duplicate
    # and partially matched targets must never broaden to the whole area.
    for pattern in (rf"(?:我|请|先)?(?:对|向)(.+?){use}{feature}",
                    rf"{lead}{channel}驱散(?:{undead})?:?(.+)", rf"{lead}{channel}(?:把|将)(.+)驱散"):
        if match := re.fullmatch(pattern, compact):
            label = match[1]
            return _actor_list(label[1:-1] if label.startswith("(") and label.endswith(")") else label, state)
    return TargetRef()


def _ground_reference(text, action, spell_id):
    compact = re.sub(r"\s+", "", text).rstrip("。！!，,")
    coord = rf"\({_POINT.pattern}\)|{_POINT.pattern}"
    if spell_id in ("grease", "web"):
        offset = rf"(?:向|往|朝)?[东西南北左右上下](?:方|边)?{_N}(?:格|步|英尺|尺)"
        loc = rf"(?:(?:坐标)?(?:{coord}|\[{_POINT.pattern}\])|我(?:的)?脚下|自己脚下|原地|{offset})"
        return "point" if _area_clause(compact, loc) else "actor"
    if action == "pour":
        loc = rf"(?:{coord}|(?:我(?:的)?)?脚[下边]|原地|地面|地上|地板)"
        if re.fullmatch(rf"(?:我|现在|先|再|请|把|将|用)*(?:我的|随身)?(?:灯油瓶?|油瓶)"
                        rf"(?:泼洒|泼|倒|洒)(?:在|到|向)?{loc}", compact):
            return "point"
        return "actor"
    if spell_id == "fire_bolt" and _OIL.search(text) and not re.search("身上|沾[上着了满]*灯油", text):
        loc = rf"(?:{coord}|我(?:的)?脚[下边]|原地)"
        match = re.fullmatch(
            rf"(?:我|现在|先|再|请)?(?:用|使用|施放|释放|施展)?火焰箭(?:点燃|引燃|攻击|打向|射向|打)?"
            rf"(?:(?P<loc>{loc})的?)?(?:地面?上(?:的)?)?(?:{_OIL.pattern})", compact,
        )
        if match:
            return "point" if match["loc"] else "patch"
        return "actor" if "脚下" in compact else "invalid"
    return None


def _target(text, state, action, spell_id, rules):
    actor = state.get("player_id", "pc")
    pc = state["actors"][actor]
    enemies = {key: row for key, row in _actor_rows(state).items()
               if key != actor and row.get("team") != pc.get("team")}
    coords = tuple((int(x), int(y)) for x, y in _POINT.findall(text))
    compact = _normalize_enemy_refs(re.sub(r"[（(\[]\s*[）)\]]", "", _POINT.sub("", text)))
    # Match locations and actors together. A zone qualifier may be part of a
    # name (密室僵尸), or the zone name itself may contain an actor alias (守卫偏室).
    zones = state.get("zones") or {}
    mentions = _mentions(compact, {**enemies, **zones})
    names = tuple(k for k in mentions if k in enemies)
    hits = tuple(k for k in mentions if k in zones)
    if len(names) == 1:
        compact = compact.replace(mentions[names[0]], "敌人", 1)
    if len(hits) == 1:
        compact = re.sub(re.escape(mentions[hits[0]]) + r"[里内中]?", "", compact, count=1)
    if state.get("encounters") and "守卫" in compact and not names:
        return TargetRef(coords=coords)
    weapons = set(pc.get("weapons", () if pc.get("attacks") else ("unarmed",)))
    if (pc.get("class_id") in ("paladin", "barbarian", "monk")
            or pc.get("class_id") in ("fighter", "ranger") and pc.get("level", 1) >= 5
            and (state.get("meta") or {}).get("m23_rules") is True):
        weapons.add("unarmed")
    weapons.update(entry["id"].split(":")[0] for entry in pc.get("attacks", ()))
    return TargetRef(
        names=names, zones=hits, coords=coords, nearest=bool(re.search("最近|面前|旁边|身边", compact)),
        creature_kind="哥布林" if "哥布林" in compact else None,
        direct=_direct_reference(compact, rules.spells.get(spell_id), weapons, action, _weapon_names(state)),
        ground=_ground_reference(text, action, spell_id),
    )


_TERRAIN = {
    "trap": _TRAP,
    "ember": r"(?:炽热的?|滚烫的?)?炉渣(?:格|区)?",
    "web": r"蛛网(?:术)?(?:的?区域|范围)?",
    "burning_oil": r"(?:正在)?燃烧(?:中)?的?灯油|着火的?灯油|灯油火区|火区",
    "grease": r"油腻术(?:的?区域|范围)?",
    "shallow_water": r"浅水(?:区|区域)?",
}
_CELL = rf"(?:坐标)?(?:\({_POINT.pattern}\)|\[{_POINT.pattern}\]|{_POINT.pattern})"
_DISPEL_AREAS = {
    "web": r"蛛网术?", "fog_cloud": _FOG, "moonbeam": _MOON, "grease": r"油腻术",
    "entangle": _ENTANGLE, "spiritual_weapon": _SPIRIT, "faerie_fire": _FAERIE_FIRE,
    "spirit_guardians": _GUARDIANS,
    "area": r"魔法效果|魔法区域|法术效果|区域",
}


def _m24_args(compact, subject, state, rules):
    """Bind one complete item or self-cast order, including any named exemption."""
    if (state.get("meta") or {}).get("m24_rules") is not True or subject == "counterspell":
        return {}
    if subject == "shield_plus_1":
        match = re.fullmatch(
            rf"{_ACTION_LEAD}(?:(?P<take>{_ACTIONS['take']})|(?P<equip>装备|举起|戴上|穿戴)"
            rf"|(?P<unequip>卸下|取下|收起)){_SHIELD_PLUS}", compact, re.IGNORECASE)
        if not match:
            return {}
        return {"action": "interact_object", "verb": match.lastgroup, "target": TargetRef(names=(subject,), direct=True)}

    if re.search(_DISPEL, compact, re.IGNORECASE):
        args = _tier_spell_args(compact, state, rules)
        return args if args.get("dispel_area") == "spirit_guardians" else {}
    spell = rf"(?:{_GUARDIANS}|《{_GUARDIANS}》)"
    if re.fullmatch(rf"{_ACTION_LEAD}(?:结束|停止|解除|放弃|取消)(?:对)?{spell}(?:的?专注)?", compact, re.IGNORECASE):
        return {"action": "end_concentration", "spell_id": "spirit_guardians"}
    # Party identity is fixed at creation. Protecting an ally must not probe
    # their current location, health or visibility.
    cast = r"(?:施放|施展|释放|开启|使用|用)"
    slot = rf"(?:升环(?:到|至)?)?({_N})环(?:法术位|位)?"
    match = re.fullmatch(
        rf"{_ACTION_LEAD}{cast}?(?:{slot}(?:{cast}|的)?)?{spell}"
        rf"(?:,?(?:并且?)?(?:保护|排除)(?:自己[和与、])?{_ally_label(state)})?", compact, re.IGNORECASE)
    if not match:
        return {}
    level = _number(match[1]) if match[1] else 3
    if not 3 <= level <= 9:
        return {}
    excluded = ("pc", "ally") if state.get("companion_id") else ("pc",)
    return {"action": "cast_spell", "spell_id": "spirit_guardians", "slot_level": level, "excluded_actor_ids": excluded}


def _m25_spell_args(compact, spell_id, state):
    """Only one literal square or one party member. Never infer a second selector."""
    name = M25_SPELLS[spell_id]
    spell = rf"(?:{name}|《{name}》)"
    if spell_id != "revivify" and re.fullmatch(
            rf"{_ACTION_LEAD}(?:结束|停止|解除|取消|放弃)(?:对)?{spell}(?:的?专注)?", compact, re.IGNORECASE):
        return {"action": "end_concentration", "spell_id": spell_id}
    suffix = _SLOT_SUFFIX if _pact_default(state, None) else r"(?:法术位|位)?"
    slot = rf"(?:升环(?:到|至)?)?(?P<level>[三四五六七八九3-9])环{suffix}"
    cast = rf"(?:施放|施展|释放|使用|用)?(?:{slot}(?:的|施放|施展|释放)?)?{spell}"
    if spell_id == "hypnotic_pattern":
        aim, label = r"(?:在|向|对|往|到)", _CELL
    else:
        aim = r"(?:对|为|向|给)"
        label = _ally_label(state)
        if spell_id == "haste":
            label = rf"(?:自己|我自己|自身|本人|我|pc|{label})"
    target = rf"{aim}(?P<label>{label})"
    match = (re.fullmatch(rf"{_ACTION_LEAD}(?:用|使用){slot}{target},?(?:施放|施展|释放){spell}", compact, re.IGNORECASE)
             or re.fullmatch(rf"{_ACTION_LEAD}{target},?{cast}", compact, re.IGNORECASE)
             or re.fullmatch(rf"{_ACTION_LEAD}{cast}[:,]?{target}", compact, re.IGNORECASE))
    if not match:
        return {}
    args = {"action": "cast_spell", "spell_id": spell_id, "slot_level": _number(match["level"] or "3")}
    if spell_id == "hypnotic_pattern":
        return dict(args, point=tuple(map(int, _POINT.search(match["label"]).groups())))
    key = "ally" if re.fullmatch(_ally_label(state), match["label"], re.IGNORECASE) else "pc"
    return dict(args, target=TargetRef(names=(key,), direct=True))


def _haste_action_args(body, state, rules):
    """Parse only the restricted action. Do not recursively run the general command parser."""
    if re.search(r"附赠|主动作|普通动作|动作如潮|灵巧动作|反应|预备|连击", body):
        return {}
    for verb, pattern in (("dash", _DASH), ("disengage", _DISENGAGE), ("hide", _HIDE)):
        if re.fullmatch(rf"(?:{pattern})(?:动作)?", body):
            return {"action": "combat_maneuver", "verb": verb}
    if _BRAZIER.search(body):
        args = _brazier_args(body, state)
        return args if args.get("action") == "interact_object" else {}
    if match := re.fullmatch(r"(?:(?P<equip>穿戴|装备|举起|戴上)|(?P<unequip>卸下|取下|收起))(?:普通)?盾牌", body):
        return {"action": "interact_object", "verb": match.lastgroup, "target": TargetRef(names=("shield",), direct=True)}
    for verb, op in (("open", _ACTIONS["open"]), ("close", "关闭|关上|关"), ("pull", _ACTIONS["pull"])):
        if match := re.fullmatch(rf"(?:{op})(.+)", body):
            label = match[1]
            keys = () if label == "门" and verb != "pull" else _label_index(object_rows(state)).get(label)
            if keys is not None:
                return {"action": "interact_object", "verb": verb, "target": TargetRef(names=tuple(keys), direct=True)}
    if m27_clause(state, body) == "weapon":
        args = _m27_weapon_args(body, state, rules)
    elif _QUALIFIED_MACE.search(body):
        args = _mace_args(body, state, rules)
    else:
        if m27_enabled(state):
            body = re.sub(r"^以(?=长剑|长弓)", "用", body)
        args = _weapon_args(body, state, rules)
    if args.get("action") == "attack" and not any(args.get(k) for k in ("reckless", "sacred_weapon", "sacred_radiant")):
        return args
    return {}


def _m25_args(compact, subject, state, rules):
    if subject in M25_SPELLS:
        return _m25_spell_args(compact, subject, state)
    if _DENY.search(compact):
        return {}
    if subject == "haste_action":
        match = re.fullmatch(rf"{_ACTION_LEAD}(?:使用|用|消耗)?{_HASTE_SOURCE}[:,]?(?:来|进行|执行)?(.+)", compact)
        if match and (args := _haste_action_args(match[1], state, rules)):
            return dict(args, action_source="haste")
    elif subject == "shake_awake":
        match = re.fullmatch(rf"{_ACTION_LEAD}(?:(?:用|使用)?主动作)?摇醒(.+)", compact)
        if match:
            target = (TargetRef(names=("ally",), direct=True) if re.fullmatch(_ally_label(state), match[1])
                      else _named_creature(match[1], state))
            if target and target.names != ("pc",):
                return {"action": "shake_awake", "target": target}
    elif subject == "tactical_shift":
        match = re.fullmatch(
            rf"{_BONUS_LEAD}(?:使用|用|开启|启动|发动|激活)?(?:战士特性)?{_FEATURES['second_wind']}"
            rf"(?:,?(?:并且?)?战术转移(?:到|至)({_CELL}))?", compact, re.IGNORECASE)
        if match:
            args = {"action": "use_feature", "feature_id": "second_wind"}
            if match[1]:
                args["point"] = tuple(map(int, _POINT.search(match[1]).groups()))
            return args
    elif subject == "ring":
        if "同调" in compact:
            args = _attunement_args(compact, state)
            if args and args["target"].names == ("ring_of_protection",):
                return args
        elif not _HAND_REFERENCE.search(compact) and not re.search(r"法[术师]之手|mage_?hand", compact, re.IGNORECASE):
            ref, _ = _interaction_ref(compact, state, "take")
            if "ring_of_protection" in ref.names:
                return {"action": "interact_object", "verb": "take", "target": ref}
    # Includes Cunning Strike. Only an authenticated host button can select it.
    return {}


def _wand_args(compact, state):
    """Resolve each named allocation once, then keep its position in the volley."""
    wand = rf"(?:{_WAND}|《{_WAND}》)"
    if re.fullmatch(rf"{_ACTION_LEAD}(?:{_ACTIONS['take']}){wand}", compact, re.I):
        return {"action": "interact_object", "verb": "take", "target": TargetRef(names=(_WAND_ID,), direct=True)}
    match = re.fullmatch(
        rf"{_ACTION_LEAD}(?:使用|用){wand}消耗([123一二两三])点?充能(?:,?攻击(.+)|,(.+))", compact, re.I)
    if not match:
        return {}
    charges = _number(match[1])
    targets = []
    if match[2]:
        target = _named_creature(match[2], state)
        if not target:
            return {}
        targets = [target] * (charges + 2)
    else:
        for part in re.split("[、,]", match[3]):
            allocation = re.fullmatch(r"(.+?)(?<!\d)([12345一二两三四五])枚", part)
            if not allocation:
                return {}
            target = _named_creature(allocation[1], state)
            if not target or target in targets:
                return {}
            targets.extend([target] * _number(allocation[2]))
        if len(targets) != charges + 2:
            return {}
    return {"action": "use_wand", "item_id": _WAND_ID, "charges": charges, "dart_targets": tuple(targets)}


def _m26_args(compact, subject, state, rules):
    """Names bind to saved identities. Only the runner decides visibility and eligibility."""
    if subject == "wand":
        return _wand_args(compact, state)
    name = M26_SPELLS[subject]
    spell = rf"(?:{name}|《{name}》)"
    if subject in ("silence", "spike_growth"):
        if re.search(_DISPEL, compact, re.I):
            args = _tier_spell_args(compact, state, rules, areas={subject: spell})
            return args if args.get("dispel_area") == subject and args.get("point") else {}
        if re.fullmatch(rf"{_ACTION_LEAD}(?:结束|停止|解除|取消|放弃)(?:对)?{spell}(?:的?专注)?", compact, re.I):
            return {"action": "end_concentration", "spell_id": subject}
    if subject == "lightning_bolt":
        aim, selector = r"(?:朝|向)", rf"(?:{_CELL}|[东西][南北]?|[南北])"
    elif subject == "aid":
        member = rf"(?:自己|我自己|自身|本人|我|pc|{_ally_label(state)})"
        aim, selector = r"(?:对|给|为)", rf"(?:全队|{member}(?:(?:和|与|、|,|以及|及){member})?)"
    else:
        aim, selector = r"(?:在|向|对)", _CELL
    slot = r"(?:升环(?:到|至)?)?(?P<level>[二两三四五2-5])环(?:法术位|位)?"
    cast = rf"(?:施放|施展|释放|使用|用)?(?:{slot}(?:的|施放|施展|释放)?)?{spell}"
    target = rf"{aim}(?P<label>{selector})"
    match = (re.fullmatch(rf"{_ACTION_LEAD}{target},?{cast}", compact, re.I)
             or re.fullmatch(rf"{_ACTION_LEAD}{cast}[:,]?{target}", compact, re.I)
             or re.fullmatch(rf"{_ACTION_LEAD}(?:用|使用){slot}{target},?(?:施放|施展|释放){spell}", compact, re.I))
    if not match:
        return {}
    base = 3 if subject == "lightning_bolt" else 2
    level = _number(match["level"]) if match["level"] else base
    if level < base:
        return {}
    args = {"action": "cast_spell", "spell_id": subject, "slot_level": level}
    label = match["label"]
    if subject == "aid":
        if label == "全队":
            team = ("pc", "ally") if state.get("companion_id") else ("pc",)
            return dict(args, target=TargetRef(names=team, direct=True))
        target = _actor_list(label, state)
        return dict(args, target=target) if target.names and set(target.names) <= {"pc", "ally"} else {}
    if point := _POINT.search(label):
        return dict(args, point=tuple(map(int, point.groups())))
    return dict(args, direction=_CONE_DIRECTIONS[label])


def _tier_spell_args(compact, state, rules, *, areas=_DISPEL_AREAS):
    """Bind one public selector. An area label is never a raw effect id."""
    dispel = bool(re.search(_DISPEL, compact, re.IGNORECASE))
    spell = _DISPEL if dispel else _FIREBALL
    args = {"action": "cast_spell", "spell_id": "dispel_magic" if dispel else "fireball", "slot_level": 3}
    suffix = _SLOT_SUFFIX if _pact_default(state, None) else r"(?:法术位|位)?"
    slot = rf"[三3]环{suffix}"
    cast = rf"(?:使用|用|施放|施展|释放)?(?:{slot}(?:施放|施展|的)?)?(?:{spell}|《{spell}》)"
    aim = r"(?:在|到|对着?|向|朝着?|往|给)"
    match = (re.fullmatch(rf"{_ACTION_LEAD}(?:(?:使用|用)?{slot})?{aim}(.+?),?{cast}", compact, re.IGNORECASE)
             or re.fullmatch(rf"{_ACTION_LEAD}{cast}[:,]?(?:施放|释放|攻击|打击)?{aim}?(.+)", compact, re.IGNORECASE))
    if not match or compact.count("环") > 1 or _DENY.search(compact):
        return {}
    label = match[1]
    if dispel:
        coords = _POINT.findall(label)
        point = tuple(map(int, coords[0])) if len(coords) == 1 else None
        if point and re.fullmatch(_CELL, label):
            return dict(args, point=point, dispel_area="area")
        for key, pattern in areas.items():
            area = rf"(?:{pattern}|{key})(?:的?区域)?"
            if point and re.fullmatch(rf"(?:{_CELL}的?{area}|{area}(?:在|位于)?{_CELL})", label, re.IGNORECASE):
                return dict(args, point=point, dispel_area=key)
            if key != "area" and re.fullmatch(area, label, re.IGNORECASE):
                return dict(args, dispel_area=key)
    else:
        if re.fullmatch(_CELL, label):
            return dict(args, point=tuple(map(int, _POINT.search(label).groups())))
        label = re.sub(r"的?脚下$", "", label)
    if _POINT.search(label):
        return {}
    target = _actor_list(label, state)
    if not target.direct:
        target = _target(label, state, "weapon_target", None, rules)
    return dict(args, target=target) if target.direct and len(target.names) <= 1 else {}


def _conversion_args(compact):
    """The direction and the exact resource payment are part of the grant."""
    slot = r"(?:[一1]个)?([123一二两三])环(?:法术位|位)"
    for feature, name, gain in (
        ("font_of_inspiration", _INSPIRATION, _INSPIRATION_GAIN),
        ("wild_resurgence_shape", _RESURGENCE.pattern, rf"(?:恢复|回复|换取?)(?:[一1]次)?{_SHAPE}(?:次数)?"),
    ):
        use = rf"(?:发动|使用|用)?(?:{name})[:,]?"
        payment = rf"(?:{_SPEND}|把|将)?{slot},?"
        if match := re.fullmatch(
            rf"{_ACTION_LEAD}(?:{use}{payment}(?:{gain})?|{payment}(?:{use})?{gain})", compact, re.IGNORECASE,
        ):
            return {"action": "use_feature", "feature_id": feature, "slot_level": _number(match[1] or match[2])}
    use = rf"(?:发动|使用|用)?(?:{_RESURGENCE.pattern})[:,]?"
    shape = rf"(?:{_SPEND})?(?:[1一]次)?{_SHAPE},?"
    if re.fullmatch(
        rf"{_ACTION_LEAD}(?:{use}{shape}|{shape}{use})(?:恢复|回复|换取?)(?:[1一]个)?[1一]环(?:法术位|位)",
        compact, re.IGNORECASE,
    ):
        return {"action": "use_feature", "feature_id": "wild_resurgence_slot"}
    return {}


def _area_point_args(compact, spell, state, *, base=1):
    """One explicit grid point. A hidden creature is never a coordinate source."""
    slot = rf"(?:升环(?:到|至)?|升至)?{_N}环(?:法术位)?"
    point = rf"(?:在|向|往|到)?{_CELL}"
    cast = rf"(?:用|使用|施放|施展|释放)?(?:{slot}(?:施放|施展|的)?)?{spell}"
    if not re.fullmatch(
        rf"{_ACTION_LEAD}(?:{point}{cast}|{cast}(?:施放|释放|放)?{point}|(?:用|使用)?{slot}{point}{cast})",
        compact, re.IGNORECASE,
    ):
        return {}
    levels = re.findall(rf"({_N})环", compact)
    level = _number(levels[0]) if levels else base
    if len(levels) > 1 or not base <= level <= _slot_cap(state) or "升" in compact and level == base:
        return {}
    x, y = _POINT.search(compact).groups()
    return {"action": "cast_spell", "slot_level": level, "point": (int(x), int(y))}


def _target_cantrip(compact, state, rules, key, pattern):
    """An exact creature slot. No spell levels, coordinates or fallback target."""
    args = {"spell_id": key}
    if "环" in compact or _POINT.search(compact):
        return args
    cast = rf"(?:使用|用|施放|施展|释放)?(?:戏法)?{pattern}"
    aim = r"(?:向|对着?|朝着?|瞄准)"
    match = (re.fullmatch(rf"{_ACTION_LEAD}{aim}(.+?),?{cast}", compact, re.IGNORECASE)
             or re.fullmatch(rf"{_ACTION_LEAD}{cast}(?:攻击|打击|打向|打|{aim})?(.+)", compact, re.IGNORECASE))
    if not match:
        return args
    target = _target(match[1], state, "weapon_target", None, rules)
    return dict(args, action="cast_spell", target=target) if target.direct else args


def _bard_args(compact, state, rules):
    """Bind one spell, its complete target and its explicit or base level."""
    compact = re.sub(rf"《({_BARD_SPELL.pattern})》", r"\1", compact, flags=re.IGNORECASE)
    if re.fullmatch(
        rf"{_ACTION_LEAD}(?:结束|停止|解除|放弃|取消)(?:(?:对)?{_FAERIE_FIRE}(?:的?专注)?|专注[:]?{_FAERIE_FIRE})",
        compact, re.IGNORECASE,
    ):
        return {"action": "end_concentration", "spell_id": "faerie_fire"}
    if "预备" in compact:
        return _ready_args(compact, state, rules)
    if _DENY.search(compact) or _EXCLUSION.search(compact) or len(_BARD_SPELL.findall(compact)) != 1:
        return {}
    if re.search(_MOCKERY, compact, re.IGNORECASE):
        return _target_cantrip(compact, state, rules, "vicious_mockery", _MOCKERY)
    levels = re.findall(rf"({_N})环", compact)
    if any(not 1 <= _number(level) <= _slot_cap(state) or len(level) != 1 for level in levels):
        return {}
    if re.search(_HEALING_WORD, compact, re.IGNORECASE):
        target = _support_ref(compact, state, "healing_word", rules.spells.get("healing_word"))
        slot = _number(levels[0]) if levels else 1
        if len(target.names) != 1 or len(levels) > 1 or "升" in compact and slot == 1:
            return {"spell_id": "healing_word"}
        return {"action": "cast_spell", "spell_id": "healing_word", "slot_level": slot, "target": target}
    if re.search(_FAERIE_FIRE, compact, re.IGNORECASE):
        return dict(_area_point_args(compact, _FAERIE_FIRE, state), spell_id="faerie_fire")
    return dict(_area_point_args(compact, _SHATTER, state, base=2), spell_id="shatter")


def _lands_aid_args(compact, state, rules):
    """Bind damage and healing independently, never infer an extra recipient."""
    args = {"feature_id": "lands_aid"}
    point = rf"(?:在|向|对)?{_CELL}"
    cast = rf"(?:使用|用|发动|施展|施放|释放)?{_AID}"
    match = re.fullmatch(rf"{_ACTION_LEAD}(?:{point}{cast}|{cast}{point}),?(?P<targets>.+)", compact, re.IGNORECASE)
    if not match or len(_POINT.findall(compact)) != 1:
        return args
    text = match["targets"]
    ally = _ally_label(state)
    heal = rf"(?:治疗|治愈|医治)(?:我自己|自己|自身|我|{ally})|自疗"
    if re.fullmatch(heal, text):
        targets, healing = (), text
    elif attack := re.fullmatch(rf"(?:攻击|打击|伤害)(.+?)(,?(?:并且?|同时|和)(?:{heal}))?", text):
        labels = re.split(r"、|,|和|与|以及|及", attack[1])
        targets = tuple(_target(label, state, "weapon_target", None, rules) for label in labels)
        if not all(ref.direct for ref in targets) or len(set(targets)) != len(targets):
            return args
        healing = attack[2]
    else:
        return args
    ally_heal = bool(healing and re.search(ally, healing))
    return dict(args, action="use_feature", point=tuple(map(int, _POINT.search(compact).groups())),
                damage_targets=targets, heal_self=bool(healing) and not ally_heal, heal_ally=ally_heal)


def _druid_attack(compact, state, rules):
    """A natural attack or an explicitly typed staff strike cannot turn into another weapon."""
    imbued = bool(re.search(_SHILLELAGH, compact, re.IGNORECASE))
    staff = _SHILLELAGH if imbued else rf"(?:{_WEAPONS['quarterstaff']})"
    bite = r"(?P<beast>巨狼蛛|狼)(?:噬咬|撕咬|咬[击向]?)"
    strike = rf"(?:{bite}|{staff}(?P<damage>力场|钝击)?(?:伤害)?)(?:攻击|打击|敲击|击打|打)?"
    match = re.fullmatch(rf"{_ACTION_LEAD}(?:使用|用)?{strike}(?P<label>.+)", compact, re.IGNORECASE)
    if not match or _POINT.search(compact):
        return {}
    target = _target(match["label"], state, "weapon_target", None, rules)
    # Retain the same requested attack for unknown and unseen targets. The
    # refusal must not disclose whether the target exists behind a wall.
    args = {"action": "attack" if target.direct else None, "target": target}
    if match["beast"]:
        weapon = "wolf_bite" if match["beast"] == "狼" else "giant_wolf_spider_bite"
        return dict(args, weapons=(weapon,))
    return dict(args, weapons=("quarterstaff",), shillelagh=imbued,
                damage_type="bludgeoning" if match["damage"] == "钝击" else "force")


def _druid_args(compact, state, rules):
    compact = re.sub(rf"《({_WISP}|{_FROST}|{_SHILLELAGH}|{_WAVE}|{_MOON}|{_AID})》", r"\1", compact, flags=re.IGNORECASE)
    if _RESURGENCE.search(compact) or (re.search(rf"{_SHAPE}|荒野次数|兽形", compact, re.IGNORECASE)
                                     and re.search(r"法术位|槽位|环位|[一二两12]环", compact)):
        return {"feature_id": "wild_resurgence"}
    if re.fullmatch(rf"{_BONUS_LEAD}(?:(?:解除|结束|退出|取消)(?:{_SHAPE}|兽形)|恢复人形|变回人形)", compact, re.IGNORECASE):
        return {"action": "use_feature", "feature_id": "end_wild_shape"}
    if re.fullmatch(
        rf"{_ACTION_LEAD}(?:结束|停止|解除|放弃|取消)(?:(?:对)?{_MOON}(?:的?专注)?|专注[:]?{_MOON})", compact, re.IGNORECASE,
    ):
        return {"action": "end_concentration", "spell_id": "moonbeam"}
    if "预备" in compact:
        return _ready_args(compact, state, rules)
    if _DENY.search(compact) or _EXCLUSION.search(compact):
        return {}
    shape = rf"(?:使用|用|发动|开启)?(?:{_SHAPE}|荒野变身)"
    if match := re.fullmatch(
        rf"{_BONUS_LEAD}(?:{shape}[:,]?{_CHANGE_FORM}?|{_CHANGE_FORM})(狼|巨狼蛛)(?:形态)?", compact, re.IGNORECASE,
    ):
        form = "wolf" if match[1] == "狼" else "giant_wolf_spider"
        return {"action": "use_feature", "feature_id": "wild_shape", "form_id": form}
    if re.search(_AID, compact, re.IGNORECASE):
        return _lands_aid_args(compact, state, rules)
    if re.search(_MOON, compact, re.IGNORECASE):
        move = rf"(?:(?:把|将)?{_MOON}(?:移动|移|挪)|(?:移动|挪动){_MOON})"
        if re.fullmatch(rf"{_ACTION_LEAD}{move}(?:到|至|向)?{_CELL}", compact, re.IGNORECASE):
            return {"action": "move_moonbeam", "spell_id": "moonbeam",
                    "point": tuple(map(int, _POINT.search(compact).groups()))}
        return dict(_area_point_args(compact, _MOON, state, base=2), spell_id="moonbeam")
    if re.search(_WAVE, compact, re.IGNORECASE):
        args = {"spell_id": "thunderwave"}
        slot = r"(?:升环(?:到|至)?)?[一二两三123]环(?:法术位)?"
        cast = rf"(?:施放|释放|施展|使用|用)?(?:{slot}(?:施放|施展)?)?{_WAVE}"
        aim = r"(?:向|朝|往)?[东西南北](?:方|边)?"
        if re.fullmatch(rf"{_ACTION_LEAD}(?:(?:(?:用|使用)?{slot})?{aim}{cast}|{cast}{aim})", compact, re.IGNORECASE):
            levels = re.findall(r"([一二两三123])环", compact)
            level = _number(levels[0]) if levels else 1
            if len(levels) > 1 or level > _slot_cap(state) or "升" in compact and level == 1:
                return args
            return dict(args, action="cast_spell", direction=_CONE_DIRECTIONS[re.search("[东西南北]", compact)[0]],
                        slot_level=level)
        return args
    for key, pattern in (("starry_wisp", _WISP), ("ray_of_frost", _FROST)):
        if re.search(pattern, compact, re.IGNORECASE):
            return _target_cantrip(compact, state, rules, key, pattern)
    if re.search(_SHILLELAGH, compact, re.IGNORECASE):
        staff = rf"(?:{_WEAPONS['quarterstaff']})"
        cast = rf"(?:施放|释放|施展|使用|用)?{_SHILLELAGH}"
        if re.fullmatch(
            rf"{_BONUS_LEAD}(?:(?:对|给|为){staff}{cast}|{cast}(?:(?:加持|施放在|在){staff}上?)?)", compact, re.IGNORECASE,
        ):
            return {"action": "cast_spell", "spell_id": "shillelagh", "weapons": ("quarterstaff",)}
        return _druid_attack(compact, state, rules) or {"spell_id": "shillelagh"}
    if re.search(rf"{_SHAPE}|荒野变身|兽形", compact, re.IGNORECASE):
        return {"feature_id": "wild_shape"}
    return _druid_attack(compact, state, rules)


def _mark_args(compact, state, rules, *, spell_id="hunters_mark"):
    """Separate a transfer from a new cast before reading payment or ability."""
    is_hex = spell_id == "hex"
    spell, short = (_HEX, "诅咒") if is_hex else (_MARK, "印记")
    move = re.fullmatch(
        rf"{_BONUS_LEAD}(?:把|将)?(?:转移(?:{spell}|{short})|(?:{spell}|{short})转移)(?:给|至|到)(.+)",
        compact, re.IGNORECASE,
    )
    if move:
        label = move[1]
        args = {"action": "move_hex" if is_hex else "move_hunters_mark"}
    else:
        args = {"action": "cast_spell", "spell_id": spell_id}
        if is_hex:
            args["ability"] = "str"
            # Consume only a complete suffix. Words such as 敏捷 in a
            # creature's name must never become a check selection.
            if choice := _HEX_CHOICE.search(compact):
                ability = (choice[1] or choice[2]).lower()
                args["ability"] = _HEX_ABILITIES.get(ability, ability)
                compact = compact[:choice.start()]
        slot = _SLOT_SUFFIX if is_hex else r"(?:法术位)?"
        payment = rf"(免费|(?:用|使用|消耗|花费)?{_N}环{slot})?"
        cast = rf"{payment}(?:使用|用|施放|施展|释放)?{payment}{spell}"
        aim = r"(?:对|给|向|朝)"
        if match := re.fullmatch(rf"{_BONUS_LEAD}{payment}{aim}(.+?){cast}", compact, re.IGNORECASE):
            prefix, label, before, after = match.groups()
        elif match := re.fullmatch(rf"{_BONUS_LEAD}{cast}(?:施加给|施放在|{aim})?(.+)", compact, re.IGNORECASE):
            before, after, label = match.groups()
            prefix = None
        else:
            return {}
        payments = [value for value in (prefix, before, after) if value]
        if len(payments) > 1:
            return {}
        if is_hex and not payments:
            args["slot_level"] = _pact_default(state, 2)
        elif not payments or payments[0] == "免费":
            if is_hex:
                return {}
            args["free"] = True
        else:
            level = _number(re.search(rf"({_N})环", payments[0])[1])
            if not 1 <= level <= 9:
                return {}
            args["slot_level"] = level
    # Leave an unknown name unbound. It must fail with the same feedback as
    # an unseen creature, never resolve to the only visible alternative.
    return dict(args, target=_target(label, state, spell_id, None, rules))


def _monk_target(label, state, rules):
    # Keep an unrecognized label unbound until _opponent checks visibility.
    # Otherwise refusal text distinguishes unseen creatures from absent ones.
    return _target(label, state, "weapon_target", None, rules) if label else None


def _flurry_strike(part, common, state, rules):
    """Consume one complete allocation. Only a shared target can be omitted."""
    feet = None
    if distance := _PUSH_DISTANCE.search(part):
        value, cells = distance.groups()
        feet = 5 * _number(cells) if cells else _number(value)
        part = part[:distance.start()]
    # A technique may precede or follow the target, never both.
    if not part:
        return Strike(common) if common and feet is None else None
    part = re.sub(r"^(?:攻击|打击|打|对着?|向|朝|把|将)", "", part)
    if not part:
        return None
    technique = None
    if suffix := re.search(rf",?(?:并且?)?(?:使用|施加)?({_TECHNIQUE})$", part):
        technique = _TECHNIQUES[suffix[1]]
        part = part[:suffix.start()]
    elif prefix := re.match(_TECHNIQUE, part):
        technique = _TECHNIQUES[prefix[0]]
        part = part[prefix.end():]
    if feet is not None and technique != "push":
        return None
    if part:
        ref = _monk_target(part, state, rules)
        if not ref or (common and common != ref):
            return None
    else:
        ref = common
    return Strike(ref, technique, feet) if ref else None


def _flurry_args(before, allocation, state, rules):
    """Expand shorthand only after binding the target and the two strike slots."""
    common = _monk_target(before, state, rules) if before else None
    if before and not common:
        return {}
    allocation = allocation.removeprefix(",")
    # Numbered clauses may specify a single rider, e.g. 第二击推击十尺.
    parts = re.split(r",?(?:第([一二12])(?:击|拳)|先(?=.+再)|再)", allocation)
    if len(parts) == 1:
        strike = _flurry_strike(allocation, common, state, rules)
        return {"strikes": (strike, strike)} if strike else {}
    if len(parts) not in (3, 5):
        return {}
    label = parts[0]
    if label:
        if common:
            return {}
        common = _monk_target(re.sub(r"^(?:攻击|打击|打|对)", "", label), state, rules)
        if not common:
            return {}
    strikes = [Strike(common) if common else None] * 2
    for index, (number, part) in enumerate(zip(parts[1::2], parts[2::2])):
        slot = _number(number) - 1 if number else index
        if not part or (len(parts) == 5 and slot != index) or (len(parts) == 3 and not number):
            return {}
        strikes[slot] = _flurry_strike(part, common, state, rules)
    return {"strikes": tuple(strikes)} if all(strikes) else {}


def _monk_args(compact, state, rules):
    if _DENY.search(compact) or _DEFLECT.search(compact):
        return {}
    lead = rf"{_BONUS_LEAD}(?:使用|用|发动|施展)?"
    # An explicit point or both effects authorize the enhanced tier. A free
    # request cannot be combined with either, even after a conjunction.
    tier = rf"(?:免费|强化(?:版)?|{_FOCUS_COST})"
    maneuver = re.fullmatch(rf"{lead}(?:({tier}),?)?(?:使用|发动)?(坚毅防御|疾步如风)(.*)", compact)
    if maneuver:
        payment, name, effects = maneuver.groups()
        effects = effects.removeprefix(",")
        if not payment and (match := re.match(rf"(?:并)?({tier}),?", effects)):
            payment = match[1]
            effects = effects[match.end():]
        defense = name == "坚毅防御"
        base, extra = ("撤离", "闪避") if defense else ("疾走", "撤离")
        join = r"(?:并且?|和|及|\+|、|,)?"
        both = re.fullmatch(rf"{base}{join}{extra}|{extra}{join}{base}", effects)
        if (effects not in ("", base) and not both) or (payment == "免费" and both):
            return {}
        return {"action": "use_feature", "feature_id": "patient_defense" if defense else "step_of_the_wind",
                "spend_focus": bool(both or payment and payment != "免费")}

    aim = r"(?:向|对着?|朝着?)"
    flurry = re.fullmatch(
        rf"{lead}(?:{_FOCUS_COST},?)?(?:{aim}(.+?))?(?:发动|使用|施展|用)?疾风连击(.*)", compact,
    )
    if flurry:
        args = _flurry_args(*flurry.groups(), state, rules)
        return dict(args, action="use_feature", feature_id="flurry_of_blows") if args else {}
    # Require a bonus-action marker or 武艺. A plain fist attack remains a main action.
    strike = r"(?:武艺(?:附赠(?:动作)?)?(?:徒手)?(?:攻击|打击|打|出拳)|徒手(?:攻击|打击|打)|拳打|出拳攻击)"
    if "附赠" not in compact and "武艺" not in compact:
        return {}
    if match := (re.fullmatch(rf"{lead}{strike}{aim}?(.+)", compact)
                 or re.fullmatch(rf"{lead}{aim}(.+?)(?:使用|用|发动)?(?:附赠(?:动作)?)?{strike}", compact)):
        if ref := _monk_target(match[1], state, rules):
            return {"action": "use_feature", "feature_id": "martial_arts", "target": ref}
    return {}


def _beam_args(compact, state, rules):
    """Assign beams in order. A repeated target still occupies two slots."""
    count = r"(?:(?<!第)[两二2]束|双束)"
    split = r"(?:分射|分别|分束|分开)"
    spell = rf"(?:{_REPELLING}|{_BLAST})"
    cast = rf"(?:使用|用|施放|施展|释放)?{count}?(?P<blast>{spell})"
    aim = r"(?:向|对着?|朝着?|攻击|射击|打击|打|射向|打向|瞄准)"
    compact = re.sub(rf"(?:各|分别)(?:施放|发射)?[一1]束(?={spell}$)", "分别", compact, flags=re.IGNORECASE)
    compact = re.sub(rf"^第[一1]束({spell})", r"\1第一束", compact, flags=re.IGNORECASE)
    match = (re.fullmatch(rf"{_ACTION_LEAD}{cast}[:,]?(?P<targets>.+)", compact, re.IGNORECASE)
             or re.fullmatch(rf"{_ACTION_LEAD}{aim}(?P<targets>.+?){split}?{cast}", compact, re.IGNORECASE))
    if not match or len(re.findall(count, compact)) > 1:
        return {}
    repelling = bool(re.fullmatch(_REPELLING, match["blast"], re.IGNORECASE))
    allocation = re.sub(rf"^{count}?{split}?[:,]?", "", match["targets"])
    each = re.search(r",?各[1一]束$", allocation)
    if each:
        allocation = allocation[:each.start()]
    parts = re.split(r"[,、]|以及|和|与|及|(?<![,、])(?=第[二2]束)", allocation)
    if len(parts) == 1 and (each or re.search(split, compact)):
        return {}
    if len(parts) == 1 and re.search(count, compact):
        if "束" in allocation:
            return {}
        parts = [re.sub(r"^(?:都|全都?|齐射|集火)", "", allocation)] * 2
    if len(parts) != (2 if _slot_cap(state) == 3 else 1):
        return {}
    push = r"(?:击退|推开|推退)"
    distance = r"(?:(?:10|十|[5五])(?:英尺|尺|ft)|[12一二两]格)"
    beams = []
    for order, part in zip(("一1", "二2"), parts):
        strike = re.fullmatch(
            rf"(?P<n>第[{order}]束[:]?|另?[一1]束)?(?P<verb>{aim}|{push})?(?P<label>.+?)"
            rf"(?P<end>[一1]束)?(?P<push>(?:并且?)?{push}|不击退)?(?P<distance>{distance})?", part, re.IGNORECASE,
        )
        if not strike or strike["n"] and strike["end"]:
            return {}
        lead_push = re.fullmatch(push, strike["verb"] or "")
        if lead_push and strike["push"]:
            return {}
        enabled = repelling or lead_push or strike["push"]
        if strike["push"] == "不击退":
            enabled = False
        if (strike["distance"] and not enabled) or (enabled and "普通" in match["blast"]):
            return {}
        feet = 0
        if enabled:
            feet = 5 if (strike["distance"] or "").startswith(("5", "五", "一格", "1格")) else 10
        ref = _target(strike["label"], state, "eldritch_blast", None, rules)
        if not ref.direct or ref.coords or len(ref.names) > 1:
            return {}
        beams.append((ref, feet))
    return {"action": "cast_spell", "spell_id": "eldritch_blast", "beams": tuple(beams)}


def _blast_args(compact, state, rules):
    """Ordinary Eldritch Blast never gains a push from a loose shove verb."""
    if ((state.get("meta") or {}).get("m23_rules") is True
            and re.search(r"束|分射|分别|双发|、|和|与|及|,(?!(?:并且?)?(?:击退|推开|推退))", compact)):
        return _beam_args(compact, state, rules)
    cast = rf"(?:使用|用|施放|施展|释放)?(?P<spell>{_REPELLING}|{_BLAST})"
    aim = r"(?:向|对着?|朝着?)"
    push = r"(?:击退|推退|推开)"
    verb = rf"(?:攻击|打击|射击|射向|打向|把|将|{push}|{aim})"
    distance = r"(?<![\d.一二两三四五六七八九十])(?:(?:[5五]|10|十)(?:英尺|尺|ft)|[12一二两]格)"
    suffix = rf"(?:,?(?:并且?)?(?P<push>{push}))?(?P<distance>{distance})?"
    match = re.fullmatch(rf"{_ACTION_LEAD}{aim}(?P<label>.+?){cast}{suffix}", compact, re.IGNORECASE)
    if not match:
        match = re.fullmatch(rf"{_ACTION_LEAD}{cast}(?P<verb>{verb})?(?P<label>.+?){suffix}", compact, re.IGNORECASE)
        if not match or match["verb"] in ("把", "将") and not match["push"]:
            return {}
    args = {"action": "cast_spell", "spell_id": "eldritch_blast"}
    pushing = re.fullmatch(push, match.groupdict().get("verb") or "")
    if pushing and match["push"]:
        return {}
    if re.fullmatch(_REPELLING, match["spell"], re.IGNORECASE):
        args["repel"] = True
        if amount := match["distance"]:
            args["repel_ft"] = 5 if amount.startswith(("5", "五", "一格", "1格")) else 10
    elif pushing or match["push"] or match["distance"]:
        return {}
    return dict(args, target=_target(match["label"], state, "eldritch_blast", None, rules))


def _warlock_args(compact, state, rules):
    compact = re.sub(rf"《({_BLAST}|{_REPELLING}|{_HEX})》", r"\1", compact, flags=re.IGNORECASE)
    if "预备" in compact:
        return _ready_args(compact, state, rules)
    if re.fullmatch(rf"{_ACTION_LEAD}(?:结束|停止|解除|放弃)(?:对)?(?:{_HEX}|诅咒)(?:的?专注)?", compact, re.IGNORECASE):
        return {"action": "end_concentration", "spell_id": "hex"}
    if _DENY.search(compact):
        return {}
    if re.fullmatch(rf"{_ACTION_LEAD}(?:等待|等到|等候|静候|等)(?:自然)?(?:苏醒|恢复意识|醒来)", compact):
        return {"action": "recover_consciousness"}
    if re.search(rf"{_HEX}|诅咒", compact, re.IGNORECASE):
        return _mark_args(compact, state, rules, spell_id="hex")
    return _blast_args(compact, state, rules)


def _ranger_args(compact, state, rules):
    if re.fullmatch(rf"{_ACTION_LEAD}(?:用力)?(?:挣脱|摆脱)(?:纠缠(?:术)?(?:的?藤蔓)?|藤蔓)(?:的?束缚)?", compact):
        return {"action": "escape_entangle"}
    if match := re.fullmatch(
        rf"{_ACTION_LEAD}(?:结束|停止|解除|放弃)(?:对)?({_MARK}|印记|{_ENTANGLE})(?:的?专注)?", compact, re.IGNORECASE,
    ):
        kind = "entangle" if re.fullmatch(_ENTANGLE, match[1], re.IGNORECASE) else "hunters_mark"
        return {"action": "end_concentration", "spell_id": kind}
    if re.search(_ENTANGLE, compact, re.IGNORECASE):
        return dict(_area_point_args(compact, _ENTANGLE, state), spell_id="entangle")
    if re.search(_STRIDER, compact, re.IGNORECASE):
        cast = rf"(?:使用|用|施放|释放|施展)?(?:({_N})环(?:法术位)?(?:施放|释放)?)?{_STRIDER}"
        aim = r"(?:给|对|为|向)"
        match = re.fullmatch(rf"{_ACTION_LEAD}{aim}(.+?){cast}", compact, re.IGNORECASE)
        if match:
            label, level = match.groups()
        elif match := re.fullmatch(rf"{_ACTION_LEAD}{cast}(?:{aim}?(.+))?", compact, re.IGNORECASE):
            level, label = match.groups()
        else:
            return {}
        target = _actor_list(label or "自己", state)
        slot = _number(level) if level else 1
        actor = state.get("player_id", "pc")
        if state.get("companion_id") and 2 <= slot <= _slot_cap(state) and set(target.names) == {actor, "ally"}:
            target = TargetRef(names=(actor, "ally"), direct=True)
        elif not 1 <= slot <= _slot_cap(state) or (target.names != (actor,)
                                     and not (state.get("companion_id") and target.names == ("ally",))):
            return {}
        return {"action": "cast_spell", "spell_id": "longstrider", "slot_level": slot, "target": target}
    return _mark_args(compact, state, rules)


def _oil_label(compact, state):
    # A room's flask can alias the generic noun 灯油. Only a more specific
    # label binds an object; availability is checked on the PC.
    labels = _mentions(compact, object_rows(state))
    if labels and set(labels.values()) != {"灯油"} and any(
        state["objects"].get(k, {}).get("equipment_id") == "oil_flask" for k in labels
    ):
        item_id = unique(list(labels))
        if not item_id:
            return "", None
        return compact.replace(labels[item_id], "灯油", 1), item_id
    return compact, None


def _weapon_args(compact, state, rules):
    """Bind explicit attack modifiers before any generic verb can consume them."""
    reckless = "鲁莽" in compact
    throwing = bool(re.search(_THROW, compact))
    oil = throwing and bool(re.search("灯油|油瓶|油壶", compact))
    if oil and reckless:
        return {}
    item_id = None
    if throwing:
        if oil:
            compact, item_id = _oil_label(compact, state)
            weapon = r"(?:灯油瓶?|油瓶)"
        else:
            weapon = rf"(?:{'|'.join(_WEAPONS[key] for key in THROWABLE)})"
        strike = (rf"(?:(?:把|将|用)?(?:我的|随身的?)?{weapon}{_THROW}|{_THROW}(?:我的|随身的?)?{weapon})"
                  r"(?:攻击|偷袭|打击|打向|砸向)?")
    else:
        weapon = rf"(?:{'|'.join(_weapon_names(state).values())})"
        strike = rf"(?:{weapon})?(?:攻击|挥砍|砍向|砍|挥击|刺向|刺击|打击)"
        if not reckless:
            strike = rf"(?:使用|用)?{strike}"
    # Permit both 用巨斧鲁莽攻击 and 鲁莽用巨斧攻击, but never strip a
    # modifier from the target slot or discard an unknown weapon.
    if reckless:
        strike = rf"(?:使用|用|发动)?鲁莽(?:使用|用)?{strike}"
        if not throwing:
            strike = rf"(?:{strike}|(?:用|使用)?{weapon}鲁莽攻击)"
    match = re.fullmatch(rf"{_ACTION_LEAD}(?P<strike>{strike})向?(?P<target>.+)", compact)
    if not match:
        match = re.fullmatch(rf"{_ACTION_LEAD}(?:向|对着?|朝着?)(?P<target>.+?)(?P<strike>{strike})", compact)
    if not match:
        return {}
    ref = _target(match["target"], state, "weapon_target", None, rules)
    if not ref.direct or len(ref.coords) > 1:
        return {}
    if oil:
        return {"action": "throw", "target": ref, "item_id": item_id}
    weapons = tuple(key for key, pattern in _weapon_names(state).items() if re.search(pattern, match["strike"]))
    if len(weapons) > 1 or throwing and (not weapons or weapons[0] not in THROWABLE):
        return {}
    return {"action": "attack", "target": ref, "weapons": weapons, "throwing": throwing, "reckless": reckless}


def _mace_args(compact, state, rules):
    """A qualified name stays bound even when the requested instance is unavailable."""
    matches = list(re.finditer(_MACE_LABEL, compact, re.IGNORECASE))
    if len(matches) != 1:
        return {}
    match = matches[0]
    magic = match[0] != "普通钉头锤"
    if re.search(_ACTIONS["take"], compact):
        ref, item_id = _interaction_ref(compact, state, "take")
        if not magic or not ref.direct or ref.names != ("mace_plus_1",):
            return {}
        hand = bool(re.match(rf"{_ACTION_LEAD}{_HAND_LEAD}", compact, re.IGNORECASE))
        return {"action": "mage_hand" if hand else "interact_object", "verb": "take",
                "target": ref, "item_id": item_id, "spell_id": "mage_hand" if hand else None}
    if move := _LANDMARK_MOVE.fullmatch(compact):
        dest = _landmark(move[1], state)
        return dict(action="move", **dest) if dest == {"destination_object": "mace_plus_1"} else {}
    plain = compact[:match.start()] + "钉头锤" + compact[match.end():]
    if "预备" in compact:
        return _ready_args(compact if magic else plain, state, rules)
    if _DENY.search(compact) or re.search(_THROW, compact):
        return {}
    parse = _sacred_args if re.search(_SACRED, compact, re.IGNORECASE) else _weapon_args
    args = parse(plain, state, rules)
    if args.get("weapons") != ("mace",):
        return {}
    return dict(args, weapon_instance_id="mace_plus_1") if magic else args


def _mastery_weapon(label):
    # The roster names weapon types, never magic instances or ambiguous 弓箭.
    return unique([key for key, names in _WEAPONS.items() if key != "unarmed"
                   and (label.lower() == key or re.fullmatch(names, label))])


def _mastery_args(compact, pc):
    prefix = rf"{_REST_LEAD}长休息?并且?"
    current = pc.get("mastered_weapon_ids")
    if not isinstance(current, list) or not current or any(type(k) is not str for k in current):
        return {}
    if match := re.fullmatch(rf"{prefix}(?:将|把)?武器精通换备为([^,、]+)[,、]([^,、]+)", compact):
        # A full loadout can keep one current mastery. Pair only the differences,
        # preserving old-slot order and the player's order of replacements.
        new = tuple(map(_mastery_weapon, match.groups()))
        if pc.get("class_id") not in ("rogue", "ranger", "paladin") or len(current) != 2 or len(set(new)) != 2:
            return {}
        swaps = tuple(zip((k for k in current if k not in new), (k for k in new if k not in current)))
    elif match := re.fullmatch(rf"{prefix}更换武器精通[:,](.+)", compact):
        pairs = []
        for part in re.split("[,、]", match[1]):
            pair = re.fullmatch(r"(?:把|将)?(.+?)换(?:成|为)?(.+)", part)
            if not pair:
                return {}
            pairs.append(tuple(map(_mastery_weapon, pair.groups())))
        swaps = tuple(pairs)
    elif match := re.fullmatch(rf"{prefix}(?:把|将)(.+?)精通换[成为](.+)", compact):
        swaps = (tuple(map(_mastery_weapon, match.groups())),)
    else:
        return {}
    limit = {"fighter": 1, "barbarian": 1, "rogue": 2, "ranger": 2, "paladin": 2}.get(pc.get("class_id"), 0)
    if (not 0 < len(swaps) <= limit or len(set(current)) != len(current)
            or any(old not in current or not new or new in current for old, new in swaps)
            or len(dict(swaps)) != len(swaps) or len({new for _, new in swaps}) != len(swaps)):
        return {}
    return {"action": "long_rest", "mastery_swaps": swaps}


def _offhand_args(compact, state, rules):
    match = re.fullmatch(
        rf"{_ACTION_LEAD}(?:使用|用|以)?(?P<pre>{_THROW})?"
        rf"(?P<weapon>匕首|短刀|手斧|短剑|dagger|handaxe|shortsword)(?P<post>{_THROW})?"
        r"(?P<source>迅击|nick|副手攻击|off[-_]?hand(?:attack)?)(?P<target>.+)", compact, re.I,
    )
    if not match or match["pre"] and match["post"]:
        return {}
    weapon = _mastery_weapon(match["weapon"])
    source = "nick" if match["source"].lower() in ("迅击", "nick") else "light"
    thrown = bool(match["pre"] or match["post"])
    if source == "nick" and weapon != "dagger" or thrown and weapon not in THROWABLE:
        return {}
    ref = _target(match["target"], state, "weapon_target", None, rules)
    if not ref.direct or len(ref.coords) > 1:
        return {}
    return {"action": "attack", "target": ref, "weapons": (weapon,), "throwing": thrown, "action_source": source}


def _m27_weapon_args(compact, state, rules):
    matches = list(_M27_LABEL.finditer(compact))
    if len(matches) != 1:
        return {}
    match, = matches
    label = match[0].lower().replace("_", "")
    base = ("longsword" if "剑" in label or "sword" in label else
            "longbow" if "弓" in label or "bow" in label else "glaive")
    instance = f"{base}_plus_1" if re.search(r"\+|加|魔法|plus", label) else None
    before, after = compact[:match.start()], compact[match.end():]
    plain = _WEAPONS[base].split("|")[0]
    canonical = before + (instance or plain) + after
    if "预备" in compact:
        return _ready_args(canonical, state, rules)
    if _DENY.search(compact) or re.search(_THROW, compact):
        return {}
    if instance and re.search(_ACTIONS["take"], compact):
        ref, _ = _interaction_ref(canonical, state, "take", fixed_id=instance)
        if not ref.direct or ref.names != (instance,):
            return {}
        hand = bool(re.match(rf"{_ACTION_LEAD}{_HAND_LEAD}", compact, re.I))
        return {"action": "mage_hand" if hand else "interact_object", "verb": "take",
                "target": ref, "spell_id": "mage_hand" if hand else None}
    if instance and (move := _LANDMARK_MOVE.fullmatch(canonical)):
        return {"action": "move", "destination_object": instance} if move[1] == instance else {}
    if base == "longbow":
        if re.search(r"挥砍|砍|挥击|刺|鲁莽|圣化|光耀", compact):
            return {}
        after = re.sub(r"^射[击向]", "攻击", after)
    parse = _sacred_args if re.search(_SACRED, compact, re.I) else _weapon_args
    args = parse(re.sub(r"以$", "用", before) + plain + after, state, rules)
    if args.get("weapons") != (base,):
        return {}
    return dict(args, weapon_instance_id=instance)


def _m27_args(compact, subject, state, rules):
    if subject == "mastery":
        return _mastery_args(compact, state["actors"]["pc"])
    if subject == "offhand" and not _DENY.search(compact):
        return _offhand_args(compact, state, rules)
    if subject == "weapon":
        if re.search(_HASTE_SOURCE, compact):
            return _m25_args(compact, "haste_action", state, rules) if m25_clause(state, compact) else {}
        return _m27_weapon_args(compact, state, rules)
    # Cleave is a host decision. Even the exact button text is not a grant.
    return {}


def _short_rest_args(compact, state, *, payments_only=False):
    """Never turn a malformed resource request into an unqualified hour of rest."""
    prefix = "" if payments_only else rf"{_REST_LEAD}在?{_SHORT_REST}"
    join = r"(?:时|期间)?,?(?:并且?)?(?:立即|立刻|再)?"
    dice = rf"(?:消耗|耗费|使用|用掉|用|花费?|掷出?)(?P<dice>{_N}|零)(?:枚|个|颗)?生命骰"
    rank = "[一二三123]" if _slot_cap(state) == 3 else "[一二12]"
    recover = (r"(?:使用|用|发动|启动|开启)?奥术回想(?:恢复|回复|回补)?"
               rf"(?:(?P<count>{rank}|两)个)?(?P<level>{rank})环(?:法术位|位)?")
    if _slot_cap(state) == 3:
        recover += rf"(?:(?:和|与|、|及|,)(?:[1一]个)?(?P<other>{rank})环(?:法术位|位)?)?"
    for first, second in ((dice, recover), (recover, dice)):
        if match := re.fullmatch(rf"{prefix}(?:{join}{first})?(?:{join}{second})?", compact):
            break
    else:
        return {"action": "choose_slot"} if "奥术回想" in compact else {}
    args = {"action": "short_rest"}
    if match["dice"]:
        args["hit_dice"] = _number(match["dice"])
    if match["level"]:
        args["recover_slots"] = (_number(match["level"]),) * _number(match["count"] or "一")
        if other := match.groupdict().get("other"):
            args["recover_slots"] += (_number(other),)
    return args


def _level_up_args(compact, state):
    """A level and exactly one complete choice must belong to the same instruction."""
    if re.fullmatch(rf"{_ACTION_LEAD}(?:里程碑)?升(?:级)?[至到]?[五5]级", compact):
        return {"action": "level_up", "target_level": 5}
    match = re.fullmatch(
        rf"{_ACTION_LEAD}(?:里程碑)?(?:升级(?:[至到]?[四4]级)?|升[至到]?[四4]级)"
        r"[,·:]?(?:并且?)?(?:选择|选取|选)?(.+)", compact,
    )
    if not match:
        return {}
    choice = match[1].lower()
    for label, feat in (("警觉", "alert"), ("凶猛攻击者", "savage_attacker")):
        if re.fullmatch(rf"(?:(?:{label}|{feat})(?:专长)?|专长[:为]?(?:{label}|{feat}))", choice):
            return {"action": "level_up", "feat_id": feat}

    asi = re.match(r"(?:属性提升|asi|ability_score_improvement)(?:专长)?", choice)
    if asi:
        choice = choice[asi.end():]
        if choice.startswith((",", ":")) and len(choice) > 1:
            choice = choice[1:]
        if choice.startswith("(") and choice.endswith(")") and len(choice) > 2:
            choice = choice[1:-1]
    if (asi and not choice) or re.fullmatch(r"主属性(?:\+|加)[2二两](?:点)?", choice):
        pc = state["actors"][state.get("player_id", "pc")]
        character = pc.get("class_id") or ("wizard" if pc.get("class_name") == "法师" else None)
        if character not in _PRIMARY_ABILITY:
            return {}
        increases = ((_PRIMARY_ABILITY[character], 2),)
    else:
        def ability(name):
            return _HEX_ABILITIES.get(name, name)

        stat = rf"({_ABILITY_LABEL})"
        join = r"(?:[,、/+]|以及|和|与|及|并)"
        one = r"(?:\+|加|增加|提升)[1一]点?"
        if single := re.fullmatch(rf"{stat}(?:\+|加|增加|提升)[2二两]点?", choice):
            increases = ((ability(single[1]), 2),)
        elif pair := (re.fullmatch(rf"{stat}{one}{join}?{stat}{one}", choice)
                      or re.fullmatch(rf"{stat}{join}{stat}各{one}", choice)):
            if ability(pair[1]) == ability(pair[2]):
                return {}
            increases = ((ability(pair[1]), 1), (ability(pair[2]), 1))
        else:
            return {}
    return {"action": "level_up", "feat_id": "ability_score_improvement", "ability_increases": increases}


def _attunement_args(compact, state):
    """An optional short rest and its payments apply to just one item."""
    compact = re.sub(r"(解除|取消)(?:与|和)?([^,]+?)的同调", r"\1同调\2", compact, count=1)
    match = re.fullmatch(
        rf"(?:请?{_REST_LEAD}在?{_SHORT_REST}(?:时|期间)?,?(?:并且?)?|{_ACTION_LEAD})"
        r"(?P<undo>解除|取消)?同调(?:我的?|随身的?|背包里?的?)?(?P<label>.+)", compact,
    )
    if not match:
        return {}
    undo = bool(match["undo"])
    actor = state.get("player_id", "pc")
    known = {oid: row for oid, row in state["objects"].items()
             if not row.get("spent") and not row.get("hidden") and (
                 row.get("attuned_to") == actor if undo
                 else row.get("holder") == actor and row.get("requires_attunement") is True)}
    labels = _label_index(known)
    for name in sorted(labels, key=len, reverse=True):
        if match["label"].startswith(name):
            rest = _short_rest_args(match["label"][len(name):], state, payments_only=True)
            if rest.get("action") != "short_rest":
                return {}
            return dict(rest, action="unattune_item" if undo else "attune_item",
                        target=TargetRef(names=tuple(labels[name]), direct=True))
    return {}


def _disarm_ref(compact, state):
    """Bind a complete name or coordinate. Never index undiscovered aliases."""
    tools = r"(?:(?:使用|用|拿出|拿)?(?:我的|随身的?)?盗贼工具(?:来)?)?"
    verb = r"(?:解除|拆除|拆解|排除)"
    match = (re.fullmatch(rf"{_ACTION_LEAD}{tools}{verb}(.+)", compact)
             or re.fullmatch(rf"{_ACTION_LEAD}{tools}(?:把|将)(.+?){verb}", compact))
    if not match:
        return TargetRef()
    label = match[1]
    coords = ()
    if cell := re.fullmatch(rf"(?:位于|在)?(?P<point>{_CELL})(?:处|上)?的?(?P<label>.*)", label):
        coords = (tuple(map(int, _POINT.search(cell["point"]).groups())),)
        label = cell["label"]
    if label in ("陷阱", "绊索", "绊索陷阱", "机械绊索陷阱") or (not label and coords):
        return TargetRef(coords=coords, direct=True)
    known = {k: t for k, t in state.get("traps", {}).items() if t.get("discovered") is True}
    names = _label_index(known).get(label, ())
    return TargetRef(names=tuple(names), coords=coords, direct=bool(names))


def _brazier_ref(label, state, *, landmark=False):
    """Bind a name and coordinate together. Only the runner sees public availability."""
    if landmark:
        label = re.sub(r"的?(?:旁边?|面前|跟前|附近|前|边)$", "", label)
    coords = ()
    cell = (re.fullmatch(rf"(?:位于|在)?{_CELL}(?:处|上)?的?(?P<name>.+)", label)
            or re.fullmatch(rf"(?P<name>.+?){_CELL}", label))
    if cell:
        coords = (tuple(map(int, _POINT.search(label).groups())),)
        label = cell["name"]
    names = ()
    if label in ("火盆", "炭盆", "brazier"):
        if landmark and not coords:
            return None
    else:
        # A hidden fixture's name must not outrank a visible fixture's alias.
        names = tuple(key for key, obj in state["objects"].items()
                      if obj.get("kind") == "brazier" and label in _label_index({key: obj}))
        if not names:
            return None
    return TargetRef(names=names, coords=coords, direct=True, ground="brazier_landmark" if landmark else "brazier")


def _brazier_args(compact, state):
    if match := _LANDMARK_MOVE.fullmatch(compact):
        target = _brazier_ref(match[1], state, landmark=True)
        return {"action": "move", "target": target} if target else {}
    cast = rf"(?:用|使用|施放|释放|施展)?{_FIRE_BOLT}"
    if re.fullmatch(rf"{_ACTION_LEAD}{cast}(?:远程)?{_IGNITE}{_CELL}", compact, re.IGNORECASE):
        point = tuple(map(int, _POINT.search(compact).groups()))
        return {"action": "cast_spell", "spell_id": "fire_bolt", "point": point,
                "target": TargetRef(ground="ignition", coords=(point,), direct=True)}

    aim = rf"(?:远程)?(?:{_IGNITE}|攻击|打向|射向|打)"
    tool = r"(?:(?:使用|用|以|拿)(?:随身的?|我的)?火绒盒(?:来)?)?"
    extinguish = r"(?:熄灭|扑灭|熄掉|熄)"
    for lead, verb, args in (
        (rf"{_ACTION_LEAD}{cast}", aim, {"action": "cast_spell", "spell_id": "fire_bolt"}),
        (rf"{_BONUS_LEAD}{tool}", _IGNITE, {"action": "interact_object", "verb": "light"}),
        (_ACTION_LEAD, extinguish, {"action": "interact_object", "verb": "extinguish"}),
    ):
        match = (re.fullmatch(rf"{lead}{verb}(.+)", compact, re.IGNORECASE)
                 or re.fullmatch(rf"{lead}(?:把|将)(.+?){verb}", compact, re.IGNORECASE))
        if not match and "spell_id" in args:
            match = re.fullmatch(rf"{_ACTION_LEAD}(?:对|向|朝)(.+?){cast}", compact, re.IGNORECASE)
        if match:
            target = _brazier_ref(match[1], state)
            return dict(args, target=target) if target else {}
    return {}


def _web_fire(compact):
    cast = r"(?:用|使用|施放|释放|施展)?火焰箭"
    aim = r"(?:点燃|引燃|攻击|打向|射向|打)"
    web = rf"(?:在|位于)?{_CELL}(?:处|上)?的?蛛网(?:术)?"
    if re.fullmatch(rf"{_ACTION_LEAD}(?:{cast}{aim}{web}|(?:对|向|朝){web}{cast})", compact):
        return tuple(map(int, _POINT.search(compact).groups()))
    return None


def _hand_drop_args(compact, state):
    """A hand can release only its held item. Bind even an unknown noun
    before deciding whether an omitted item can be inferred.
    """
    match = re.fullmatch(rf"{_ACTION_LEAD}{_HAND_LEAD}(?:(?:把|将)(.+?))?({_HAND_DROP})(.*)",
                         compact, re.IGNORECASE)
    if not match:
        return {}
    label, verb, place = match.groups()
    if not label and verb in ("放下", "丢下", "松开", "放开"):
        label, place = place, ""
    args = {"action": "mage_hand", "verb": "drop"}
    if label and label not in ("物件", "物品", "手里的物品", "手里的东西"):
        key = unique(_label_index(state["objects"]).get(label, ()))
        if not key:
            return {}
        args["item_id"] = key
    if re.fullmatch(_CELL, place):
        args["point"] = tuple(map(int, _POINT.search(place).groups()))
    elif place in ("我面前", "我身边", "身边", "我脚下", "我的脚下", "脚下", "自己脚下") or (
            not place and verb == "送回"):
        args["point"] = tuple(state["actors"][state.get("player_id", "pc")]["pos"])
    elif place not in ("原处", "地上", "地面", "原地") and (place or verb in ("放在", "放到", "放回")):
        return {}
    return args


def _wrestle_args(compact, state, rules):
    """A named partner is a constraint even for commands with implicit targets."""
    lead = _ACTION_LEAD
    if match := re.fullmatch(rf"{lead}{_DRAG}(.+?)(?:移动到|走到|前往|到|至|经过?|沿)(.+)", compact):
        label, route = match.groups()
        if not re.fullmatch(rf"{_CELL}(?:(?:、|,|→|->|再?到|至|移动到){_CELL})*", route):
            return {}
        cells = tuple((int(x), int(y)) for x, y in _POINT.findall(route))
        parts = {"action": "move", "drag": True}
        if len(cells) == 1:
            parts["point"] = cells[0]
        else:
            parts["path"] = cells
    elif match := re.fullmatch(rf"{lead}(?:尝试)?挣脱(.*?)(?:的?擒抱|的?束缚)?", compact):
        label = match[1]
        parts = {"action": "escape_grapple"}
    elif match := re.fullmatch(rf"{lead}{_LET_GO}(?:对)?(.*?)(?:的?擒抱)?", compact):
        label = match[1]
        parts = {"action": "release_grapple"}
    elif (match := re.fullmatch(rf"{lead}(?:用?徒手)?{_GRAB}(.+)", compact)
          or re.fullmatch(rf"{lead}(?:对|把|将)(.+?)(?:进行|发起|发动)?(?:徒手)?{_GRAB}", compact)):
        label = match[1]
        parts = {"action": "grapple"}
    else:
        return {}
    if parts["action"] != "grapple" and label in ("", "目标", "它", "他", "对方"):
        return parts
    ref = _target(label, state, "grapple", None, rules)
    return {**parts, "target": ref} if ref.direct else {}


def _spiritual_args(compact, state, rules):
    """Bind the operation, optional summon square and victim independently.

    Never infer cast vs control from the presence of a summon. A provided
    square cannot rescue a failed target binding (or vice versa).
    """
    level = rf"(?:(?:升环(?:到|至)?)?(?P<level>{_N})环(?:法术位)?(?:施放|召唤|的)?)?"
    cast = rf"(?P<recast>重新)?(?:使用|用|施放|施展|释放|召唤)?{level}{_SPIRIT}"
    control = rf"(?:指挥|操控|控制|命令|让|操纵|移动){_SPIRIT}"
    lead = re.sub(rf"^{_BONUS_LEAD}", "", compact, count=1)
    label = point = None
    if match := re.match(rf"在(?P<cell>{_CELL}),?", lead):
        point = match["cell"]
        lead = lead[match.end():]
    elif match := re.fullmatch(rf"(?:对|向|朝)(?P<label>.+?){cast}", lead, re.IGNORECASE):
        label = match["label"]
        lead = lead[match.end("label"):]

    if match := re.match(control, lead, re.IGNORECASE):
        args = {"action": "command_summon"}
    elif match := re.match(cast, lead, re.IGNORECASE):
        slot = _number(match["level"]) if match["level"] else 2
        if not 2 <= slot <= 9:
            return {}
        args = {"action": "cast_spell", "slot_level": slot, "verb": "recast" if match["recast"] else "cast"}
    else:
        return {}
    tail = lead[match.end():]
    if move := re.match(rf"(?:移动到|移动至|移到|移至|前往|飞到|到|至|在)(?P<cell>{_CELL})", tail):
        if point or (args["action"] == "cast_spell" and not tail.startswith(("在", "到", "至"))):
            return {}
        point = move["cell"]
        tail = tail[move.end():]
    if tail:
        attack = re.fullmatch(r",?(?:并且?|来|去)?(?:攻击|打击|打向|打|击打|袭击|对|向)(.+)", tail)
        if not attack or label:
            return {}
        label = attack[1]
    if point:
        args["point"] = tuple(map(int, _POINT.search(point).groups()))
    if label:
        ref = _target(label, state, "spiritual_weapon", None, rules)
        if not ref.direct:
            return {}
        args["target"] = ref
    return args if point or label else {}


def _shove_args(compact, state, rules):
    """Keep creature coordinates separate from a requested landing square."""
    lead = rf"{_ACTION_LEAD}(?:用?徒手)?"
    distance = r"(?:[5五](?:英尺|尺|ft)|[一1]格)"
    if match := re.fullmatch(rf"{lead}(?:把|将)(.+?)({_SHOVE})(.*)", compact):
        label, verb, suffix = match.groups()
    elif match := re.fullmatch(rf"{lead}(推倒|推退|推开|击退)(.+?)({distance}|[到至进入].+)?", compact, re.IGNORECASE):
        verb, label, suffix = match.groups()
    else:
        return {}
    ref = _target(label, state, "shove", None, rules)
    if not ref.direct:
        return {}
    if verb == "推倒":
        return {"verb": "prone", "target": ref} if not suffix or suffix == "在地" else {}
    args = {"verb": "push", "target": ref}
    if verb in ("推退", "推开", "击退", "推撞"):
        if verb != "推撞" and (not suffix or re.fullmatch(distance, suffix, re.IGNORECASE)):
            return args
        if not suffix or suffix[0] not in "到至进入":
            return {}
        suffix = suffix[1:]
    if re.fullmatch(_CELL, suffix):
        return {**args, "point": tuple(map(int, _POINT.search(suffix).groups()))}
    for terrain, pattern in _TERRAIN.items():
        if match := re.fullmatch(rf"(?:{pattern})(?:里|上|中|内)?(?P<cell>{_CELL})?", suffix):
            if match["cell"]:
                args["point"] = tuple(map(int, _POINT.search(match["cell"]).groups()))
            return {**args, "terrain": terrain}
    return {}


def held_potion(actor, item):
    return (item.get("equipment_id") in ("potion_of_healing", "potion_of_greater_healing")
            and item.get("holder") == actor and not item.get("hidden") and not item.get("spent"))


def _drink_args(compact, state):
    """Resolve grade inside the pack. Keep ties for the runner to refuse."""
    ally = _ally_label(state)
    held = r"(?:我的?)?(?:随身的?|背包里?的?|手中的?)?(?:一瓶|这瓶|那瓶)?"
    item = rf"{held}(.+?)"
    for recipient, pattern in (
        ("ally", rf"(?:给{ally}(?:喂下?|{_DRINK})|喂给?{ally}){item}"),
        ("ally", rf"(?:把|将|用)?{item}喂给?{ally}"),
        (None, rf"{_DRINK}{item}(?:回血|恢复生命值)?"),
        (None, rf"(?:把|将){item}{_DRINK}"),
    ):
        if match := re.fullmatch(_BONUS_LEAD + pattern, compact):
            break
    else:
        return {}
    actor = state.get("player_id", "pc")
    normal, greater = "potion_of_healing", "potion_of_greater_healing"
    held_potions = {oid: row for oid, row in state["objects"].items() if held_potion(actor, row)}
    label = match[1]
    if label == "药水":
        names = tuple(held_potions)
    elif label in (normal, "治疗药水", "普通治疗药水", "普通药水", "红药水", "生命药水"):
        names = tuple(oid for oid, row in held_potions.items() if row["equipment_id"] == normal)
    elif label in (greater, "强效治疗药水", "强效红药水", "高级治疗药水", "强效药水"):
        names = tuple(oid for oid, row in held_potions.items() if row["equipment_id"] == greater)
    elif label in ("healing_potion", "greater_healing_potion"):
        grade = normal if label == "healing_potion" else greater
        names = (label,) if held_potions.get(label, {}).get("equipment_id") == grade else ()
    else:
        names = tuple(_label_index(held_potions).get(label, ()))
        if not names:
            return {}
    return {"action": "interact_object", "verb": "drink", "beneficiary": recipient,
            "target": TargetRef(names=names, direct=bool(names))}


def _ray_args(compact, state, rules):
    """Parse an ordered allocation. Never infer the unassigned rays of a split."""
    cast = rf"(?:使用|用|施放|施展|释放)?(?:(?:升环(?:到|至)?)?({_N})环(?:法术位)?(?:施放|施展|的)?)?{_RAY}"
    after = re.fullmatch(rf"{_ACTION_LEAD}{cast}[:,]?(.*)", compact, re.IGNORECASE)
    before = re.fullmatch(rf"{_ACTION_LEAD}(?:对|向|朝)(.+?){cast}", compact, re.IGNORECASE)
    if after:
        level, allocation = after.groups()
    elif before:
        allocation, level = before.groups()
    else:
        return {}
    slot = _number(level) if level else _pact_default(state, 2)
    if not 2 <= slot <= 9:
        return {}
    split = re.match(r"(?:分射|分别)[:,]?", allocation)
    if split:
        allocation = allocation[split.end():]
    # A comma inside a coordinate is not a separator between assignments.
    parts = re.split(r"、|(?<!\d),|,(?!\d)|以及|和|与|及", allocation)
    refs = []
    aim = r"(?:攻击|打击|射向|打向|打|射击|瞄准|对着|朝着|向|对|朝|给)?"
    single = len(parts) == 1 and not split
    if single and re.fullmatch(r"(?:对|向|朝).+齐射", allocation):
        parts = [allocation.removesuffix("齐射")]
    for index, part in enumerate(parts):
        if index and re.match(rf"另{_N}道", part):
            part = part[1:]
        match = re.fullmatch(rf"(?:({_N})道)?((?:全部|全都|全)?(?:齐射|集火)?){aim}(.+?)(?:({_N})道)?", part)
        if not match:
            return {}
        prefix, focus, label, suffix = match.groups()
        if (prefix and suffix) or (focus and not single):
            return {}
        count = _number(prefix or suffix or "一")
        if not 1 <= count <= slot + 1:
            return {}
        ref = _target(label, state, "scorching_ray", None, rules)
        if not ref.direct:
            return {}
        if single and not (prefix or suffix):
            return {"slot_level": slot, "target": ref}
        refs.extend([ref] * count)
        if len(refs) > slot + 1:
            return {}
    return {"slot_level": slot, "ray_targets": tuple(refs)}


def _landmark(label, state):
    """Bind one complete destination. Never reinterpret a hidden 值房钥匙
    as its containing zone 值房 or a 钟绳隔间 as the object 钟绳.
    """
    zones = state.get("zones") or {}
    objects = object_rows(state)
    index = _label_index({**zones, **objects, **_actor_rows(state)})
    if label not in index:
        label = re.sub(r"的?(?:旁边?|身旁|身边|面前|跟前|附近|前|边|口|里|内)$", "", label)
    if label not in index:
        return None
    key = unique(index[label])
    if not key:
        return {}
    if key in zones:
        return {"destination_zone": key}
    if key in objects:
        return {"destination_object": key}
    return {"target": TargetRef(names=(key,), direct=True)}


def _position_args(compact, state, point):
    """A positional spell has exactly one anchor. A coordinate cannot override
    an unknown, ambiguous or concealed name in the same argument.
    """
    if point is not None:
        coord = rf"(?:坐标)?(?:\({_POINT.pattern}\)|\[{_POINT.pattern}\]|{_POINT.pattern})"
        if re.fullmatch(coord, compact) or _OFFSET.fullmatch(compact) or compact in (
            "自己脚下", "我脚下", "我的脚下", "原地", "我身边", "我这里"
        ):
            return {"point": point}
        return {}
    return _landmark(compact, state) or {}


def _sorcerer_feature(compact, cap=3):
    if re.fullmatch(rf"{_BONUS_LEAD}(?:使用|用|开启|发动|激活|启动|重开)?{_INNATE}", compact, re.I):
        return {"action": "use_feature", "feature_id": "innate_sorcery"}

    # Bind the level and the point count in different grammatical slots.
    # In particular, neither the slot quantity nor a payment can imply a level.
    font = r"(?:(?:使用|用|发动)?魔力之源[:,]?)?"
    slot = r"(?:[一1]个)?(?P<level>[123一二两三])环(?:法术位|位)"
    points = r"(?:([1235一二两三五])点?)?术法点"
    convert = r"(?:转化?|转换|换|化)(?:成|为)?"
    create = re.fullmatch(
        rf"{_BONUS_LEAD}{font}(?:(?:{_SPEND}|把|将)?{points},?(?:来)?(?:{_MAKE_SLOT}|{convert})|{_MAKE_SLOT})"
        rf"{slot}(?:,?{_SPEND}{points})?", compact,
    )
    if create:
        level = _number(create["level"])
        cost, _, suffix = create.groups()
        price = {1: 2, 2: 3, 3: 5}[level]
        if level > cap or (cost and suffix) or ((cost or suffix) and _number(cost or suffix) != price):
            return {}
        return {"action": "use_feature", "feature_id": "create_spell_slot", "slot_level": level}
    gain = re.fullmatch(
        rf"{_ACTION_LEAD}{font}(?:将|把|{_SPEND}|转换|转化)?{slot},?(?:{convert}|为|获得|得到|换取){points}",
        compact,
    )
    if gain:
        level = _number(gain["level"])
        if level <= cap and (not gain[2] or _number(gain[2]) == level):
            return {"action": "use_feature", "feature_id": "convert_spell_slot", "slot_level": level}
    return {}


def _named_creature(label, state):
    """A direction anchor or a heightened target must name just one creature."""
    names = _label_index(_actor_rows(state))
    keys = names.get(label) or names.get(_normalize_enemy_refs(label), ())
    return TargetRef(names=tuple(keys), direct=True) if len(keys) == 1 else None


def _burning_hands_args(compact, state):
    pc = state["actors"][state.get("player_id", "pc")]
    pact = pc.get("class_id") == "warlock" and "burning_hands" in pc.get("spells", ())
    suffix = _SLOT_SUFFIX if pact else r"(?:法术位|位)?"
    level = rf"(?:(?:升环(?:到|至)?|升至)?[123一二两三]环{suffix})"
    cast = rf"(?:使用|用|施放|施展|释放)?(?:{level}(?:施放|施展|释放|的)?)?{_BURNING_HANDS}"
    aim = r"(?:朝着?|向着?|往|面向|对着?|瞄准)"
    match = (re.fullmatch(rf"{_ACTION_LEAD}(?:(?:使用|用)?{level})?{aim}(.+?),?{cast}", compact, re.I)
             or re.fullmatch(rf"{_ACTION_LEAD}{cast}[:,]?(?:施放|释放)?{aim}?(.+)", compact, re.I))
    if not match:
        return {}
    levels = re.findall(r"([123一二两三])环", compact)
    slot = _number(levels[0]) if levels else (_slot_cap(state) if pact else 1)
    if len(levels) > 1 or slot > _slot_cap(state) or "升" in compact and slot == 1:
        return {}
    args = {"action": "cast_spell", "spell_id": "burning_hands", "slot_level": slot}
    label = match[1]
    if re.fullmatch(_CELL, label):
        return dict(args, point=tuple(map(int, _POINT.search(label).groups())))
    compass = re.fullmatch(r"正?([东西南北上下左右]{1,2})(?:方向|方|边)?", label)
    if compass and compass[1] in _CONE_DIRECTIONS:
        return dict(args, direction=_CONE_DIRECTIONS[compass[1]])
    if label.lower() in _CONE_DIRECTIONS.values():
        return dict(args, direction=label.lower())
    target = _named_creature(label, state)
    return dict(args, target=target) if target else {}


def _illusion_cast(compact):
    # The ordinary illusion handler extracts a stimulus from free prose.
    # Spending points also requires an unambiguous initial cast.
    cast = r"(?:使用|用|施放|施展|释放)?(?:次级幻象|minor_?illusion)"
    location = rf"(?:在|到)?(?:{_CELL}|{_OFFSET.pattern}|我(?:的)?脚下|自己脚下|原地)|{_ILLUSION_DOOR.pattern}"
    subject = "|".join(pattern.pattern for pattern in minor_illusion.SUBJECTS.values())
    return bool(re.fullmatch(
        rf"{_ACTION_LEAD}(?:{cast}(?:{location})?|(?:{location}){cast})(?:制造|创造|造出|变出|模拟|发出|产生)?"
        rf"(?:{_N}英?尺的?)?(?:{subject})(?:的?幻[象影])?", compact, re.I,
    ))


def _metamagic_spell(compact, state, rules):
    """Reuse complete ordinary cast grammars, never a move, Ready or summon command."""
    if _SORCERER.search(compact) or re.search(r"预备|控制|操控|操纵|指挥|命令|让|免费|契约|专注点", compact):
        return
    # The bare hand appears on the caster's square. Explicit placement can
    # precede the spell as well as follow it.
    if match := re.fullmatch(rf"在(?P<cell>{_CELL})(?:施放|施展|释放|召唤)?法[师术]之手", compact):
        compact = "法师之手在" + match["cell"]
    if re.search(_RAY, compact, re.I):
        compact = re.sub(rf"({_N})束", r"\1道", compact)
    parsed = parse_intent(compact, state, rules)
    spell = rules.spells.get(parsed.spell_id)
    if (parsed.spell_id not in _META_SPELLS or not spell or spell.cost != "action" or parsed.unexecuted_clause
            or parsed.action not in ("cast_spell", "mage_hand")):
        return
    slot = parsed.slot_level if parsed.slot_level is not None else spell.level
    if (spell.level and not spell.level <= slot <= _slot_cap(state) or not spell.level and "环" in compact
            or "升" in compact and slot <= spell.level):
        return
    if parsed.spell_id == "mage_hand":
        if parsed.verb and (parsed.verb == "drop" or not parsed.target.direct):
            return
        if re.fullmatch(rf"{_ACTION_LEAD}{_HAND_LEAD}", compact, re.I):
            origin = state["actors"][state.get("player_id", "pc")]["pos"]
            parsed = replace(parsed, point=tuple(origin))
    elif parsed.spell_id == "minor_illusion":
        if not _illusion_cast(compact):
            return
    elif parsed.spell_id == "scorching_ray":
        if parsed.ray_targets and len(parsed.ray_targets) != slot + 1:
            return
    elif not (parsed.target.direct or parsed.target.ground in ("point", "web", "patch")
              or parsed.spell_id in ("entangle", "shatter", "fireball") and parsed.point
              or parsed.spell_id == "dispel_magic" and parsed.dispel_area):
        return
    return replace(parsed, slot_level=slot or None)


def _sorcerer_intent(empty, compact, state, rules, *, bolt=False):
    if _DENY.search(compact) or _EXCLUSION.search(re.sub(_DISPEL, "", compact, flags=re.IGNORECASE)):
        return empty
    if feature := _sorcerer_feature(compact, _slot_cap(state)):
        return replace(empty, **feature)

    # Peel a single complete modifier, then restore the original clause for
    # authorization. A second marker, bad price or unknown suffix must fail.
    names = _META_NAMES if not bolt else M26_SPELLS["lightning_bolt"]
    compact = re.sub(rf"《({names})》", r"\1", compact, flags=re.I)
    levels = "345三四五" if bolt else "123一二两三"
    if re.search(rf"(?<![{levels}升])环|[\d.+一二两三四五六七八九十-][{levels}]环", compact):
        return empty
    modifier = _METAMAGIC.search(compact)
    meta = modifier.lastgroup if modifier else None
    designated = None
    if meta:
        before, after = compact[:modifier.start()], compact[modifier.end():]
        # Also accept “朝东施放燃烧之手，极效指定甲”. Keep the entire
        # cast and target clause subject to the same validation as prefix notation.
        if (meta == "heightened" and before.endswith(",")
                and (bolt or re.search(rf"{_BURNING_HANDS}|{_SHATTER}|{_FIREBALL}", before, re.IGNORECASE))
                and after.startswith(("指定", "选定", "选择"))):
            before, after = "", before + after
        lead = _BONUS_LEAD if meta == "quickened" else _ACTION_LEAD
        before = re.sub(rf"^{lead}", "", before, count=1)
        price = r"[2二两]点?术法点"
        if payment := re.match(rf"{_SPEND}?{price},?", before):
            before = before[payment.end():]
        elif payment := re.search(rf",?{_SPEND}{price},?$", before):
            before = before[:payment.start()]
        elif payment := re.search(rf"(?:,{_SPEND}?|{_SPEND}){price}$", after):
            after = after[:payment.start()]
        # Allow a modifier before the whole instruction or immediately
        # before a cast. It cannot bisect a name, a level or a direction.
        cast = rf"(?:使用|用|施放|施展|释放|召唤)?(?:(?:升环(?:到|至)?)?[{levels}]环(?:法术位|位)?(?:施放|的)?)?"
        if before and not re.match(rf"{cast}(?:{names})", after, re.I):
            return empty
        if meta == "heightened" and (choice := re.search(
            r",?(?:并且?)?(?:指定|选定|选择)(?:极效目标|目标)?(?:为|:)?(.+)$", after,
        )):
            designated = _named_creature(choice[1], state)
            if not designated:
                return empty
            after = after[:choice.start()]
            if re.fullmatch(rf"{cast}(?:定身术|圣火术)", before + after):
                after += choice[1]
        compact = before + after
    if bolt:
        if not meta or not (args := _m26_args(compact, "lightning_bolt", state, rules)):
            return empty
        parsed = replace(empty, **args)
    elif re.search(_BURNING_HANDS, compact, re.I):
        args = _burning_hands_args(compact, state)
        if not args:
            return empty
        parsed = replace(empty, **args)
    elif meta:
        parsed = _metamagic_spell(compact, state, rules)
        if not parsed:
            return empty
    else:
        return empty
    if meta == "heightened":
        if parsed.spell_id in _SAVE_SINGLES:
            if designated is None:
                designated = parsed.target
            elif parsed.target.names and parsed.target.names != designated.names:
                return empty
        elif not designated or not bolt and parsed.spell_id not in _SAVE_AREAS:
            return empty
    return replace(parsed, clause=empty.clause, unexecuted_clause=empty.unexecuted_clause,
                   metamagic=meta, heightened_target=designated)


def _companion_args(compact, state, rules):
    """Parse one PC action. A reference to a companion is never a change of actor."""
    if _DENY.search(compact):
        return {}
    if "姿态" in compact:
        change = r"(?:切换[为到至]?|改用|改[成为]|采用|保持|设为|调整为)"
        stance = rf"(?P<stance>{'|'.join(_STANCES)})"

        def stance_request(subject):
            return (re.fullmatch(rf"{_ACTION_LEAD}让?{subject}{change}{stance}(?:战术)?姿态", compact)
                    or re.fullmatch(rf"{_ACTION_LEAD}(?:把|将)?{subject}的?(?:战术)?姿态{change}{stance}", compact))

        # A preference expressed by role needs no live actor lookup.
        if match := stance_request(_ALLY_ROLE) or stance_request(_ally_label(state)):
            return {"action": "set_companion_stance", "stance": _STANCES[match["stance"]]}
        return {}
    ally = _ally_label(state)
    if "诗人激励" in compact:
        inspiration = r"(?:一枚)?(?:诗人激励|《诗人激励》)骰?"
        grant = r"(?:给|给予|授予|赋予|发给)"
        if re.fullmatch(
            rf"{_BONUS_LEAD}(?:{grant}{ally}(?:使用|发动)?{inspiration}|(?:对|为|向){ally}(?:使用|发动|{grant}){inspiration}"
            rf"|(?:把|将|使用)?{inspiration}{grant}{ally})", compact,
        ):
            return {"action": "grant_bardic_inspiration", "target": TargetRef(names=("ally",), direct=True)}
        return {}
    if re.fullmatch(rf"{_ACTION_LEAD}(?:推进救援|等待{ally}救援)", compact):
        return {"action": "advance_rescue"}
    if (re.fullmatch(rf"{_ACTION_LEAD}(?:使用|用)?(?:协助动作)?稳定(?:濒死的?)?{ally}(?:的?伤势)?", compact)
            or re.fullmatch(rf"{_ACTION_LEAD}(?:帮|给|为){ally}稳定伤势", compact)):
        return {"action": "stabilize", "target": TargetRef(names=("ally",), direct=True)}
    if help_match := re.fullmatch(rf"{_ACTION_LEAD}(?:使用|用)?协助(?:动作)?{ally}?干扰(.+)", compact):
        enemy = _target(help_match[1], state, "weapon_target", None, rules)
        return {"action": "help", "target": enemy} if enemy.direct else {}

    compact = re.sub(rf"《({_SUPPORT})》", r"\1", compact, flags=re.I)
    if re.search(_AID, compact, re.I):
        return _lands_aid_args(compact, state, rules)
    if not re.search(_SUPPORT, compact, re.I):
        return {}
    # Normalize "用2环对沈清和和自己施放大步奔行" to the same single payment
    # position as "对战友施放2环…". Duplicate payments remain invalid.
    levels = re.findall(rf"({_N})环", compact)
    if len(levels) > 1 or levels and (len(levels[0]) != 1 or not 1 <= _number(levels[0]) <= _slot_cap(state)):
        return {}
    compact = re.sub(
        rf"^({_ACTION_LEAD})(?:使用|用|消耗)?({_N}环)(?:法术位|位)?((?:给|对|为|向).+?(?:施放|释放|施展|使用))",
        r"\1\3\2", compact,
    )
    if re.search(_STRIDER, compact, re.I):
        return _ranger_args(compact, state, rules)
    if re.search(rf"{_HANDS}|{_FAITH}|{_RESTORE}", compact, re.I):
        return _devotion_support(compact, state)
    if re.search(_HEALING_WORD, compact, re.I):
        spell = "healing_word"
    else:
        spell = "cure_wounds" if re.search(_CURE, compact, re.I) else "bless"
    compact = compact.replace("治疗术", "疗伤术")
    if spell not in rules.spells:
        return {}
    target = _support_ref(compact, state, spell, rules.spells[spell])
    slot = _number(levels[0]) if levels else 1
    if (not target.names or not set(target.names) <= {state.get("player_id", "pc"), "ally"}
            or spell != "bless" and len(target.names) != 1
            or "升" in compact and slot == 1):
        return {}
    return {"action": "cast_spell", "spell_id": spell, "slot_level": slot, "target": target}


def parse_intent(text: str, state: dict, rules=DEFAULT_RULES) -> ParsedIntent:
    """Build one immutable syntax tree. In particular, the tail cannot supply a missing argument."""
    if state.get("pending"):
        return ParsedIntent(text, None, "control")
    if subject := m27_clause(state, text):
        if not (normalized := _normalize(text)) or normalized.startswith("dnd5e_"):
            return ParsedIntent(text, None)
        compact = re.sub(r"\s+", "", normalized).rstrip("!。")
        return ParsedIntent(normalized, None, **_m27_args(compact, subject, state, rules))
    if subject := m26_clause(state, text):
        # A disguised machine ID still needs the original protection marker
        # at the rejection boundary. It must never turn into a real button.
        if not (normalized := _normalize(text)):
            return ParsedIntent(text, None)
        text = normalized
        compact = re.sub(r"\s+", "", text).rstrip("!。")
        if _METAMAGIC.search(compact):
            empty = ParsedIntent(text, None)
            if subject == "lightning_bolt":
                return _sorcerer_intent(empty, compact, state, rules, bolt=True)
            if subject in ("silence", "spike_growth") and re.search(_DISPEL, compact, re.I):
                parsed = _sorcerer_intent(empty, compact, state, rules)
                if parsed.spell_id == "dispel_magic" and parsed.dispel_area == subject:
                    return parsed
            return empty
        return ParsedIntent(text, None, **_m26_args(compact, subject, state, rules))
    if subject := m25_clause(state, text):
        normalized = _normalize(text)
        if not normalized and (state.get("meta") or {}).get("m26_rules") is True:
            return ParsedIntent(text, None)
        text = normalized
        compact = re.sub(r"\s+", "", text).rstrip("!。")
        return ParsedIntent(text, None, **_m25_args(compact, subject, state, rules))
    text, tail = split_clauses(text, companion=bool(state.get("companion_id")))

    def intent(action=None, **parts):
        return ParsedIntent(text, tail, action, **parts)

    if text.startswith("dnd5e_"):
        return intent("control")
    if not text:
        return intent()
    compact = re.sub(r"\s+", "", text).rstrip("!。")
    if _M23_WINDOW.search(compact):
        # These are decisions inside an existing pending window, never Dodge.
        return intent()
    if protected := _M24.search(compact):
        return intent(**_m24_args(compact, protected.lastgroup, state, rules))
    if _PROGRESSION.search(compact):
        return intent(**(_attunement_args(compact, state) if "同调" in compact else _level_up_args(compact, state)))
    if _slot_cap(state) == 3:
        if re.search(rf"{_INSPIRATION}|{_INSPIRATION_GAIN}|{_RESURGENCE.pattern}", compact, re.IGNORECASE):
            return intent(**_conversion_args(compact))
        if re.search(rf"{_FIREBALL}|{_DISPEL}", compact, re.IGNORECASE):
            if _METAMAGIC.search(compact):
                return _sorcerer_intent(intent(), compact, state, rules)
            return intent(**_tier_spell_args(compact, state, rules))
    if (state.get("meta") or {}).get("m23_rules") is True:
        if _QUALIFIED_MACE.search(compact):
            return intent(**_mace_args(compact, state, rules))
        if re.search(rf"{_FIREBALL}|{_DISPEL}|{_INSPIRATION}|{_INSPIRATION_GAIN}", compact, re.IGNORECASE):
            return intent()
    if _POTION_USE.search(compact):
        return intent(**_drink_args(compact, state))
    if state.get("companion_id") and companion_clause(compact):
        return intent(**_companion_args(compact, state, rules))
    if feature := _BARD_FEATURE.search(compact):
        return intent(feature_id=feature.lastgroup)
    # These spells also have ordinary Bard/Druid grammars. Bind the modifier
    # before delegating the unmodified cast to those grammars.
    if _METAMAGIC.search(compact) and re.search(rf"{_FROST}|{_SHATTER}", compact, re.IGNORECASE):
        return _sorcerer_intent(intent(), compact, state, rules)
    if _DRUID.search(compact):
        return intent(**_druid_args(compact, state, rules))
    if _BARD_SPELL.search(compact):
        return intent(**_bard_args(compact, state, rules))
    if _SORCERER.search(compact):
        return _sorcerer_intent(intent(), compact, state, rules)
    if "姿态" in compact:
        return intent()
    if _BRAZIER.search(compact):
        return intent(**_brazier_args(compact, state))
    # Reserve even malformed coordinates before generic mode switches. Leave
    # explicit Web and oil casts to their own exact grammars below.
    if (_IGNITION_COORD.search(compact) and (state.get("grid", {}).get("lighting") or {}).get("enabled") is True
            and not _web_fire(compact) and _ground_reference(compact, "cast_spell", "fire_bolt") != "point"):
        return intent(**_brazier_args(compact, state))
    if _MONK.search(compact):
        return intent(**_monk_args(compact, state, rules))
    if _SMITE.search(compact):
        return intent(spell_id="divine_smite")
    if _REBUKE.search(compact):
        return intent(spell_id="hellish_rebuke")
    if _WARLOCK.search(compact):
        return intent(**_warlock_args(compact, state, rules))
    if _RANGER.search(compact):
        return intent() if _DENY.search(compact) else intent(**_ranger_args(compact, state, rules))
    if _DEVOTION.search(compact):
        if _DENY.search(compact):
            return intent()
        if re.search(_SACRED, compact, re.IGNORECASE):
            return intent(**_sacred_args(compact, state, rules))
        return intent(**_devotion_support(compact, state))
    # A conditional Ready is one complete clause. Even malformed variants
    # must not reach ordinary spell, movement or attack recognition.
    if "预备" in compact:
        return intent(**_ready_args(compact, state, rules))
    if is_look(text):
        return intent("look")
    if re.fullmatch(rf"{_ACTION_LEAD}(?:结束|停止|解除|放弃|取消)(?:对)?{_FOG}(?:的?专注)?", compact, re.IGNORECASE):
        return intent("end_concentration", spell_id="fog_cloud")
    if denied := _DENY.findall(text):
        return intent(exclusions=tuple(denied))
    hand = re.match(rf"{_ACTION_LEAD}{_HAND_LEAD}", compact, re.IGNORECASE)
    if hand and re.search(_HAND_DROP, compact):
        return intent(**_hand_drop_args(compact, state))
    if "标枪" in compact:
        # Bind a floor instance only for a genuine retrieval. All other
        # references must form a complete strike, never a mode switch.
        if re.search(_ACTIONS["take"], compact) and not re.search(_THROW, compact):
            ref, item_id = _interaction_ref(compact, state, "take")
            if not ref.direct:
                return intent()
            return intent("mage_hand" if hand else "interact_object", verb="take", target=ref,
                          item_id=item_id, spell_id="mage_hand" if hand else None)
        return intent(**_weapon_args(compact, state, rules))
    if re.search("短休|短暂休息|生命骰|奥术回想", compact):
        return intent(**_short_rest_args(compact, state))
    if "狂暴" in compact:
        if re.fullmatch(rf"{_BONUS_LEAD}(?:使用|发动|开启|进入|激活)?狂暴", compact):
            return intent("use_feature", feature_id="rage")
        if re.fullmatch(rf"{_BONUS_LEAD}(?:维持|延续|延长)狂暴", compact):
            return intent("use_feature", feature_id="extend_rage")
        if re.fullmatch(rf"{_ACTION_LEAD}(?:结束|解除|停止|退出)狂暴", compact):
            return intent("use_feature", feature_id="end_rage")
        return intent()
    if re.search(_FOG, compact, re.IGNORECASE):
        return intent(spell_id="fog_cloud", **_area_point_args(compact, _FOG, state))
    if "鲁莽" in compact or re.search(_THROW, compact):
        # Even a failed explicit throw must stop before mode and spell recognition.
        return intent(**_weapon_args(compact, state, rules))
    if "飞刀" in compact:
        return intent()
    if re.fullmatch(r"(?:我|请|现在)*(?:结束|跳过|完成)(?:我的|本|这|当前)?(?:个)?回合|过回合", text):
        return intent("end_turn")
    if _SEARCH.fullmatch(compact) or re.fullmatch(rf"{_ACTION_LEAD}(?:仔细)?(?:搜索|搜查)", compact):
        return intent("search")
    if re.fullmatch(rf"{_ACTION_LEAD}(?:用力)?(?:挣脱|摆脱)蛛网(?:术)?(?:的?束缚)?", compact):
        return intent("escape_web")
    if re.fullmatch(rf"{_ACTION_LEAD}挣脱(?:束缚)?", compact):
        actor = state.get("player_id", "pc")
        bindings = [e["kind"] for e in state["effects"].values()
                    if e["kind"] in ("grapple", "web", "entangle") and actor in e.get("targets", ())]
        return intent(f"escape_{bindings[0]}") if len(bindings) == 1 else intent()
    if "火焰箭" in compact and "蛛网" in compact:
        point = _web_fire(compact)
        if point:
            return intent("cast_spell", spell_id="fire_bolt", point=point, target=TargetRef(ground="web"))
        return intent()
    if re.fullmatch(r"(?:我|请|现在|先)*(?:恢复回合制|继续战斗|回到回合制)", compact):
        return intent("enter_turn_based")
    if re.fullmatch(r"(?:我|先|现在)*(?:起身|站起来|爬起来)", compact):
        return intent("combat_maneuver", verb="stand")
    if match := _MANEUVER.fullmatch(compact):
        return intent("combat_maneuver", verb=match.lastgroup, bonus=bool(match["bonus"]))
    if re.search(_SPIRIT, compact, re.IGNORECASE):
        args = _spiritual_args(compact, state, rules)
        return intent(spell_id="spiritual_weapon", **args) if args else intent()
    if re.search(_AIM, compact, re.IGNORECASE):
        if re.fullmatch(rf"{_BONUS_LEAD}(?:使用|用|开启|发动|激活)?(?:游荡者特性)?{_AIM}", compact, re.IGNORECASE):
            return intent("use_feature", feature_id="steady_aim")
        return intent()
    if re.search(_WRESTLE, compact):
        return intent(**_wrestle_args(compact, state, rules))
    # Never let a failed explicit qualifier fall through to a regular action or key.
    if re.search(_MANEUVER_WORDS, compact):
        return intent()
    if re.search(_RAY, compact, re.IGNORECASE):
        args = _ray_args(compact, state, rules)
        return intent("cast_spell", spell_id="scorching_ray", **args) if args else intent()
    # A named terrain may itself be a spell (油腻术). Parse the shove before
    # ordinary spell discovery, while preserving door and Mage Hand grammar.
    if match := re.search(_SHOVE, compact):
        args = _shove_args(compact, state, rules)
        door = match[0] == "推开" and _interaction_ref(compact, state, "open")[0].direct
        if args:
            return intent() if door else intent("shove", **args)
        if not door:
            return intent()
    if re.search("解除(?!专注)|拆除|拆解|排除", compact):
        return intent("disarm_trap", target=_disarm_ref(compact, state))
    if re.search("搜索|搜查|搜寻|陷阱|绊索", compact):
        return intent()
    # After explicit ignition, escape and shove, a Web reference must
    # bind one complete cast. Never let a mixed clause start initiative.
    if re.search("蛛网|web", compact, re.IGNORECASE):
        if _spell_ids(text, rules) != ["web"] or _EXCLUSION.search(compact):
            return intent()
        ref = _target(text, state, "cast_spell", "web", rules)
        slot = re.search(rf"({_N})环", compact)
        level = _number(slot[1]) if slot else 2
        if not 2 <= level <= 9 or len(ref.coords) > 1:
            return intent()
        if ref.ground == "actor" and not ref.direct:
            return intent()
        origin = state["actors"][state.get("player_id", "pc")]["pos"]
        point = ref.coords[0] if ref.coords else _relative_point(compact, origin)
        return intent("cast_spell", spell_id="web", slot_level=level, target=ref, point=point)
    if "撬" in compact or ("盗贼工具" in compact and re.search("开|锁", compact)):
        ref = _lockpick_ref(compact, state)
        return intent("interact_object", verb="unlock", item_id="thieves_tools", target=ref) if ref.direct else intent()
    if "引导神力" in compact or "驱散" in compact:
        return intent("use_feature", feature_id="turn_undead", target=_turn_undead_ref(compact, state))
    for feature_id, name in _FEATURES.items():
        if re.fullmatch(rf"(?:我|请|现在|先|立即|立刻)*(?:使用|用|开启|启动|发动|激活)?(?:战士特性)?{name}",
                        compact, re.IGNORECASE):
            return intent("use_feature", feature_id=feature_id)
    for kind, verbs in _MODES.items():
        if re.search(rf"(?:{verbs})(?:战斗)?回合制|(?:{verbs})战斗(?:模式)?", text):
            return intent(kind)
    if re.search("恢复探索|返回探索|回到探索|切换到探索|切回探索|进入探索模式", text):
        return intent("exit_turn_based")
    if re.fullmatch(rf"{_REST_LEAD}(?:长休息?|长时间休息)(?:[八8]小时)?(?:一下|一次)?", text):
        return intent("long_rest")
    if match := re.fullmatch(rf"(?:我|原地|先)*(?:等|等待|等候|静候|等上)\s*({_N})\s*(秒钟?|分钟)", text):
        return intent("wait", seconds=_number(match[1]) * (60 if match[2] == "分钟" else 1))
    if re.search("放弃专注|结束专注|解除专注|停止专注", text):
        return intent("end_concentration")
    if re.search("研究|调查|触碰|摸|碰触|检查", text) and re.search("幻[象像影]|影像|声音", text):
        return intent("interact_illusion", verb="touch" if re.search("触|摸", text) else "study")

    if match := _LANDMARK_MOVE.fullmatch(compact):
        location = _landmark(match[1], state)
        if location is not None:
            return intent("move", **location) if location else intent()

    spells = _spell_ids(text, rules)
    if len(spells) > 1:
        return intent()
    spell_id = unique(spells)
    slot = re.search(rf"({_N})环", compact)
    if spell_id in SUPPORT_SPELLS:
        return intent("cast_spell", spell_id=spell_id, slot_level=_number(slot[1]) if slot else 1,
                      target=_support_ref(compact, state, spell_id, rules.spells[spell_id]))
    item_id = None
    if not spell_id and re.search("泼|倒|洒|砸", compact):
        text, item_id = _oil_label(compact, state)
        if not text:
            return intent()
        compact = text
    verb = next((v for v, pattern in _ACTIONS.items() if re.search(pattern, text)), None)
    if spell_id == "mage_hand" or not spell_id and _HAND_REFERENCE.search(text):
        action = "mage_hand"
    elif spell_id:
        action = "cast_spell"
    else:
        action = _target_action(text)
        if action is None and verb:
            action = "interact_object"
        if action is None:
            if re.search("闪避|躲闪", text):
                return intent("combat_maneuver", verb="dodge")
            if re.search("移动|走到|走向|走进|进入|靠近|前往|退到|往|[向朝][东西南北左右]|挪到|退后|去", text):
                action = "move"

    if action == "interact_object" or (action == "mage_hand" and verb):
        if verb == "open" and re.search(r"(?:使用|用|拿).+?开(?:启)?.+?门", compact) and action != "mage_hand":
            verb = "unlock"
        ref, item_id = _interaction_ref(compact, state, verb)
        return intent(action, verb=verb, target=ref, item_id=item_id, spell_id=spell_id)

    weapons = tuple(k for k, pat in _weapon_names(state).items() if re.search(pat, compact))
    if weapons and action in ("throw", "pour"):
        return intent()
    if len(weapons) > 1 and set(weapons) != {"longbow", "shortbow"}:
        return intent()
    if "短弓" in compact and "长弓" in compact:
        return intent()
    if (action == "attack" and any(key in ("shortbow", "longbow") for key in weapons)
            and re.search("刺向|刺击|砍|捅|挥击", compact)):
        return intent()
    if action == "shoot":
        # A shot cannot fall back to a melee profile, even at adjacent range.
        bows = ("shortbow", "longbow")
        if any(key not in bows for key in weapons):
            return intent()
        weapons = weapons or bows
        action = "attack"
    ref = _target(text, state, action, spell_id, rules)
    origin = state["actors"][state.get("player_id", "pc")]["pos"]
    point = ref.coords[0] if ref.coords else _relative_point(compact, origin)
    exclusions = tuple(_EXCLUSION.findall(text))
    if len(ref.coords) > 1 or exclusions or (spell_id == "sacred_flame" and slot):
        action = None
    if action == "move":
        if named_targets(compact, object_rows(state)) or (point and (ref.names or ref.zones)):
            return intent()
        if ref.coords:
            label = re.sub(rf"^{_ACTION_LEAD}(?:移动到?|前往|走到|走向|走进|进入|退到|挪到|去|往)", "", compact)
            if not _position_args(label, state, point):
                return intent()
    # A sound or image can itself name an item (e.g. a bell). Only a
    # location phrase binds an existing door, never the imagined subject.
    if action and spell_id == "minor_illusion" and (anchor := _ILLUSION_DOOR.search(compact)):
        parts = _landmark(anchor[1], state) or {}
        if point or not parts.get("destination_object"):
            return intent()
        return intent(action, spell_id=spell_id, **parts)
    level = _number(slot[1]) if slot else None
    if level is None and spell_id in ("misty_step", "hold_person"):
        level = _pact_default(state, None)
    if action and (spell_id == "misty_step" or action == "mage_hand"):
        cast = (rf"(?:使用|用|施放|施展|释放)?(?:升环)?(?:{_N}环)?(?:迷踪步|misty_step|mistystep)"
                if spell_id == "misty_step" else _HAND_LEAD)
        match = re.fullmatch(rf"{_ACTION_LEAD}{cast}(?:传送到?|移动到?|移到|靠近|伸到|飘到|悬停在?|前往|到|至|在)?(.*)",
                             compact, re.IGNORECASE)
        if not match:
            return intent()
        if match[1]:
            parts = _position_args(match[1], state, point)
            if not parts:
                return intent()
            return intent(action, spell_id=spell_id, slot_level=level, **parts)
    return intent(action, target=ref, spell_id=spell_id, slot_level=level,
                  exclusions=exclusions, verb=verb, point=point, item_id=item_id,
                  destination_zone=unique(ref.zones) if action != "move" else None,
                  weapons=weapons)


def illusion_args(intent, origin, dest):
    text = intent.clause
    if re.search("发光|照亮|闪光|燃烧|散发|气味|(?<!金属)碰撞|实体|挡住|阻挡|同步|又能|同时|伤害|造成|真实的", text):
        return
    if not dest and re.search(r"旁边|身[前后]|对面|远处|坐标|门[前后外]|[尺格步]外|\d[,，]\d", text):
        return
    if _OFFSET.search(text):
        if intent.point is None:
            return
        text = _OFFSET.sub("", text)
    if intent.destination_object:
        text = _ILLUSION_DOOR.sub("", re.sub(r"\s+", "", text), count=1)
    sounds = list(minor_illusion.SUBJECTS["sound"].finditer(text))
    images = [m for m in minor_illusion.SUBJECTS["image"].finditer(text)
              if not any(s.start() <= m.start() < s.end() for s in sounds)]
    subjects = [(form, m.group().lstrip("的")) for form, matches in (("sound", sounds), ("image", images))
                for m in matches]
    if len(subjects) != 1:
        return
    form, subject = subjects[0]
    args = {"spell_id": "minor_illusion", "form": form, "subject": subject, "pos": dest or origin}
    if form == "image":
        if re.search("发出|发声|声音|带声|响起|照明|会动|活人|冒光|移动的", text):
            return
        sizes = re.findall(rf"({_N})\s*(?:英尺|尺)", text)
        if re.search(r"米|英寸|巨大|巨型|庞大|超过|大于|十[一二三四五六七八九]|百|千|\d[.]\d", text):
            return
        args["size_ft"] = max(map(_number, sizes), default=5)
    return args


_NARRATIVE_SPELLS = {"次级幻象": "minor_illusion", "奇术": "thaumaturgy",
                     "魅惑人类": "charm_person", "暗示术": "suggestion"}
_SPEECH = re.compile(
    r"喊话|大喊|喊道|高喊|喝道|吼道|叫喊|威吓|恐吓|威胁|劝降|劝说|游说|谈判|交涉|讲和|招降|套话|"
    r"停战|投降|放下武器|缴械不杀|饶你|虚张声势|诈降|装死|佯装|假装|冒充|"
    r"(?:向|朝|对|跟|冲|问).{0,18}(?:说|喊|吼|打听|询问|喝问|搭话|解释|示好|招手)|"
    r"^(?:我)?(?:说|喊|问|喝问|质问|询问|呼喊|低语|嘲笑|挑衅|劝|骗人|骗他|「|“)|"
    r"(?:抛|扔|掷|丢|踢).{0,8}(?:石子|石块|碎石|硬币)|引开|引诱|分散.{0,6}注意|制造.{0,6}动静|"
    r"(?:利用|借助|借着|借用|模仿|学着|用).{1,20}(?:掩护|吸引|吓唬|惊吓|诱骗|引走|误导|绊住|遮挡|敲响|撞击)"
)


def narrative_intent(text, state):
    """Recognize whole utterances before a compound can execute its first clause."""
    compact = re.sub(r"\s+", "", _normalize(text))
    if not compact or compact.startswith("dnd5e_") or state.get("pending"):
        return None
    spells = [value for word, value in _NARRATIVE_SPELLS.items() if word in compact]
    if not spells and not _SPEECH.search(compact):
        return None
    if re.search(r"^(?:解除|驱散|结束专注|取消|调查|识破|反制|预备)", compact):
        return None
    if len(spells) > 1 or re.search(
        r"(?:然后|接着|随后|再|并且|并|[;。])(?:我)?(?:用.{0,6})?(?:攻击|射击|砍|长休|短休|移动|施放|施展|释放|喊话|劝降|威吓)"
        r"|^(?:我)?(?:先)?(?:长休|短休|攻击|射击|砍|移动|拾取|结束回合).*(?:再|然后|接着|[;,。])", compact
    ):
        return "compound_action", {}
    args = {"player_intent": text.strip()}
    if spells:
        args["spell_id"] = spells[0]
        points = _POINT.findall(compact)
        if len(points) > 1:
            return "compound_action", {}
        if points:
            args["pos"] = list(map(int, points[0]))
    return ("cast_narrative_spell" if spells else "social_attempt"), args
