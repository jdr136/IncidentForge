"""
Ground truth must never reach the model (AGENTS.md rule 2).

Everything the investigator is sent — the system prompt and the tool schemas —
must be the same for every incident and must not contain the answer to any
scenario. These tests read the scenario definitions and their fixtures and
check that none of their specific values appear in that text.

The root-cause catalogue and the action catalogue are public by design: they
list every option for every incident, so being listed says nothing about being
correct. The tests below keep them that way.
"""
from __future__ import annotations

import json
import re
import string
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

from app.investigator.prompt import (
    INVESTIGATOR_SYSTEM_PROMPT,
    ROOT_CAUSE_CATALOGUE,
    ROOT_CAUSE_IDS,
    SUBMIT_DIAGNOSIS_DESCRIPTION,
    root_cause_id_schema,
)
from app.investigator.providers.anthropic_adapter import _build_anthropic_tools
from app.investigator.providers.openai_adapter import _build_openai_tools
from app.investigator.tools.registry import AWS_TOOLS, KUBERNETES_TOOLS

_SCENARIOS_ROOT = Path(__file__).resolve().parents[2] / "scenarios"
_ALL_TOOLS = KUBERNETES_TOOLS + AWS_TOOLS

# Values shorter than this are too generic to search for as plain text
# (for example the resource name "api").
_MIN_VALUE_LENGTH = 4


# ── What the model is sent ───────────────────────────────────────────────────

def _system_prompt() -> str:
    return INVESTIGATOR_SYSTEM_PROMPT.format(
        incident_title="TITLE",
        incident_objective="OBJECTIVE",
        remaining_calls=12,
    )


def _tool_schemas() -> dict[str, list[dict]]:
    return {
        "anthropic": _build_anthropic_tools(_ALL_TOOLS),
        "openai": _build_openai_tools(_ALL_TOOLS, 12),
    }


def _root_cause_property(provider: str) -> dict:
    submit = _tool_schemas()[provider][-1]
    schema = submit["input_schema"] if provider == "anthropic" else submit["function"]["parameters"]
    return schema["properties"]["root_cause_id"]


def _model_facing_text() -> str:
    """Every string the investigator receives that does not come from a tool call."""
    parts = [_system_prompt(), SUBMIT_DIAGNOSIS_DESCRIPTION]
    parts += [json.dumps(tools, ensure_ascii=False) for tools in _tool_schemas().values()]
    return "\n".join(parts)


# ── What the scenarios keep private ──────────────────────────────────────────

def _scenarios() -> list[tuple[Path, dict]]:
    paths = sorted(_SCENARIOS_ROOT.glob("*/v*/scenario.yaml"))
    assert paths, "no scenarios found"
    return [(path, yaml.safe_load(path.read_text())) for path in paths]


def _string_leaves(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [leaf for item in value.values() for leaf in _string_leaves(item)]
    if isinstance(value, list):
        return [leaf for item in value for leaf in _string_leaves(item)]
    return []


def _fixture_documents(scenario_path: Path, scenario: dict) -> list[dict]:
    fixture = scenario_path.parent / scenario["setup"]["fixture"]
    return [doc for doc in yaml.safe_load_all(fixture.read_text()) if isinstance(doc, dict)]


def _private_values(scenario_path: Path, scenario: dict) -> set[str]:
    """Scenario- and fixture-specific strings: fault values, names, paths and keys."""
    values: set[str] = {scenario["setup"]["fixture"], scenario["fault"].get("ref", "")}
    values.update(_string_leaves(scenario["fault"].get("parameters", {})))

    for doc in _fixture_documents(scenario_path, scenario):
        # Kubernetes manifests
        values.add((doc.get("metadata") or {}).get("name", ""))
        if doc.get("kind") == "ConfigMap":
            values.update((doc.get("data") or {}).keys())
        containers = (
            doc.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
            if doc.get("kind") == "Deployment" else []
        )
        for container in containers:
            for probe in ("readinessProbe", "livenessProbe"):
                values.add(container.get(probe, {}).get("httpGet", {}).get("path", ""))
        # S3 fixture
        values.add(doc.get("bucket", ""))
        values.update(obj.get("key", "") for obj in doc.get("objects", []))

    return {v for v in values if isinstance(v, str) and len(v) >= _MIN_VALUE_LENGTH}


def _label_pairs(scenario_path: Path, scenario: dict) -> set[tuple[str, str]]:
    """Label pairs from fixture selectors and from the fault itself."""
    pairs: set[tuple[str, str]] = set()
    selectors = [scenario["fault"].get("parameters", {}).get("selector") or {}]
    for doc in _fixture_documents(scenario_path, scenario):
        spec = doc.get("spec") or {}
        if doc.get("kind") == "Service":
            selectors.append(spec.get("selector") or {})
        if doc.get("kind") == "Deployment":
            selectors.append((spec.get("selector") or {}).get("matchLabels") or {})
    for selector in selectors:
        pairs.update((str(k), str(v)) for k, v in selector.items())
    return pairs


def _accepted_catalogue_ids(scenario: dict) -> set[str]:
    return set(scenario["private_expected"]["allowed_root_cause_ids"]) & set(ROOT_CAUSE_IDS)


# ── No scenario answer reaches the model ─────────────────────────────────────

def test_no_scenario_or_fixture_value_reaches_the_model():
    text = _model_facing_text()
    for path, scenario in _scenarios():
        for value in sorted(_private_values(path, scenario)):
            assert value not in text, (
                f"'{value}' from scenario '{scenario['id']}' appears in the "
                "investigator prompt or tool schemas. Use a <placeholder> instead."
            )


def test_no_fixture_label_pair_reaches_the_model():
    text = _model_facing_text()
    for path, scenario in _scenarios():
        for key, value in sorted(_label_pairs(path, scenario)):
            # Matches app=api, app: api and "app": "api", raw or JSON-escaped.
            pattern = rf"\b{re.escape(key)}\W{{1,6}}{re.escape(value)}\b"
            assert not re.search(pattern, text), (
                f"Label {key}={value} from scenario '{scenario['id']}' appears in "
                "the investigator prompt or tool schemas."
            )


def test_accepted_ids_outside_the_catalogue_never_reach_the_model():
    """Aliases are private: only the public catalogue ids may be shown."""
    text = _model_facing_text()
    for _, scenario in _scenarios():
        private_aliases = (
            set(scenario["private_expected"]["allowed_root_cause_ids"]) - set(ROOT_CAUSE_IDS)
        )
        for alias in sorted(private_aliases):
            # Whole-id match: an alias may be a substring of a public catalogue id.
            assert not re.search(rf"\b{re.escape(alias)}\b", text), (
                f"Private alias '{alias}' appears in the prompt"
            )


def test_prompt_varies_only_by_public_incident_fields():
    fields = {name for _, name, _, _ in string.Formatter().parse(INVESTIGATOR_SYSTEM_PROMPT) if name}
    assert fields == {"incident_title", "incident_objective", "remaining_calls"}


def test_action_catalogue_examples_are_placeholders():
    """An example value in the action catalogue must never be a usable answer."""
    entries = re.findall(r"^- (\S+) — parameters: (.*)$", _system_prompt(), flags=re.MULTILINE)
    assert len(entries) >= 4, "action catalogue not found in the system prompt"
    for action, rest in entries:
        parameters, _ = json.JSONDecoder().raw_decode(rest)
        for leaf in _string_leaves(parameters):
            assert re.fullmatch(r"<[^<>]+>", leaf), (
                f"{action}: example value '{leaf}' must be a <placeholder>"
            )


# ── The root-cause catalogue gives nothing away ──────────────────────────────

def test_each_scenario_accepts_exactly_one_catalogue_id():
    """One, so every scenario is answerable; only one, so the answer is unambiguous."""
    for _, scenario in _scenarios():
        accepted = _accepted_catalogue_ids(scenario)
        assert len(accepted) == 1, f"{scenario['id']}: accepted catalogue ids = {sorted(accepted)}"


def test_catalogue_has_wrong_options_for_every_scenario():
    """Each accepted id sits among at least three wrong ids for the same platform."""
    for _, scenario in _scenarios():
        (accepted,) = _accepted_catalogue_ids(scenario)
        platform = accepted.split("_", 1)[0] + "_"
        wrong = [i for i in ROOT_CAUSE_IDS if i.startswith(platform) and i != accepted]
        assert len(wrong) >= 3, f"{scenario['id']}: only {len(wrong)} wrong options"

    accepted_everywhere = {i for _, s in _scenarios() for i in _accepted_catalogue_ids(s)}
    assert len(ROOT_CAUSE_IDS) >= 3 * len(accepted_everywhere)


def test_catalogue_order_carries_no_hint():
    assert ROOT_CAUSE_IDS == sorted(ROOT_CAUSE_IDS)
    assert len(ROOT_CAUSE_IDS) == len(set(ROOT_CAUSE_IDS))


def test_every_catalogue_id_is_listed_once_in_the_system_prompt():
    prompt = _system_prompt()
    for rc_id, description in ROOT_CAUSE_CATALOGUE:
        assert len(re.findall(rf"\b{rc_id}\b", prompt)) == 1, rc_id
        assert description in prompt


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_submit_diagnosis_offers_exactly_the_catalogue(provider):
    prop = _root_cause_property(provider)

    assert prop == root_cause_id_schema()
    assert prop["enum"] == [*ROOT_CAUSE_IDS, "UNKNOWN"]
    # No id may be singled out as an example.
    assert not [rc_id for rc_id in ROOT_CAUSE_IDS if rc_id in prop["description"]]

    schemas = json.dumps(_tool_schemas()[provider])
    for rc_id in ROOT_CAUSE_IDS:
        assert len(re.findall(rf"\b{rc_id}\b", schemas)) == 1, rc_id
