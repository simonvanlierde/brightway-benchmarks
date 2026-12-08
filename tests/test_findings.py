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


def numbers(text: str) -> list[str]:
    """The numbers in Markdown text, sorted, leaving out link targets and digits inside words (CO2e)."""
    return sorted(re.findall(r"(?<![\w.])\d(?:[\d.,]*\d)?", re.sub(r"\]\([^)]*\)", "]", text)))


def energy_rows(data: Path) -> dict[str, tuple]:
    """Each solver's summary row with the idle before and with the idle after, from the run's data."""
    spec = importlib.util.spec_from_file_location("energy_summary", ROOT / "scripts" / "energy_summary.py")
    assert spec is not None
    assert spec.loader is not None
    summary = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(summary)
    before, after = (json.loads((data / f"idle-{when}.json").read_text())["idle_w"] for when in ("before", "after"))
    log = data / "rounds.jsonl"
    rows = {}
    for row, late in zip(summary.rows(log, before), summary.rows(log, after), strict=True):
        rows[solver_name(row.env)] = (row, late)
    return rows


def solver_name(env: str) -> str:
    return "PyPardiso" if "pypardiso" in env else "UMFPACK, PyPI build" if "umfpack" in env else "SuperLU (SciPy)"


def mg(joules: float) -> float:
    return joules / 3.6e6 * NL_2025_G_PER_KWH * 1000


def energy_lines(data: Path) -> list[str]:
    """The lines of "Energy per first score" that carry a number or a unit, rendered from the run's data."""
    idle = {when: json.loads((data / f"idle-{when}.json").read_text()) for when in ("before", "after")}
    before, after = idle["before"]["idle_w"], idle["after"]["idle_w"]
    drift = after - before
    model, microcode, kernel = (line.split(":")[-1].strip() for line in (data / "machine.txt").read_text().splitlines())
    envs = [json.loads(line)["env"] for line in (data / "rounds.jsonl").read_text().splitlines()]
    order = [solver_name(env).split(" ")[0].rstrip(",") for env in envs[:3]]  # SuperLU, PyPardiso, UMFPACK
    assert all(envs[i : i + 3] == envs[:3] for i in range(0, len(envs), 3)), "the text says every round kept one order"
    rows = energy_rows(data)
    pyp, umf, slu = (rows[s][0] for s in ("PyPardiso", "UMFPACK, PyPI build", "SuperLU (SciPy)"))
    ranked = sorted(rows.items(), key=lambda kv: kv[1][0].above)
    for baseline in (0, 1):  # the text says the ranges above idle are apart with either baseline
        spans = sorted((pair[baseline].low, pair[baseline].high) for pair in rows.values())
        assert all(high < low for (_, high), (low, _) in itertools.pairwise(spans)), spans
    closest = min(rows["UMFPACK, PyPI build"][b].low / rows["PyPardiso"][b].high - 1 for b in (0, 1))
    short = [solver.split(" ")[0].rstrip(",") for solver, _ in ranked]
    dash, times, divide = "\N{EN DASH}", "\N{MULTIPLICATION SIGN}", "\N{DIVISION SIGN}"
    return [
        (
            f"**On generator v5, a first score used a median of {pyp.above:.0f} J above idle with PyPardiso, "
            f"{umf.above:.0f} J with UMFPACK and {slu.above:.0f} J with SuperLU (measured, CPU package only).**"
        ),
        (
            f"**On the Dutch grid mix of 2025 that is about {mg(pyp.above):.2g}, {mg(umf.above):.2g} and "
            f"{mg(slu.above):.2g} mg CO2e per score (modelled, electricity use only).**"
        ),
        f"Measured: the 30 November 2026 run read the CPU package's energy counter (Intel RAPL) over {pyp.n} first",
        f"Each round ran {order[0]}, {order[1]} and {order[2]} in that fixed order, then rested 10 seconds.",
        f"Machine: {model}, microcode {microcode}, Linux {kernel}.",
        (
            f"Idle, five minutes each: {before:.2f} W before the samples and {after:.2f} W after, a drift of "
            f"{drift:+.2f} W ({drift / before:+.1%})."
        ),
        (
            f"That drift is above the 3% the [nightly canary](../scripts/canary.py) lets a workload's time move, "
            f"and the after baseline holds one five-second reading of {max(idle['after']['watts']):.2f} W, so the "
            'energy above idle lies between the "median J above idle" and "with the idle after" columns.'
        ),
        "Each sample subtracts the idle power measured before the samples times its own elapsed time.",
        (
            "| Solver | Samples | Median package J | Median J above idle | Range above idle | "
            "With the idle after | Package °C | Modelled mg CO2e |"
        ),
        *(
            f"| {solver} | {row.n} | {row.joules:.1f} | {row.above:.1f} | {row.low:.1f}{dash}{row.high:.1f} | "
            f"{late.above:.1f} | {row.temps[0]:g}{dash}{row.temps[1]:g} | {mg(row.above):.2g} |"
            for solver, (row, late) in ranked
        ),
        (
            "The three ranges above idle are apart with either baseline, so in this run, with this fixed order, "
            f"{short[0]} used the least, then {short[1]}, then {short[2]}. "
            f"Between PyPardiso and UMFPACK the closest samples are {closest:.0%} apart: a randomized order "
            "is needed to rule out that the position in the round, not the solver, made that gap."
        ),
        f"Dutch electricity generation in 2025, {NL_2025_G_PER_KWH} g CO2e/kWh, from",
        (
            f"{pyp.above:.2f} J {divide} 3,600,000 J/kWh {times} {NL_2025_G_PER_KWH} g CO2e/kWh = "
            f"{mg(pyp.above):.2g} mg CO2e."
        ),
    ]


def test_energy_finding_matches_its_data() -> None:
    """Every number in the energy finding comes from its round log, idle baselines and machine file."""
    text = section((DOCS / "findings.md").read_text(), "Energy per first score")
    lines = energy_lines(ENERGY)
    assert [line for line in lines if line not in text.splitlines()] == []
    rest = "\n".join(line for line in text.splitlines() if line not in lines)
    # Outside the rendered lines: package and EF versions, decision 0008, Ember's year, release and
    # read dates, the factor's year, and CC BY 4.0.
    expected = ["3.1.0", "3.13", "3.1", "0008", "2026", "1", "2026", "8", "2026", "2025", "4.0"]
    assert numbers(rest) == sorted(expected)


def test_changelog_energy_entry_matches_the_finding() -> None:
    """The CHANGELOG's quotable line carries the finding's numbers, rounded as the finding rounds them."""
    changelog = (ROOT / "CHANGELOG.md").read_text()
    entry = re.search(
        r"^- A finding gives \[energy per first score\].*?(?=^- |^#)", changelog, re.DOTALL | re.MULTILINE
    )
    assert entry is not None
    rows = energy_rows(ENERGY)
    pyp, umf, slu = (rows[s][0] for s in ("PyPardiso", "UMFPACK, PyPI build", "SuperLU (SciPy)"))
    expected = [str(pyp.n), f"{pyp.above:.0f}", f"{pyp.low:.1f}", f"{pyp.high:.1f}", f"{mg(pyp.above):.2g}", "2025"]
    expected += [f"{umf.above:.0f}", f"{slu.above:.0f}", "3.1"]
    assert numbers(entry.group()) == sorted(expected)
