"""Take a particular exhibit at its origin before seeking someone's opinion."""
import re

from intent import character_labels


def public_workplace(world, person_name, place_name=""):
    # A publicly named workplace may be visited even when its owner is away.
    places = [key for key,name in world["locations"].items()
              if (place_name in [name,*world.get("place_aliases",{}).get(key,[])]
                  if place_name else person_name in name)]
    return places[0] if len(places)==1 else None


def resolve(world, words):
    parts = [s.strip() for s in re.split(r"[，,。；;]",words) if s.strip()]
    if len(parts) not in (2,3):
        return None
    pickup = re.fullmatch(r"(?:我)?(?:先|小心地?|亲手|自己)?(?:取出|拿起|提起|拿出|拾起)(.+)",parts[0])
    visit = re.fullmatch(r"(?:我)?(?:再|然后)?(?:带着它?|拿着它?|抱着它?)?(?:去|到)([^，。]*?)找(.+?)(?:当面)?(?:认领|辨认|指认|核验|验看|核对)",parts[-1])
    if not pickup or not visit:
        return None
    who = character_labels(world).get(visit[2],set())
    if len(who)!=1:
        return None
    target = next(iter(who))
    choices = []
    for rule_id, rule in world.get("rules",{}).items():
        evidence = rule.get("carry_to_witness",{})
        if pickup[1] in evidence.get("names",[]):
            choices.append((rule_id,evidence))
    if len(choices)!=1:
        return None
    rule_id, evidence = choices[0]
    if len(parts)==3 and parts[1] not in evidence.get("keep_wrapped",[]):
        return None
    # Seek a person at their publicly named workplace. A private live position
    # would reveal where someone went while the player was away.
    destination = public_workplace(world,visit[2],visit[1])
    if not destination:
        return None
    return {"action":"sequence","steps":[("，".join(parts[:-1]),{"action":"story_rule","rule":rule_id}),
            (parts[-1],{"action":"witness","exhibit":evidence["exhibit"],"target":target,"destination":destination})]}
