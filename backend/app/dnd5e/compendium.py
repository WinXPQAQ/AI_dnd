"""Curated, normalized SRD 5.2.1 data for the M1 encounter slice."""

from dataclasses import dataclass

from .types import RULESET_ID


REVISION = "srd-5.2.1-m1"
SOURCE = {
    "ruleset_id": RULESET_ID,
    "revision": REVISION,
    "source_url": "https://media.dndbeyond.com/compendium-images/srd/5.2/SRD_CC_v5.2.1.pdf",
    "source_sha256": "8974902d109d6e63672d7c490bde9ccf052410503d9cfa768237154fbc5e3d87",
    "license_url": "https://creativecommons.org/licenses/by/4.0/legalcode",
    "attribution": (
        "This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by "
        "Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 "
        "is licensed under the Creative Commons Attribution 4.0 International License, available "
        "at https://creativecommons.org/licenses/by/4.0/legalcode."
    ),
    "changes": "Selected entries, normalized statistics and original Chinese aliases for an interactive rules implementation.",
}


@dataclass(frozen=True)
class Spell:
    name: str
    zh: str
    level: int
    cost: str
    range_ft: int
    executable: bool = False
    concentration: bool = False
    duration_sec: int = 0
    components: str = ""


SPELLS = {
    "bless": Spell("Bless", "祝福术", 1, "action", 30, True, True, 60, "VSM"),
    "burning_hands": Spell("Burning Hands", "燃烧之手", 1, "action", 0, True, components="VS"),
    "cure_wounds": Spell("Cure Wounds", "疗伤术", 1, "action", 0, True, components="VS"),
    "divine_smite": Spell("Divine Smite", "至圣斩", 1, "bonus", 0, True, components="V"),
    "entangle": Spell("Entangle", "纠缠术", 1, "action", 90, True, True, 60, "VS"),
    "eldritch_blast": Spell("Eldritch Blast", "魔能爆", 0, "action", 120, True, components="VS"),
    "faerie_fire": Spell("Faerie Fire", "妖火", 1, "action", 60, True, True, 60, "V"),
    "fire_bolt": Spell("Fire Bolt", "火焰箭", 0, "action", 120, True, components="VS"),
    "dispel_magic": Spell("Dispel Magic", "解除魔法", 3, "action", 120, True, components="VS"),
    "counterspell": Spell("Counterspell", "反制法术", 3, "reaction", 60, True, components="S"),
    "spirit_guardians": Spell("Spirit Guardians", "灵体守卫", 3, "action", 0, True, True, 600, "VSM"),
    "lightning_bolt": Spell("Lightning Bolt", "闪电束", 3, "action", 0, True, components="VSM"),
    "silence": Spell("Silence", "沉默术", 2, "action", 120, True, True, 600, "VS"),
    "spike_growth": Spell("Spike Growth", "荆棘丛生", 2, "action", 150, True, True, 600, "VSM"),
    "aid": Spell("Aid", "援助术", 2, "action", 30, True, False, 28800, "VSM"),
    "hypnotic_pattern": Spell("Hypnotic Pattern", "催眠图纹", 3, "action", 120, True, True, 60, "SM"),
    "haste": Spell("Haste", "加速术", 3, "action", 30, True, True, 60, "VSM"),
    "revivify": Spell("Revivify", "回生术", 3, "action", 5, True, components="VSM"),
    "fireball": Spell("Fireball", "火球术", 3, "action", 150, True, components="VSM"),
    "guiding_bolt": Spell("Guiding Bolt", "曳光弹", 1, "action", 120, True, components="VS"),
    "healing_word": Spell("Healing Word", "治疗真言", 1, "bonus", 60, True, components="V"),
    "hellish_rebuke": Spell("Hellish Rebuke", "炼狱叱喝", 1, "reaction", 60, True, components="VS"),
    "hex": Spell("Hex", "脆弱诅咒", 1, "bonus", 90, True, True, 3600, "VSM"),
    "lesser_restoration": Spell("Lesser Restoration", "次级复原术", 2, "bonus", 5, True, components="VS"),
    "hold_person": Spell("Hold Person", "定身术", 2, "action", 60, True, True, 60, "VSM"),
    "hunters_mark": Spell("Hunter's Mark", "猎人印记", 1, "bonus", 90, True, True, 3600, "V"),
    "longstrider": Spell("Longstrider", "大步奔行", 1, "action", 5, True, duration_sec=3600, components="VSM"),
    "magic_missile": Spell("Magic Missile", "魔法飞弹", 1, "action", 120, True, components="VS"),
    "sacred_flame": Spell("Sacred Flame", "圣火术", 0, "action", 60, True, components="VS"),
    "web": Spell("Web", "蛛网术", 2, "action", 60, True, True, 3600, "VSM"),
    "spiritual_weapon": Spell("Spiritual Weapon", "灵体武器", 2, "bonus", 60, True, True, 60, "VS"),
    "scorching_ray": Spell("Scorching Ray", "灼热射线", 2, "action", 120, True, components="VS"),
    "shatter": Spell("Shatter", "粉碎音波", 2, "action", 60, True, components="VSM"),
    "shillelagh": Spell("Shillelagh", "橡棍术", 0, "bonus", 0, True, duration_sec=60, components="VSM"),
    "starry_wisp": Spell("Starry Wisp", "星辰微光", 0, "action", 60, True, components="VS"),
    "ray_of_frost": Spell("Ray of Frost", "冷冻射线", 0, "action", 60, True, components="VS"),
    "thunderwave": Spell("Thunderwave", "雷鸣波", 1, "action", 0, True, components="VS"),
    "moonbeam": Spell("Moonbeam", "月华之光", 2, "action", 120, True, True, 60, "VSM"),
    "shield": Spell("Shield", "护盾术", 1, "reaction", 0, True, components="VS"),
    "shield_of_faith": Spell("Shield of Faith", "虔诚护盾", 1, "bonus", 60, True, True, 600, "VSM"),
    "mage_hand": Spell("Mage Hand", "法师之手", 0, "action", 30, duration_sec=60, components="VS"),
    "grease": Spell("Grease", "油腻术", 1, "action", 60, executable=True, duration_sec=60, components="VSM"),
    "fog_cloud": Spell("Fog Cloud", "云雾术", 1, "action", 120, executable=True,
                       concentration=True, duration_sec=3600, components="VS"),
    "minor_illusion": Spell("Minor Illusion", "次级幻象", 0, "action", 30, duration_sec=60, components="SM"),
    "misty_step": Spell("Misty Step", "迷踪步", 2, "bonus", 30, True, components="V"),
    "thaumaturgy": Spell("Thaumaturgy", "奇术", 0, "action", 30, duration_sec=60, components="V"),
    "charm_person": Spell("Charm Person", "魅惑人类", 1, "action", 30, duration_sec=3600, components="VS"),
    "suggestion": Spell("Suggestion", "暗示术", 2, "action", 30, concentration=True, duration_sec=28800, components="VM"),
    "vicious_mockery": Spell("Vicious Mockery", "恶言相加", 0, "action", 60, True, components="V"),
}

SORCERER_SPELLS = frozenset({
    "counterspell", "hypnotic_pattern", "haste", "lightning_bolt",
    "burning_hands", "dispel_magic", "fire_bolt", "fireball", "fog_cloud", "grease", "hold_person",
    "mage_hand", "magic_missile", "minor_illusion", "misty_step", "ray_of_frost", "scorching_ray", "shatter",
    "shield", "thunderwave", "web",
})


def spell_entry(spell_id):
    return SPELLS[spell_id]


def lookup_spell(name):
    key = name.strip().casefold()
    if key == "治愈真言":
        return "healing_word"
    if key == "星光微曳":
        return "starry_wisp"
    return next((spell_id for spell_id, spell in SPELLS.items()
                 if key in (spell_id, spell.name.casefold(), spell.zh)), None)


def full_caster_slots(level):
    progression = [(2,), (3,), (4, 2), (4, 3), (4, 3, 2)]
    if type(level) is not int or not 1 <= level <= len(progression):
        raise ValueError("M1 caster progression supports levels 1 to 5")
    return {str(rank): slots for rank, slots in enumerate(progression[level - 1], 1)}


CLASSES = {
    "barbarian": {"hit_die": 12, "saving_throws": ("str", "con")},
    "bard": {"hit_die": 8, "saving_throws": ("dex", "cha"), "spell_ability": "cha"},
    "fighter": {"hit_die": 10, "saving_throws": ("str", "con")},
    "rogue": {"hit_die": 8, "saving_throws": ("dex", "int")},
    "wizard": {"hit_die": 6, "saving_throws": ("int", "wis"), "spell_ability": "int"},
    "cleric": {"hit_die": 8, "saving_throws": ("wis", "cha"), "spell_ability": "wis"},
    "druid": {"hit_die": 8, "saving_throws": ("int", "wis"), "spell_ability": "wis"},
    "paladin": {"hit_die": 10, "saving_throws": ("wis", "cha"), "spell_ability": "cha"},
    "ranger": {"hit_die": 10, "saving_throws": ("str", "dex"), "spell_ability": "wis"},
    "warlock": {"hit_die": 8, "saving_throws": ("wis", "cha"), "spell_ability": "cha"},
    "monk": {"hit_die": 8, "saving_throws": ("str", "dex")},
    "sorcerer": {"hit_die": 6, "saving_throws": ("con", "cha"), "spell_ability": "cha"},
}

EQUIPMENT = {
    "ring_of_protection": {"name": "守护戒指", "weight_lb": 0.05, "magical": True, "rarity": "rare",
                           "requires_attunement": True, "wearable": True,
                           "summary": "佩戴并同调时，护甲等级和所有豁免各 +1。"},
    "revivify_diamond": {"name": "300 gp 钻石", "value_gp": 300},
    "potion_of_healing": {"name": "Potion of Healing", "zh": "治疗药水", "cost": "bonus", "healing": "2d4+2"},
    "potion_of_greater_healing": {
        "zh": "强效治疗药水", "cost": "bonus", "healing": "4d4+4", "summary": "恢复 4d4+4 点生命值。",
    },
    "cloak_of_protection": {
        "zh": "防护斗篷",
        "summary": "同调并穿戴时，护甲等级与所有豁免各 +1。",
    },
    "shield_plus_1": {"zh": "+1 盾牌", "summary": "持用时护甲等级 +3，替换普通盾牌时净增 +1。"},
    "stone_of_good_luck": {
        "zh": "幸运石",
        "summary": "同调并随身时，属性检定、被动察觉与所有豁免各 +1。",
    },
}

SHIELD_TRAINED_CLASSES = frozenset({"fighter", "paladin", "ranger", "cleric", "druid", "barbarian"})
TWO_HANDED_WEAPONS = frozenset({"glaive", "greataxe", "longbow", "shortbow"})

M22_MAGIC_ITEMS = frozenset({"potion_of_greater_healing", "cloak_of_protection", "stone_of_good_luck"})

LEVEL_FOUR_FEATS = {
    "ability_score_improvement": {"name": "属性提升", "summary": "一项属性 +2 或两项属性各 +1，上限 20。"},
    "alert": {"name": "警觉", "summary": "先攻加熟练，可在新遭遇首行动前与可见战友交换先攻。"},
    "savage_attacker": {"name": "凶猛攻击者", "summary": "每回合一次，武器命中时将武器伤害骰掷两组择高。"},
}

PRIMARY_ABILITIES = {
    "barbarian": "str", "fighter": "str", "paladin": "str", "ranger": "dex", "rogue": "dex", "monk": "dex",
    "cleric": "wis", "druid": "wis", "wizard": "int", "bard": "cha", "sorcerer": "cha", "warlock": "cha",
}

LEVEL_FOUR_SPELLS = {
    "bard": ("minor_illusion", "thunderwave"),
    "cleric": ("hold_person",),
    "druid": ("cure_wounds",),
    "sorcerer": ("ray_of_frost", "shatter"),
    "warlock": ("minor_illusion", "burning_hands"),
    "wizard": ("ray_of_frost", "burning_hands", "shatter"),
}

EXTRA_ATTACK_CLASSES = frozenset({"barbarian", "fighter", "paladin", "ranger", "monk"})

LEVEL_FIVE_SPELLS = {
    "bard": ("dispel_magic",), "cleric": ("dispel_magic",), "druid": ("dispel_magic",),
    "paladin": ("lesser_restoration",), "sorcerer": ("fireball", "dispel_magic"),
    "warlock": ("fireball", "dispel_magic"), "wizard": ("fireball", "dispel_magic"),
}

M24_LEVEL_FIVE_SPELLS = {
    "wizard": ("counterspell",), "sorcerer": ("counterspell",), "warlock": ("counterspell",),
    "cleric": ("spirit_guardians",),
}

M25_LEVEL_FIVE_SPELLS = {
    "bard": ("hypnotic_pattern",),
    "wizard": ("hypnotic_pattern", "haste"),
    "sorcerer": ("hypnotic_pattern", "haste"),
    "warlock": ("hypnotic_pattern",),
    "cleric": ("revivify",),
    "druid": ("revivify",),
}

M26_LEVEL_FIVE_SPELLS = {
    "wizard": ("lightning_bolt",),
    "sorcerer": ("lightning_bolt",),
    "bard": ("silence", "aid"),
    "cleric": ("silence", "aid"),
    "druid": ("spike_growth", "aid"),
    "paladin": ("aid",),
    "ranger": ("silence", "spike_growth", "aid"),
}

LEVEL_FOUR_SPELL_CAPS = {
    "bard": (3, 7), "cleric": (4, 7), "druid": (3, 7), "sorcerer": (5, 7), "wizard": (4, 7),
    "paladin": (0, 5), "ranger": (0, 5), "warlock": (3, 5),
}

LEVEL_FOUR_POOL_GAINS = {
    "fighter": ("second_wind", 1), "paladin": ("lay_on_hands", 5),
    "monk": ("monks_focus", 1), "sorcerer": ("sorcery_points", 1),
}

WEAPONS = {
    "unarmed": {"reach_ft": 5, "flat_damage": 1, "damage_type": "bludgeoning", "ability": "str"},
    "dagger": {"name": "匕首", "reach_ft": 5, "damage": "1d4", "damage_type": "piercing", "ability": "finesse",
               "thrown_range_ft": 20, "thrown_long_range_ft": 60, "weight_lb": 1},
    "greataxe": {"name": "巨斧", "reach_ft": 5, "damage": "1d12", "damage_type": "slashing", "ability": "str"},
    "handaxe": {"name": "手斧", "reach_ft": 5, "damage": "1d6", "damage_type": "slashing", "ability": "str",
                "thrown_range_ft": 20, "thrown_long_range_ft": 60, "weight_lb": 2},
    "javelin": {"name": "标枪", "reach_ft": 5, "damage": "1d6", "damage_type": "piercing", "ability": "str",
                "thrown_range_ft": 30, "thrown_long_range_ft": 120, "weight_lb": 2},
    "mace": {"name": "钉头锤", "reach_ft": 5, "damage": "1d6", "damage_type": "bludgeoning", "ability": "str"},
    "quarterstaff": {"reach_ft": 5, "damage": "1d6", "damage_type": "bludgeoning", "ability": "str"},
    "shortsword": {"reach_ft": 5, "damage": "1d6", "damage_type": "piercing", "ability": "finesse"},
    "longsword": {"reach_ft": 5, "damage": "1d8", "damage_type": "slashing", "ability": "str"},
    "glaive": {"reach_ft": 10, "damage": "1d10", "damage_type": "slashing", "ability": "str"},
    "shortbow": {"range_ft": 80, "long_range_ft": 320, "damage": "1d6", "damage_type": "piercing", "ability": "dex"},
    "longbow": {"name": "长弓", "range_ft": 150, "long_range_ft": 600, "damage": "1d8",
                "damage_type": "piercing", "ability": "dex"},
}

WEAPON_MASTERY = {
    "dagger": "nick", "glaive": "graze", "greataxe": "cleave", "handaxe": "vex",
    "javelin": "slow", "longbow": "slow", "longsword": "sap", "mace": "sap",
    "quarterstaff": "topple", "shortbow": "vex", "shortsword": "vex",
}
WEAPON_NAMES = {
    "dagger": "匕首", "glaive": "长柄刀", "greataxe": "巨斧", "handaxe": "手斧",
    "javelin": "标枪", "longbow": "长弓", "longsword": "长剑", "mace": "钉头锤",
    "quarterstaff": "短棍", "shortbow": "短弓", "shortsword": "短剑",
}
MASTERY_NAMES = {
    "cleave": "顺劈", "graze": "擦伤", "nick": "迅击", "sap": "削弱",
    "slow": "减速", "topple": "绊倒", "vex": "扰乱",
}
LIGHT_WEAPONS = frozenset({"dagger", "handaxe", "shortsword"})
HEAVY_WEAPONS = {"glaive": "str", "greataxe": "str", "longbow": "dex"}
SIMPLE_WEAPONS = frozenset({"dagger", "handaxe", "javelin", "mace", "quarterstaff", "shortbow"})
MASTERY_DEFAULTS = {
    "fighter": ("longsword", "longbow", "dagger"),
    "barbarian": ("greataxe", "handaxe"),
    "paladin": ("longsword", "javelin"),
    "ranger": ("longbow", "shortsword"),
    "rogue": ("shortsword", "dagger"),
}
MASTERY_LEVEL_FOUR = {"fighter": "glaive", "barbarian": "quarterstaff"}
M27_MAGIC_WEAPONS = {"longsword_plus_1": "longsword", "longbow_plus_1": "longbow"}

# The implemented weapons that are simple melee or light martial melee.
MONK_WEAPONS = frozenset({"dagger", "handaxe", "javelin", "mace", "quarterstaff", "shortsword"})

WILD_SHAPE_FORMS = {
    "wolf": {
        "name": "狼", "ac": 12, "speed_ft": 40, "darkvision_ft": 60, "blindsight_ft": 0,
        "abilities": {"str": 14, "dex": 15, "con": 12},
        "skills": {"perception": 5, "stealth": 4},
        "pack_tactics": True,
        "attack": {"id": "wolf_bite", "name": "狼咬", "reach_ft": 5, "attack_bonus": 4,
                   "attack_ability": "str", "damage": "1d6+2", "damage_type": "piercing"},
    },
    "giant_wolf_spider": {
        "name": "巨狼蛛", "ac": 13, "speed_ft": 40, "darkvision_ft": 60, "blindsight_ft": 10,
        "abilities": {"str": 12, "dex": 16, "con": 13},
        "skills": {"perception": 3, "stealth": 7},
        "attack": {"id": "giant_wolf_spider_bite", "name": "巨狼蛛噬咬", "reach_ft": 5, "attack_bonus": 5,
                   "attack_ability": "dex", "damage": "1d4+3", "damage_type": "piercing",
                   "extra_damage_dice": "2d4", "extra_damage_type": "poison"},
    },
}

MONSTERS = {
    "goblin_warrior": {
        "name": "Goblin Warrior", "hp": 10, "ac": 15, "speed_ft": 30, "creature_type": "fey",
        "abilities": dict(str=8, dex=15, con=10, int=10, wis=8, cha=8),
        "attacks": [
            {"id": "scimitar", "reach_ft": 5, "attack_bonus": 4, "damage": "1d6+2",
             "damage_type": "slashing", "advantage_damage": "1d4"},
            {"id": "shortbow", "range_ft": 80, "long_range_ft": 320, "attack_bonus": 4, "damage": "1d6+2",
             "damage_type": "piercing", "advantage_damage": "1d4"},
        ],
    },
    "hobgoblin": {
        "name": "Hobgoblin Warrior", "size": "medium", "hp": 11, "ac": 18, "speed_ft": 30,
        "creature_type": "fey", "cr": "1/2", "initiative_bonus": 3, "proficiency_bonus": 2,
        "abilities": dict(str=13, dex=12, con=12, int=10, wis=10, cha=9),
        "darkvision_ft": 60, "passive_perception": 10, "traits": ["pack_tactics"],
        "attacks": [
            {"id": "longsword", "name": "长剑", "reach_ft": 5, "attack_bonus": 3,
             "damage": "2d10", "damage_modifier": 1, "damage_type": "slashing"},
            {"id": "longbow", "name": "长弓", "range_ft": 150, "long_range_ft": 600, "attack_bonus": 3,
             "damage": "1d8", "damage_modifier": 1, "damage_type": "piercing",
             "extra_damage_dice": "3d4", "extra_damage_type": "poison"},
        ],
    },
    "animated_armor": {
        "name": "Animated Armor", "size": "medium", "hp": 33, "ac": 18, "speed_ft": 25,
        "creature_type": "construct", "cr": "1", "initiative_bonus": 2, "proficiency_bonus": 2,
        "abilities": dict(str=14, dex=11, con=13, int=1, wis=3, cha=1),
        "blindsight_ft": 60, "passive_perception": 6, "multiattack": 2,
        "immunities": ["poison", "psychic"],
        "condition_immunities": ["charmed", "deafened", "exhaustion", "frightened", "paralyzed", "petrified", "poisoned"],
        "attacks": [
            {"id": "slam", "name": "重甲猛击", "reach_ft": 5, "attack_bonus": 4,
             "damage": "1d6", "damage_modifier": 2, "damage_type": "bludgeoning"},
        ],
    },
    "skeleton": {
        "name": "Skeleton", "hp": 13, "ac": 14, "speed_ft": 30, "creature_type": "undead",
        "abilities": dict(str=10, dex=16, con=15, int=6, wis=8, cha=5),
        "vulnerabilities": ["bludgeoning"], "immunities": ["poison"],
        "condition_immunities": ["exhaustion", "poisoned"],
        "attacks": [
            {"id": "shortsword", "reach_ft": 5, "attack_bonus": 5, "damage": "1d6+3", "damage_type": "piercing"},
            {"id": "shortbow", "range_ft": 80, "long_range_ft": 320, "attack_bonus": 5,
             "damage": "1d6+3", "damage_type": "piercing"},
        ],
    },
    "zombie": {
        "name": "Zombie", "hp": 15, "max_hp": 15, "ac": 8, "speed_ft": 20, "creature_type": "undead",
        "abilities": dict(str=13, dex=6, con=16, int=3, wis=6, cha=5),
        "proficiency_bonus": 2, "save_proficiencies": ["wis"], "passive_perception": 8,
        "immunities": ["poison"], "condition_immunities": ["exhaustion", "poisoned"],
        "traits": ["undead_fortitude"],
        "attacks": [
            {"id": "slam", "name": "猛击", "reach_ft": 5, "attack_bonus": 3,
             "damage": "1d8+1", "damage_type": "bludgeoning"},
        ],
    },
}


class Compendium:
    """Pinned server-side compendium. Game commands identify entries by ID."""

    revision = REVISION
    ruleset_id = RULESET_ID
    variant_id = "pure"
    spells = SPELLS
    weapons = WEAPONS
    equipment = EQUIPMENT


DEFAULT_RULES = Compendium()
