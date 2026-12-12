"""Exercise unsupported but meaningful actions through the real turn endpoints."""
import json
from pathlib import Path
import shutil

import pytest

from llm_client import AdventureError


DEBUG_HEADERS = {"X-Debug-Token": "adjudication-http-test"}


class RefereeStub:
    def __init__(self):
        self.proposal = "{}"
        self.prose = "你贴近包厢门。雨点还在窗上响。"
        self.calls = []

    def call(self, messages, model, *, response_format=None, **options):
        self.calls.append((response_format, messages))
        if response_format:
            if isinstance(self.proposal, AdventureError):
                raise self.proposal
            return self.proposal
        return next(self.prose) if not isinstance(self.prose, str) else self.prose

    @property
    def adjudications(self):
        return [json.loads(messages[-1]["content"]) for form, messages in self.calls if not form]


@pytest.fixture
def adventure_web(tmp_path, monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-adjudication-archive-cookie")
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", DEBUG_HEADERS["X-Debug-Token"])
    monkeypatch.setenv("AIDND_TRACE_DETAILS", "1")
    import main

    bundled = Path(__file__).resolve().parents[1] / "data" / "stories"
    for story_id in ("blood_key", "ember_road"):
        target = tmp_path / story_id
        target.mkdir()
        for source in (bundled / story_id).glob("*.json"):
            shutil.copy(source, target)
    monkeypatch.setattr(main, "STORY_LIBRARY", tmp_path)
    monkeypatch.setattr(main, "STORY_DIR", tmp_path / "blood_key")
    monkeypatch.setattr(main, "_engines", {})
    return main


def open_adventure(main, story_id="blood_key"):
    client = main.app.test_client()
    response = client.post("/api/session/start", json={"story_id": story_id})
    assert response.status_code == 200, response.json
    engine = main._engine(main._story_catalog()[1][story_id], response.json["session_id"])
    model = RefereeStub()
    engine.registry.client = model
    return client, engine, model


def test_real_provider_failure_preserves_existing_retry_semantics(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    model.proposal = AdventureError("模型服务正在限流，请稍后重试。")
    before = engine.snapshot_path.read_bytes()

    response = client.post("/api/turn", json={"player_text": "我要向窗外探身确认隧道还有多远。"})

    assert response.status_code == 503
    assert response.json["error"] == "模型服务正在限流，请稍后重试。"
    assert engine.snapshot_path.read_bytes() == before
