import shutil
from pathlib import Path

import pytest


from game_engine import GameEngine


class Model:
    def __init__(self):
        self.destination = "forge"

    def call(self, messages, model, **options):
        return f'{{"action":"move","destination":"{self.destination}"}}'


@pytest.fixture
def adventure(tmp_path):
    story = Path(__file__).resolve().parents[1] / "data" / "stories" / "emberlight_demo_v1"
    for path in story.glob("*.json"):
        shutil.copy(path, tmp_path)
    model = Model()
    return GameEngine(str(tmp_path), llm=model), model


def test_replay_uses_historical_world_without_writing_any_archive_file(adventure):
    engine, model = adventure
    first = engine.process_turn("我去铁匠铺。", request_id="first")
    model.destination = "tavern"
    second = engine.process_turn("我去酒馆。", request_id="second")
    files = {path: path.read_bytes() for path in engine.conversation_root.iterdir()}

    model.destination = "chapel"
    replay = engine.replay_turn(1, player_text="我去余烬礼拜堂。")

    assert replay["dry_run"] and replay["turn"] == 1
    assert replay["trace"]["world_diff"]["location_from"] == first["trace"]["world_diff"]["location_from"]
    assert replay["trace"]["world_diff"]["location_to"] != first["trace"]["world_diff"]["location_to"]
    assert replay["entries"][0]["text"] == "我去余烬礼拜堂。"
    assert engine.get_world_view() == second["world_view"]
    assert {path: path.read_bytes() for path in engine.conversation_root.iterdir()} == files
