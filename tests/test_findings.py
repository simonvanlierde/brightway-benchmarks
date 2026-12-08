"""Every finding in docs/findings.md says how to rerun it (.github/CONTRIBUTING.md, "Report a finding")."""

import importlib.util
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ENERGY = DOCS / "data" / "energy-n30-2026-11-30"
# Lifecycle emissions intensity of Dutch generation in 2025, Ember yearly electricity data
# (release of 1 December 2026, CC BY 4.0), as the energy finding cites it.
NL_2025_G_PER_KWH = 253.645


def recipes() -> set[str]:
    text = "\n".join(p.read_text() for p in [ROOT / "justfile", *ROOT.glob("just/*.just")])
    return set(re.findall(r"^@?([a-z][\w-]*)(?:\s[^\n:]*)?:(?!=)", text, re.MULTILINE))


def problems(text: str, known: set[str]) -> list[str]:
    """One line per `###` section that names no rerun, or names one that doesn't exist."""
    out = []
    for section in re.split(r"^(?=### )", text, flags=re.MULTILINE)[1:]:
        title = section.splitlines()[0]
        paths = re.findall(r"\]\((\.\./(?:benchmarks|scripts|src)/[^)#\s]+)", section)
        commands = re.findall(r"`just ([\w-]+)", section)
        out += [f"{title}: {p} is missing" for p in paths if not (DOCS / p).exists()]
        out += [f"{title}: no recipe `just {c}`" for c in commands if c not in known]
        if not paths and not commands:
            out.append(f"{title}: no rerun link")
    return out


def test_every_finding_links_its_rerun() -> None:
    assert problems((DOCS / "findings.md").read_text(), recipes()) == []


def test_problems_catches_missing_and_broken_reruns() -> None:
    text = "### A\nno link\n### B\n[x](../scripts/nope.py) `just nope`\n### C\n`just bench bw2calc`\n"
    assert problems(text, {"bench"}) == [
        "### A: no rerun link",
        "### B: ../scripts/nope.py is missing",
        "### B: no recipe `just nope`",
    ]


def section(text: str, title: str) -> str:
    """The `### title` section of a findings page, up to the next heading."""
    return re.split(r"^(?=##)", text.split(f"### {title}\n", 1)[1], flags=re.MULTILINE)[0]


def energy_lines(data: Path) -> list[str]:
    """The lines of "Energy per first score" that carry a number, rendered from the run's data."""
    spec = importlib.util.spec_from_file_location("energy_summary", ROOT / "scripts" / "energy_summary.py")
    assert spec is not None
    assert spec.loader is not None
    summary = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(summary)
    before, after = (json.loads((data / f"idle-{when}.json").read_text())["idle_w"] for when in ("before", "after"))
    model, microcode, kernel = (line.split(":")[-1].strip() for line in (data / "machine.txt").read_text().splitlines())

    def mg(joules: float) -> float:
        return joules / 3.6e6 * NL_2025_G_PER_KWH * 1000

    rows = {}
    for row, late in zip(
        summary.rows(data / "rounds.jsonl", before), summary.rows(data / "rounds.jsonl", after), strict=True
    ):
        solver = (
            "PyPardiso"
            if "pypardiso" in row.env
            else "UMFPACK, PyPI build"
            if "umfpack" in row.env
            else "SuperLU (SciPy)"
        )
        rows[solver] = (row, late)
    pyp, umf, slu = (rows[s][0] for s in ("PyPardiso", "UMFPACK, PyPI build", "SuperLU (SciPy)"))
    for baseline in (0, 1):  # the text says the ranges above idle are apart with either baseline
        spans = sorted((pair[baseline].low, pair[baseline].high) for pair in rows.values())
        assert all(high < low for (_, high), (low, _) in itertools.pairwise(spans)), spans
    dash, times, divide = "\N{EN DASH}", "\N{MULTIPLICATION SIGN}", "\N{DIVISION SIGN}"
    return [
        (
            f"**On generator v5, a first score used a median of {pyp.above:.0f} J above idle with PyPardiso, "
            f"{umf.above:.0f} J with UMFPACK and {slu.above:.0f} J with SuperLU (measured, CPU package only).**"
        ),
        (
            f"**On the Dutch grid mix of 2025 that is about {mg(pyp.above):.1f}, {mg(umf.above):.1f} and "
            f"{mg(slu.above):.1f} mg CO2e per score (modelled, electricity use only).**"
        ),
        f"Measured: the 30 November 2026 run read the CPU package's energy counter (Intel RAPL) over {pyp.n} first",
        f"Machine: {model}, microcode {microcode}, Linux {kernel}.",
        (
            f"Idle, five minutes each: {before:.2f} W before the samples and {after:.2f} W after, a drift of "
            f"{after - before:+.2f} W ({(after - before) / before:+.1%})."
        ),
        *(
            f"| {solver} | {row.n} | {row.joules:.1f} | {row.above:.1f} | {row.low:.1f}{dash}{row.high:.1f} | "
            f"{late.above:.1f} | {row.temps[0]:g}{dash}{row.temps[1]:g} | {mg(row.above):.2f} |"
            for solver, (row, late) in sorted(rows.items(), key=lambda kv: kv[1][0].above)
        ),
        f"Dutch electricity generation in 2025, {NL_2025_G_PER_KWH} g CO2e/kWh, from",
        (
            f"{pyp.above:.2f} J {divide} 3,600,000 J/kWh {times} {NL_2025_G_PER_KWH} g CO2e/kWh = "
            f"{mg(pyp.above):.2f} mg CO2e."
        ),
    ]


def test_energy_finding_matches_its_data() -> None:
    """Every number in the energy finding comes from its round log, idle baselines and machine file."""
    text = section((DOCS / "findings.md").read_text(), "Energy per first score")
    missing = [line for line in energy_lines(ENERGY) if line not in text.splitlines()]
    assert missing == []
    rest = "\n".join(line for line in text.splitlines() if line not in energy_lines(ENERGY))
    # Outside the rendered lines: dates, the data folder, the 10 s rest, package and EF versions, CC BY 4.0.
    loose = set(re.findall(r"(?<![\w.])\d(?:[\d.,]*\d)?", rest))
    assert loose <= {"2026", "11", "30", "1", "8", "10", "3.1.0", "3.13", "3.1", "4.0"}, loose
