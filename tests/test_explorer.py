import json

from explorer import ExplorationConfig, PossibilityExplorer


class FakeProvider:
    model_name = "fake/test"

    def __init__(self):
        self.calls = 0
        self.followups = 0

    def complete(self, system, user, temperature=0.4, max_tokens=3000, on_delta=None):
        self.calls += 1
        if self.calls == 1:
            return json.dumps({"tree": [{
                "id": "A", "title": "Pilot", "description": "Run a small pilot",
                "assumptions": ["People will participate"], "dependencies": [],
                "risks": ["Low uptake"], "consequences": ["Learn quickly"],
                "open_questions": ["Who will join?"], "children": [{
                    "id": "A1", "title": "Weekend trial", "description": "Test on weekends",
                    "assumptions": [], "dependencies": [], "risks": [],
                    "consequences": [], "open_questions": [], "children": []
                }]
            }]})
        return json.dumps({"overlooked_options": ["Partner with an existing group"],
                           "assumptions_to_test": ["Test demand first"], "conflicts": [],
                           "missing_information": ["Budget"], "questions": ["Who owns delivery?"]})


def test_exploration_returns_tree_and_challenge():
    provider = FakeProvider()
    explorer = PossibilityExplorer(provider, ExplorationConfig(max_depth=2, max_children=4))
    result = explorer.run("Improve local market visits")
    assert result["tree"][0]["title"] == "Pilot"
    assert result["tree"][0]["children"][0]["title"] == "Weekend trial"
    assert "Partner with an existing group" in result["challenge"]["overlooked_options"]
    assert provider.calls == 2


def test_depth_limit_removes_deeper_nodes():
    provider = FakeProvider()
    explorer = PossibilityExplorer(provider, ExplorationConfig(max_depth=1, max_children=4))
    result = explorer.run("Test")
    assert result["tree"][0]["children"] == []
    assert result["tree"][0]["status"] == "depth_limit_reached"


class FollowupFakeProvider(FakeProvider):
    def complete(self, system, user, temperature=0.4, max_tokens=3000, on_delta=None):
        self.calls += 1
        return json.dumps({"tree": [{
            "id": "A", "title": "Pilot", "description": "Small test",
            "assumptions": [], "dependencies": [], "risks": [],
            "consequences": [], "open_questions": [], "children": []
        }]})

    def complete_followup(self, user, temperature=0.4, max_tokens=3000, on_delta=None):
        self.followups += 1
        return json.dumps({"overlooked_options": ["Alternative route"]})


def test_explorer_uses_provider_followup_when_available():
    provider = FollowupFakeProvider()
    result = PossibilityExplorer(provider).run("Test")
    assert provider.followups == 1
    assert result["challenge"]["overlooked_options"] == ["Alternative route"]


import pytest


@pytest.mark.parametrize("field,value", [
    ("max_depth", True), ("max_depth", 2.5), ("max_depth", "2"),
    ("max_children", False), ("max_children", 3.5), ("max_children", "4"),
    ("timeout_seconds", True), ("timeout_seconds", 30.5), ("timeout_seconds", "90"),
])
def test_config_rejects_non_integer_values(field, value):
    with pytest.raises(ValueError, match=f"{field} must be an integer"):
        ExplorationConfig(**{field: value})


@pytest.mark.parametrize("timeout", [0, -1])
def test_config_rejects_non_positive_timeout(timeout):
    with pytest.raises(ValueError, match="timeout_seconds must be at least 1"):
        ExplorationConfig(timeout_seconds=timeout)


def test_config_preserves_existing_exploration_limit_clamping():
    config = ExplorationConfig(max_depth=9, max_children=1)
    assert config.max_depth == 3
    assert config.max_children == 2
