from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


CLI = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / "compare_replay.py"))


def run_comparison(*, role="npc", changed=False):
    presets = {"fast": "local-fast", "slow": "local-slow"}
    settings = {"presets": [{"preset_id": key, "model": value} for key, value in presets.items()],
                "narrator_mode": "template"}
    saved = {"session_id": "already-saved", "turn_counter": 5, "world_view": {}, "entries": []}
    requests = []

    def request(path, data=None, *, debug=False):
        requests.append(path)
        if path == "/api/dev/models":
            assert debug and data is None
            return settings
        if path == "/api/session/start":
            assert data == {"dialogue_id": "already-saved"} and not debug
            return saved
        if path == "/api/session":
            assert not debug and data is None
            return {**saved, "turn_counter": 6} if changed and requests.count(path) > 1 else saved
        assert path == "/api/turn/replay" and debug
        assert data["session_id"] == "already-saved" and data["turn"] == 2
        assert data["override_config"].get("narrator_mode") == ("llm" if role == "narrator" else None)
        roles = data["override_config"]["roles"]
        assert list(roles) == [role] and set(roles[role]) == {"preset_id"}
        model = presets[roles[role]["preset_id"]]
        return {"dry_run": True, "turn": 2,
                "entries": [{"kind": "player", "text": "hello"}, {"kind": "npc", "text": "hi"}],
                "trace": {"npcs": [{"model": model, "first_text_ms": 18, "raw_output": "private"}],
                          "dm": {"model": model, "intent_source": "rule"},
                          "narrator": {"model": model, "output_text": ""}}}

    args = SimpleNamespace(archive="already-saved", turn=2, preset_a="fast", preset_b="slow", role=role,
                           repeat=2, narrator_mode=None)
    return CLI["compare"](request, args), requests


def test_interleaved_replay_overrides_one_role_and_exports_only_visible_text():
    report, requests = run_comparison()
    assert [sample["variant"] for sample in report["samples"]] == ["A", "B", "B", "A"]
    assert report["samples"][0]["model_calls"][0]["first_text_ms"] == 18
    assert report["samples"][0]["entries"] == [{"kind": "npc", "speaker": None, "text": "hi"}]
    assert "private" not in str(report)
    assert requests[-2:] == ["/api/session", "/api/dev/models"]


def test_rule_only_dm_reports_no_model_call_and_changed_save_is_rejected():
    report, _ = run_comparison(role="dm")
    assert all(sample["role_status"] == "not_called" for sample in report["samples"])
    with pytest.raises(CLI["ComparisonError"], match="发生变化"):
        run_comparison(changed=True)


def test_narrator_comparison_uses_llm_mode_and_reports_fallback():
    report, _ = run_comparison(role="narrator")
    assert report["narrator_mode"] == "llm"
    assert report["samples"][0]["model_calls"][0]["render_status"] == "fallback"
