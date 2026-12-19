#!/usr/bin/env python3
"""Energy per timed sample from a round log: ``energy_summary.py ROUNDLOG [--idle-w W]``.

A round log written with ``BWBENCH_ENERGY=1`` holds each sample's ``energy_j``: what the whole
CPU package used from the end of setup to teardown. For each case and environment this prints
the median joules per sample, the median joules above idle (``--idle-w`` watts times the
sample's wall time, subtracted), the lowest and highest sample of whichever of the two is
reported, the median watts, and the package temperatures (``temp_c``) the samples ended at. The
counter sees every process on the CPU, so the numbers mean something only on a quiet machine.
Samples without energy are left out.
"""

import argparse
import json
from collections.abc import Iterable
from pathlib import Path
from statistics import median
from typing import NamedTuple


class Row(NamedTuple):
    """One case in one environment. ``low`` and ``high`` bound ``above`` when given, else ``joules``."""

    case: str
    env: str
    n: int
    joules: float
    above: float | None
    low: float
    high: float
    watts: float
    temps: tuple[float, float] | None  # lowest and highest temp_c, None when no sample has one


def groups(entries: Iterable[dict]) -> list[tuple[tuple[str, str], list[dict]]]:
    """Round-log ENTRIES by (case with its parameters, environment), sorted."""
    out: dict[tuple[str, str], list[dict]] = {}
    for e in entries:
        case = f"{e['case']}({e['params']})" if e["params"] else e["case"]
        out.setdefault((case, e["env"]), []).append(e)
    return sorted(out.items())


def rows(log: Path, idle_w: float | None = None) -> list[Row]:
    """One row per case and environment, sorted."""
    out = []
    entries = (json.loads(line) for line in log.read_text().splitlines())
    for (case, env), es in groups(e for e in entries if "energy_j" in e):
        gross = [e["energy_j"] for e in es]
        net = None if idle_w is None else [e["energy_j"] - idle_w * e["wall"] for e in es]
        shown = gross if net is None else net
        temps = [e["temp_c"] for e in es if "temp_c" in e]
        out.append(
            Row(
                case,
                env,
                len(es),
                median(gross),
                None if net is None else median(net),
                min(shown),
                max(shown),
                median(e["energy_j"] / e["wall"] for e in es),
                (min(temps), max(temps)) if temps else None,
            )
        )
    return out


def main() -> None:
    """Print the table for the log named on the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--idle-w", type=float, help="the package's idle draw in watts")
    args = parser.parse_args()
    print("| case | environment | samples | median J | median J above idle | range J | median W | °C |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rows(args.log, args.idle_w):
        above = "-" if r.above is None else f"{r.above:.4g}"
        temps = "-" if r.temps is None else f"{r.temps[0]:g}-{r.temps[1]:g}"
        spread = f"{r.low:.4g}-{r.high:.4g}"
        print(f"| {r.case} | {r.env} | {r.n} | {r.joules:.4g} | {above} | {spread} | {r.watts:.3g} | {temps} |")


if __name__ == "__main__":
    main()
