import json


from dialogue_platform import DialoguePlatform


from test_scenario_framework import new_world


class SceneModel:
    def __init__(self, *, reply="", voices=()):
        self.reply = reply
        self.voices = iter(voices)
        self.requests = []

    def call(self, messages, model, **options):
        self.requests.append(messages)
        return self.reply

    def call_stream(self, messages, model, **options):
        self.requests.append(messages)
        yield from next(self.voices)

    def get_agent_runtime(self, name):
        return self, name


def ruling_for(npc_id):
    return {"speakers": [npc_id], "audience": [npc_id], "finished": False, "outcome": "success", "beats": []}


def answer(world, model, proposal, text):
    cues, windows = [], []
    replies = list(DialoguePlatform(model).answers(
        world, proposal, ruling_for(proposal["target"]), text, cue_traces=cues, npc_traces=windows,
    ))
    return ["".join(tokens) for _, _, tokens in replies], cues, windows


def test_first_disclosure_stays_out_of_a_bystander_window_and_rejects_forged_ids():
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    action = {"proposed_action": {"action": "testify", "fact_ids": ["mail_address", "forged"]}}
    model = SceneModel(voices=[[json.dumps(action)], ["我还在整理邮戳。"],
                              [json.dumps(action)], ["我再核对一下。"]])
    proposal = {"action": "talk", "target": "yu"}
    lines, _, windows = answer(world, model, proposal, "小余，有什么能先告诉我？")
    assert lines == ["我还在整理邮戳。"]
    assert "mail_address" not in windows[0]["context_summary"].get("disclosure_options", [])
    assert not world.knows("player", "mail_address") and not world.knows("tong", "mail_address")

    lines, _, windows = answer(world, model, {**proposal, "private": True}, "小余，有什么能先告诉我？")
    assert lines == ["我再核对一下。"]
    assert "mail_address" in windows[0]["context_summary"]["disclosure_options"]
    assert not world.knows("player", "mail_address") and "forged" not in world.state["facts"]
