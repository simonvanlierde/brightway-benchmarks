"""Replay a synthetic impact contract without importing ecotally or Brightway."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "impact-conformance"
CONTRACT_DIGEST = "fa32e3df5862fcdcb5487dfd12e5b13600c41589cf4213da63165d48a7e87234"
SOURCE_FIELDS = ("source_system", "source_release", "source_id")
GRAMS = {"kg{CO2-eq}": Decimal(1000), "g{CO2-eq}": Decimal(1)}


def identity(record: dict[str, Any]) -> tuple[str, str, str | None]:
    """Use a producer's release-qualified ID, never its display label."""
    system, release, source_id = (record[key] for key in SOURCE_FIELDS)
    return system, release, source_id


def refusal(
    source: dict[str, Any], target: dict[str, Any], aliases: dict[tuple[str, str, str | None], dict[str, Any]]
) -> str | None:
    """Independent, fixture-only comparison of the declared compatibility grounds."""
    left, right = aliases.get(identity(source)), aliases.get(identity(target))
    if left is None or right is None:
        return "unresolved_identity"
    checks = [
        (left["quantity_kind"] == right["quantity_kind"], "quantity_mismatch"),
        (
            (left["category"], left["indicator"], left["indicator_version"])
            == (right["category"], right["indicator"], right["indicator_version"]),
            "indicator_mismatch",
        ),
        (left["implementation"] == right["implementation"], "implementation_mismatch"),
        (source["boundary"] == target["boundary"] and source["boundary"] is not None, "boundary_mismatch"),
        (
            source["functional_unit"] == target["functional_unit"] and source["functional_unit"] is not None,
            "functional_unit_mismatch",
        ),
        (source["ucum_code"] in left["ucum_codes"] and target["ucum_code"] in right["ucum_codes"], "unit_mismatch"),
    ]
    return next((reason for ok, reason in checks if not ok), None)


def test_pinned_impact_contract() -> None:
    """Match expected outcomes with an independent fixture reader and scale check."""
    contents = (FIXTURES / "v1.json").read_bytes()
    assert hashlib.sha256(contents).hexdigest() == CONTRACT_DIGEST
    fixture = json.loads(contents, parse_float=Decimal)
    assert fixture["contract_version"] == "0.2-pilot.1"
    aliases = {identity(alias): alias for alias in fixture["aliases"]}
    assert len(aliases) == len(fixture["aliases"])
    observation = fixture["observation"]
    scaled, refused = 0, 0
    for case in fixture["cases"]:
        source, target = (fixture["profiles"][case[key]] for key in ("source", "target"))
        result = refusal(source, target, aliases)
        if result is not None:
            refused += 1
            assert case["expected"] == {"status": "refused", "reason": result}, case["case_id"]
            continue
        scaled += 1
        factor = GRAMS[source["ucum_code"]] / GRAMS[target["ucum_code"]]
        expected = case["expected"]
        assert expected["status"] == "scaled"
        actual = {key: observation[key] * factor for key in ("value", "low", "high")}
        actual["draws"] = [{**draw, "value": draw["value"] * factor} for draw in observation["draws"]]
        assert actual == expected["observation"]
        assert aliases[identity(source)]["indicator"] == aliases[identity(target)]["indicator"]
    assert (scaled, refused) == (1, 12)


def test_round_log_evidence() -> None:
    """Two original synthetic round-log samples retain their measurement boundary."""
    path = FIXTURES / "rounds.jsonl"
    log = path.read_bytes()
    rows = [json.loads(line) for line in log.splitlines()]
    assert {(row["case"], row["env"]) for row in rows} == {("synthetic.first_score", "synthetic")}
    # This fixture represents only package energy above idle, as in the optional adapter.
    idle_w = 2
    values = [row["energy_j"] - idle_w * row["wall"] for row in rows]
    evidence = {
        "source_run": (rows[0]["case"], rows[0]["env"]),
        "digest": hashlib.sha256(log).hexdigest(),
        "boundary": "CPU package above idle",
        "unit": "J",
        "value": median(values),
        "sample_range": (min(values), max(values)),
        "n": len(values),
    }
    assert evidence == {
        "source_run": ("synthetic.first_score", "synthetic"),
        "digest": "25c0a1e05180077fe776dd213bb103ac3e27274fec69bef988bd9c34f37a3093",
        "boundary": "CPU package above idle",
        "unit": "J",
        "value": 9,
        "sample_range": (7, 11),
        "n": 2,
    }


if __name__ == "__main__":
    test_pinned_impact_contract()
    test_round_log_evidence()
