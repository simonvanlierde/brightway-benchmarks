"""Replay a synthetic impact contract with the standard library only, importing no LCA or units package.

The oracle knows only the unit spellings in `RAW_UNITS`, the ones the pinned fixtures use, so its unit
checks agree with a producer for those spellings only. A producer that accepts other spellings of the same
UCUM code (an alias such as `kg CO2-Eq`) can scale a pair this oracle refuses as `unit_mismatch`.
"""

import hashlib
import json
import runpy
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase

FIXTURES = Path(__file__).parent / "fixtures" / "impact-conformance"
CONTRACT_DIGEST = "fa32e3df5862fcdcb5487dfd12e5b13600c41589cf4213da63165d48a7e87234"
SUPPLEMENT_DIGEST = "988408ff065b92a1146da2dc945567c141b5ee0a6c718590e623b23892f75a2a"
STATEMENTS_DIGEST = "af539a88ef034c85a0ff0a50456b64dca23b6aaf73ec3b07a1b9330f1b3f32af"
RAW_UNITS = {
    "kg CO₂e": "kg{CO2-eq}",
    "g CO₂e": "g{CO2-eq}",
    "CTUh": "{CTUh}",
    "m³": "m3",
    "m³ world eq deprived": "m3{world-eq}",
    "mol H+ eq": "mol{H+-eq}",
}
GRAMS = {"kg{CO2-eq}": Decimal(1000), "g{CO2-eq}": Decimal(1)}
# A blank source_unit is well formed: it is the producer's spelling, refused later as a unit mismatch.
REQUIRED_TEXT = ("source_system", "source_label", "provenance")
OPTIONAL_TEXT = (
    "source_release",
    "source_id",
    "source_category",
    "source_quantity",
    "ucum_code",
    "functional_unit",
    "boundary",
)
METHOD_KINDS = ("measured", "modelled", "estimated")
KNOWN_FIELDS = {*REQUIRED_TEXT, *OPTIONAL_TEXT, "source_unit", "method_kind", "flags"}


def present(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def well_formed(profile: object) -> bool:
    """An object with known fields only, nonblank required text, text or null elsewhere, and valid labels."""
    if not isinstance(profile, dict) or not set(profile) <= KNOWN_FIELDS:
        return False
    flags = profile.get("flags")
    flags = [] if flags is None else flags
    return (
        all(present(profile.get(key)) for key in REQUIRED_TEXT)
        and isinstance(profile.get("source_unit"), str)
        and all(isinstance(profile.get(key), (str, type(None))) for key in OPTIONAL_TEXT)
        and profile.get("method_kind") in (*METHOD_KINDS, None)
        and isinstance(flags, list)
        and all(present(flag) for flag in flags)
        and len(set(flags)) == len(flags)
    )


def identity(record: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """Use a producer's release-qualified ID, never its display label."""
    system, release, source_id = (record.get(key) for key in ("source_system", "source_release", "source_id"))
    return system, release, source_id


def refusal(
    source: dict[str, Any],
    target: dict[str, Any],
    aliases: dict[tuple[str | None, str | None, str | None], dict[str, Any]],
) -> str | None:
    """Independent, fixture-only comparison of the declared compatibility grounds."""
    if not (well_formed(source) and well_formed(target)):
        return "malformed_profile"
    left, right = (
        aliases.get(key) if all(present(part) for part in key) else None for key in (identity(source), identity(target))
    )
    for profile, alias in ((source, left), (target, right)):
        if alias is None:
            continue
        raw = profile["source_unit"]
        code = profile.get("ucum_code")
        if code not in alias["ucum_codes"] or RAW_UNITS.get(raw, raw) != code:
            return "unit_mismatch"
        if profile.get("source_category") is not None and profile["source_category"] != alias["category"]:
            return "indicator_mismatch"
        if profile.get("source_quantity") is not None and profile["source_quantity"] != alias.get("source_quantity"):
            return "quantity_mismatch"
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
        (
            None in (source.get("method_kind"), target.get("method_kind"))
            or source["method_kind"] == target["method_kind"],
            "method_kind_mismatch",
        ),
        (source.get("boundary") == target.get("boundary") and present(source.get("boundary")), "boundary_mismatch"),
        (
            source.get("functional_unit") == target.get("functional_unit") and present(source.get("functional_unit")),
            "functional_unit_mismatch",
        ),
    ]
    return next((reason for ok, reason in checks if not ok), None)


def scale_factor(source: dict[str, Any], target: dict[str, Any]) -> Decimal:
    """Equal codes scale unchanged, as the producer does; unequal codes outside `GRAMS` raise KeyError."""
    unit, to = source["ucum_code"], target["ucum_code"]
    return Decimal(1) if unit == to else GRAMS[unit] / GRAMS[to]


def load_pinned_base(path: Path) -> dict[str, Any]:
    contents = path.read_bytes()
    assert hashlib.sha256(contents).hexdigest() == CONTRACT_DIGEST, "v1.json digest does not match the pinned contract"
    return json.loads(contents, parse_float=Decimal)


def load_pinned_statements(path: Path) -> dict[str, Any]:
    contents = path.read_bytes()
    assert hashlib.sha256(contents).hexdigest() == STATEMENTS_DIGEST, (
        "v3.json digest does not match the pinned contract"
    )
    return json.loads(contents, parse_float=Decimal)


def test_pinned_impact_contract() -> None:
    """Match expected outcomes with an independent fixture reader and scale check."""
    fixture = load_pinned_base(FIXTURES / "v1.json")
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
        factor = scale_factor(source, target)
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
    summarize = runpy.run_path(str(FIXTURES.parents[2] / "scripts" / "energy_summary.py"))["rows"]
    (row,) = summarize(path, idle_w=2)
    assert row.joules == 13
    evidence = {
        "source_run": (row.case, row.env),
        "digest": hashlib.sha256(log).hexdigest(),
        "boundary": "CPU package above idle",
        "unit": "J",
        "value": row.above,
        "sample_range": (row.low, row.high),
        "n": row.n,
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


def test_pinned_supplement_refusals() -> None:
    check_pinned_supplement(FIXTURES / "v1.json")


def check_pinned_supplement(base: Path) -> None:
    contents = (FIXTURES / "v2.json").read_bytes()
    assert hashlib.sha256(contents).hexdigest() == SUPPLEMENT_DIGEST
    supplement = json.loads(contents)
    assert supplement["fixture_version"] == 2
    assert supplement["extends_sha256"] == CONTRACT_DIGEST
    original = load_pinned_base(base)
    aliases = {identity(alias): alias for alias in original["aliases"]}
    for case in supplement["refusals"]:
        assert refusal(case["source"], case["target"], aliases) == case["reason"], case["case_id"]


def test_supplement_rejects_modified_base_when_run_alone() -> None:
    with TemporaryDirectory() as directory:
        base = Path(directory) / "v1.json"
        base.write_bytes((FIXTURES / "v1.json").read_bytes() + b"\n")
        # Keep the standalone fixture check runnable without pytest.
        with TestCase().assertRaisesRegex(AssertionError, r"v1\.json digest does not match the pinned contract"):  # noqa: PT027
            check_pinned_supplement(base)


def test_refuse_source_metadata_that_conflicts_with_an_alias() -> None:
    document = load_pinned_base(FIXTURES / "v1.json")
    aliases = {identity(alias): alias for alias in document["aliases"]}
    source, target = (document["profiles"][key] for key in ("100", "grams"))
    for field, value, reason in (
        ("source_category", "water_scarcity", "indicator_mismatch"),
        ("source_quantity", "energy", "quantity_mismatch"),
    ):
        assert refusal(source | {field: value}, target, aliases) == reason
        assert refusal(source, target | {field: value}, aliases) == reason


def test_refuse_malformed_profiles() -> None:
    """A malformed profile is refused with a reason; it neither raises nor compares."""
    # The producer raises on these profiles; the oracle returns a reason instead, so one table checks both sides.
    document = load_pinned_base(FIXTURES / "v1.json")
    aliases = {identity(alias): alias for alias in document["aliases"]}
    source, target = (document["profiles"][key] for key in ("100", "grams"))

    def without(key: str) -> dict[str, Any]:
        return {k: v for k, v in source.items() if k != key}

    malformed: dict[str, Any] = {  # Any: a decoded JSON profile need not be an object.
        "no source_unit": without("source_unit"),
        "extra field": source | {"colour": "blue"},
        "unknown method kind": source | {"method_kind": "Measured"},
        "duplicate flags": source | {"flags": ["a", "a"]},
        "blank flag": source | {"flags": [" "]},
        "no source_label": without("source_label"),
        "no provenance": without("provenance"),
        "blank source_system": source | {"source_system": " "},
        "numeric source_system": source | {"source_system": 1},
        "numeric flag": source | {"flags": [1]},
        "numeric source_release": source | {"source_release": 1.2},
        "numeric source_unit": source | {"source_unit": 1},
        "list boundary": source | {"boundary": ["operational electricity"]},
        "not an object": [],
        "empty text flags": source | {"flags": ""},
        "zero flags": source | {"flags": 0},
        "false flags": source | {"flags": False},
        "object flags": source | {"flags": {}},
    }
    for case, profile in malformed.items():
        assert refusal(profile, target, aliases) == "malformed_profile", case
        assert refusal(target, profile, aliases) == "malformed_profile", case
    # Labels the runtime accepts: no flags, an empty list, and a blank unit spelling, which it refuses
    # as a unit mismatch rather than a malformed profile.
    assert refusal(source | {"flags": []}, target | {"flags": None}, aliases) is None
    assert refusal(source | {"source_unit": " "}, target, aliases) == "unit_mismatch"
    numeric_boundary = {"boundary": 1}
    assert refusal(source | numeric_boundary, target | numeric_boundary, aliases) == "malformed_profile"
    assert refusal(source, target, aliases) is None


def test_pinned_statements() -> None:
    statements = load_pinned_statements(FIXTURES / "v3.json")
    assert statements["fixture_version"] == 3
    assert statements["extends_sha256"] == SUPPLEMENT_DIGEST
    assert tuple(statements["method_kinds"]) == METHOD_KINDS
    # The replay tests loop over these lists, so an emptied list would let them pass.
    assert [case["case_id"] for case in statements["kind_comparisons"]] == [
        "measured-to-estimated",
        "modelled-to-measured",
        "same-kind",
        "target-unlabelled",
    ]
    assert [case["case_id"] for case in statements["rescaling"]] == [
        "g-to-kg-divides-once",
        "g-to-kg-negative",
        "kg-to-g",
    ]


def test_refuse_different_method_kinds() -> None:
    """Two profiles that both name a method kind must name the same one; flags are never compared."""
    document = load_pinned_base(FIXTURES / "v1.json")
    aliases = {identity(alias): alias for alias in document["aliases"]}
    statements = load_pinned_statements(FIXTURES / "v3.json")

    def profile(key: str, kind: str | None) -> dict[str, Any]:
        return document["profiles"][key] | ({"method_kind": kind} if kind else {})

    for case in statements["kind_comparisons"]:
        source, target = profile("100", case["source_kind"]), profile("grams", case["target_kind"])
        assert refusal(source, target, aliases) == case["reason"], case["case_id"]
    other = profile("grams", "estimated") | {"boundary": "other-boundary"}
    assert refusal(profile("100", "measured"), other, aliases) == "method_kind_mismatch"
    measured = profile("grams", "measured") | {"flags": ["other caveat"]}
    assert refusal(profile("100", "measured"), measured, aliases) is None


def test_rescale_pinned_values() -> None:
    """Each pinned value converts by the exact unit factor.

    Decimal matches the producer's single rounding for these pinned values.
    """
    document = load_pinned_base(FIXTURES / "v1.json")
    aliases = {identity(alias): alias for alias in document["aliases"]}
    for case in load_pinned_statements(FIXTURES / "v3.json")["rescaling"]:
        source, target = (document["profiles"][case[key]] for key in ("source", "target"))
        assert refusal(source, target, aliases) is None, case["case_id"]
        assert case["value"] * scale_factor(source, target) == case["expected"], case["case_id"]


def test_scale_grams_to_kilograms() -> None:
    """The pinned observation scales from g to kg by an exact factor of 1/1000."""
    document = load_pinned_base(FIXTURES / "v1.json")
    aliases = {identity(alias): alias for alias in document["aliases"]}
    source, target = (document["profiles"][key] for key in ("grams", "100"))
    assert refusal(source, target, aliases) is None
    factor = scale_factor(source, target)
    assert factor == Decimal("0.001")
    observation = document["observation"]
    scaled = {key: observation[key] * factor for key in ("value", "low", "high")}
    assert scaled == {"value": Decimal("-0.00125"), "low": Decimal("-0.0015"), "high": Decimal("-0.001")}
    # A binary64 producer divides by 1000 once; multiplying by 0.001 can land one ulp off.
    assert float(Decimal(9) * factor) == 9.0 / 1000 != 9.0 * 0.001


def test_scale_factor_by_unit_code() -> None:
    """Equal non-mass codes scale unchanged; unequal codes the oracle cannot convert are refused."""
    assert scale_factor({"ucum_code": "{CTUh}"}, {"ucum_code": "{CTUh}"}) == 1
    with TestCase().assertRaises(KeyError):  # noqa: PT027
        scale_factor({"ucum_code": "m3"}, {"ucum_code": "{CTUh}"})


if __name__ == "__main__":
    test_pinned_impact_contract()
    test_round_log_evidence()
    test_pinned_supplement_refusals()
    test_supplement_rejects_modified_base_when_run_alone()
    test_refuse_source_metadata_that_conflicts_with_an_alias()
    test_refuse_malformed_profiles()
    test_pinned_statements()
    test_refuse_different_method_kinds()
    test_rescale_pinned_values()
    test_scale_grams_to_kilograms()
    test_scale_factor_by_unit_code()
