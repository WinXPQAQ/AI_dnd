"""SRD 5.2.1 p.149. Minor Illusion operations inside the kernel's draft.

A stimulus is an effect, never a grid obstacle, item, light or NPC action.
An observer's conclusion is private even when their Study action is visible.
"""
from __future__ import annotations

import re
from dataclasses import replace

from . import kernel
from .grid import distance_ft, position

SPELL = "minor_illusion"

# Scene nouns describe a single sensory stimulus. Free outcome sentences must
# never become facts just because they were embedded in the player's request.
_IMAGE = r"(?:宝箱|箱子?|木桶|桶|坛子|石块|石头|岩石|石柱|墙壁?|门板?|屏风|盾牌|椅子|凳子|桌子|卷轴|脚印|足迹|钥匙|钱袋|金币|雕像|布帘|地毯|背包|瓶子|火把|灯笼|书本?|绳索|笼子|水壶|花盆|剑|盔甲|毯子|窗户|包裹)"
_SOUND = r"(?:脚步|步伐|敲门|敲击|水滴|滴水|碎裂|玻璃破碎|金属碰撞|铃铛?|钟|警报|呼喊|呼救|叫喊|尖叫|低语|耳语|犬吠|狗叫|猫叫|狼嚎|狮吼|雷|风|雨|鼓|音乐|笑|哭|响|咳嗽|开门|关门|说话|喊叫|马蹄|锁链|铁链|吼叫|咆哮|爆炸)声?"
_PREFIX = r"(?:一[个只堵面扇把串阵枚块张盏道口段根幅座]|[小旧破大黑红蓝灰白金银铜铁木石泥湿暗亮色的]|破旧|生锈|腐朽|沾泥|沉重|急促|轻微|轻轻|轻快|响亮|守卫|哥布林|远处|杂乱|细碎|清脆|微弱|低沉|缓慢|密集|盔甲|铠甲|青铜|厚重|普通|华丽|上锁){0,6}"
SUBJECTS = {kind: re.compile(_PREFIX + noun) for kind, noun in (("image", _IMAGE), ("sound", _SOUND))}


def perceives(turn, actor, effect):
    """The cellar uses clear paths for sound and visual sightlines for images."""
    origin = turn.actors[actor].get("pos")
    conditions = turn.conditions(actor)
    if origin is None or conditions & {"dead", "unconscious"}:
        return False
    if effect["form"] == "sound":
        return "deafened" not in conditions and turn.grid.has_clear_path(origin, effect["pos"])
    return "blinded" not in conditions and turn.grid.can_see(origin, effect["pos"])


def _observe(turn, actor, effect):
    if perceives(turn, actor, effect):
        effect["observers"].setdefault(actor, "believes")


def _cast(turn, actor, args):
    turn.keys(args, "spell_id", "form", "subject", "pos", "size_ft")
    kernel.require(args.get("spell_id") == SPELL, "wrong_spell")
    spell = turn.rules.spells[SPELL]
    form, subject = args.get("form"), args.get("subject")
    kernel.require(isinstance(form, str) and form in SUBJECTS and isinstance(subject, str) and len(subject) <= 24
            and SUBJECTS[form].fullmatch(subject), "invalid_stimulus")
    size = args.get("size_ft", 5)
    if form == "image":
        kernel.require(type(size) is int and 1 <= size <= 5, "invalid_size")
    else:
        kernel.require("size_ft" not in args, "sound_has_no_size")
    origin, dest = turn.actors[actor]["pos"], position(args.get("pos"))
    kernel.require(distance_ft(origin, dest) <= spell.range_ft, "out_of_range")
    kernel.require(turn.grid.has_clear_path(origin, dest), "total_cover")
    turn.spend_spell(actor, SPELL, spell, 0)
    for key, prior in list(turn.effects.items()):
        if prior["kind"] == SPELL and prior["owner"] == actor:
            turn.remove_effect(key, "recast")
    _, bonus = turn.spellcasting(actor)
    key = turn.add_effect(SPELL, actor, [], duration_sec=spell.duration_sec, pos=list(dest),
                          form=form, subject=subject, save_dc=8 + bonus, observers={actor: "discerned"})
    effect = turn.effects[key]
    if form == "image":
        effect["size_ft"] = size
    for observer in turn.actors:
        _observe(turn, observer, effect)
    # The caster knows what was made. Other observers receive only their own
    # perception, never a copy of the source effect with owner/DC/beliefs.
    if actor == turn.state.get("player_id", "pc"):
        summary = f"你造出了{subject}的无声幻影。" if form == "image" else f"你模拟出{subject}。"
        turn.event("illusion_created", actor, summary=summary)


def _discern(turn, actor, effect, *, study=False, rolls=(), success=True):
    if success:
        effect["observers"][actor] = "discerned"
    if study:
        summary = "你辨认出了幻象。" if success else "你没能辨出异样。"
    else:
        summary = "影像一触即穿，在你眼中淡了下去。"
    turn.event("illusion_studied" if study else "illusion_touched", actor,
               summary=summary, rolls=rolls, success=success)
    if actor != turn.state.get("player_id", "pc"):
        turn.events[-1] = replace(turn.events[-1], public=False, summary="")


def _interact(turn, actor, args):
    turn.keys(args, "action", "effect_id")
    effect = turn.effects.get(args.get("effect_id"))
    kernel.require(effect and effect["kind"] == SPELL and effect["expires_at_sec"] > turn.state["clock_sec"],
            "no_illusion")
    turn.able(actor)
    kernel.require(perceives(turn, actor, effect), "unperceived")
    _observe(turn, actor, effect)
    if args.get("action") == "touch":
        origin = turn.actors[actor]["pos"]
        kernel.require(effect["form"] == "image" and distance_ft(origin, effect["pos"]) <= 5
                and turn.grid.has_clear_path(origin, effect["pos"]),
                "cannot_touch")
        _discern(turn, actor, effect)
        return
    kernel.require(args.get("action") == "study", "invalid_interaction")
    kernel.require(effect["observers"][actor] != "discerned", "already_discerned")
    turn.spend(actor, "action")
    modifier = turn.modifier(actor, "int")
    if "investigation" in turn.actors[actor].get("skill_proficiencies", ()):
        modifier += turn.proficiency(actor)
    _, value, rolls = turn.test_roll(actor, modifier,
                                     disadvantage=bool(turn.conditions(actor) & {"poisoned", "frightened"}))
    _discern(turn, actor, effect, study=True, rolls=rolls, success=value >= effect["save_dc"])


def execute(turn, command):
    """Dispatch from _Turn.execute after the common actor and pending guards."""
    actor = command.actor_id
    if turn.combat():
        turn.active(actor)
    if command.kind == "cast_spell":
        _cast(turn, actor, command.args)
    else:
        kernel.require(command.kind == "interact_illusion", "invalid_interaction")
        _interact(turn, actor, command.args)


def on_move(turn, actor):
    """Run after each move or teleport. Crossing an image never stops movement."""
    for effect in turn.effects.values():
        if effect["kind"] != SPELL:
            continue
        _observe(turn, actor, effect)
        if (effect["form"] == "image" and turn.actors[actor]["pos"] == effect["pos"]
                and effect["observers"].get(actor) != "discerned"):
            _discern(turn, actor, effect)
