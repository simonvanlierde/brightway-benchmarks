"""Time one catalogue case in this environment: the process ``bwbench compare`` starts per arm and round.

    PYTHONPATH=src:benchmarks python -m bwbench.timecase CASE PARAMS_JSON REPEATS

CASE is a benchmark's key in ``benchmarks/descriptions.toml``, such as
``bench_lca.SingleScore.time_first_score``, and PARAMS_JSON its parameters. The case runs once
untimed, then REPEATS times, each after a fresh setup and checked after the timing, as under
asv. ``$BWBENCH_HIDE`` names modules (comma-separated) to hide before Brightway imports them,
so bw2calc cannot pick that solver. Prints one JSON object: ``seconds`` (the timed calls),
``solver`` (what bw2calc used, the patched one included, or null when the case never imported it or the release does
not say), ``versions``, and ``missing`` (why the case does not
apply here, or null). Ecoinvent-sized cases also report whole-worker peak RSS in bytes on macOS and Linux.
Exits non-zero when the case fails or its check does.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from importlib import import_module, metadata
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bwbench.bench import Bench

_HERE = Path(__file__).resolve().parent
# Installed, the cases ship in the package (pyproject.toml); in a checkout they sit beside src/.
BENCHMARKS = _HERE / "cases" if (_HERE / "cases").is_dir() else _HERE.parents[1] / "benchmarks"
VERSIONS = ("bw2calc", "bw2data", "numpy", "scipy", "pypardiso", "mkl", "scikit-umfpack")


def find(case: str) -> Bench:
    """The ``Bench`` behind a catalogue key: ``<module>.<asv class>.time_<name>``."""
    from bwbench.bench import benches  # noqa: PLC0415

    module, cls, method = case.split(".")
    found, skipped = [], []
    for path in sorted(BENCHMARKS.glob(f"bench_*/{module}.py")):
        try:
            mod = import_module(f"{path.parent.name}.{module}")
        except ModuleNotFoundError as e:  # another package's cases, not installed in this arm
            skipped.append(f"{path.parent.name}: {e}")
            continue
        found += [
            b
            for b in benches(vars(mod))
            if f"time_{b.name}" == method and (b.asv or b.name.title().replace("_", "")) == cls
        ]
    if len(found) != 1:
        msg = f"{case}: {len(found) or 'no such'} benchmark{'s' if found else ''} under {BENCHMARKS}"
        raise LookupError("; ".join([msg, *skipped]))
    return found[0]


def solver() -> str | None:
    """The direct solver bw2calc used, or None when the case never imported bw2calc or it does not say.

    That is the one ``$BWBENCH_SOLVER`` patched in, once bw2calc has called it; else bw2calc's own pick.
    """
    bc = sys.modules.get("bw2calc")
    if bc is None:
        return None
    patched = sys.modules.get("bwbench.solvers")
    if os.environ.get("BWBENCH_SOLVER") and patched is not None and patched.CALLS[0]:
        return os.environ["BWBENCH_SOLVER"]
    if not hasattr(bc, "PYPARDISO"):  # bw2calc before 2.0 does not say which solver it picked
        return None
    return "pypardiso" if bc.PYPARDISO else "umfpack" if getattr(bc, "UMFPACK", False) else "superlu"


def versions() -> dict[str, str]:
    """Installed versions of the packages in ``VERSIONS``."""
    out = {}
    for dist in VERSIONS:
        with contextlib.suppress(metadata.PackageNotFoundError):
            out[dist] = metadata.version(dist)
    return out


def _cache_ecoinvent() -> None:
    """Build the synthetic input in a separate process on a cache miss, outside every arm's peak RSS."""
    from bwbench.profiles import ECOINVENT  # noqa: PLC0415
    from bwbench.synth import cache_folder  # noqa: PLC0415

    if not cache_folder("ecoinvent", ECOINVENT, seed=0, uncertain=False).exists():
        subprocess.run([sys.executable, "-c", "from bwbench.synth import packages; packages('ecoinvent')"], check=True)


def run(case: str, params: dict, repeats: int) -> dict:
    """Time CASE with PARAMS: one untimed call, then REPEATS timed ones."""
    import bwbench  # noqa: PLC0415 - pins the BLAS threads before numpy loads

    bwbench.point_pypardiso_at_mkl()
    large = params.get("size") == "ecoinvent"
    if large:
        _cache_ecoinvent()
    seconds = []
    try:
        b = find(case)
        for i in range(repeats + 1):
            prepared = b.prepare(**params)
            try:
                t0 = time.perf_counter()
                result = prepared()
                elapsed = time.perf_counter() - t0
                prepared.verify(result)
            finally:
                prepared.teardown()
                del prepared  # release cached LU factors before the next setup allocates its own
            if i:
                seconds.append(elapsed)
    except NotImplementedError as e:  # NotApplicable too: the case does not apply to this release or solver
        return {"seconds": [], "solver": solver(), "versions": versions(), "missing": str(e) or type(e).__name__}
    out = {"seconds": seconds, "solver": solver(), "versions": versions(), "missing": None}
    if large and sys.platform in {"darwin", "linux"}:
        out["peak_rss_bytes"] = bwbench.peak_rss_bytes()
    return out


def main(argv: list[str]) -> None:
    """Hide what ``$BWBENCH_HIDE`` names, run the case and print the JSON object."""
    case, params, repeats = argv[0], json.loads(argv[1]), int(argv[2])
    # A None entry makes the import raise ModuleNotFoundError, as if the module were not installed.
    for name in filter(None, os.environ.get("BWBENCH_HIDE", "").split(",")):
        sys.modules[name] = None  # ty: ignore[invalid-assignment]
    print(json.dumps(run(case, params, repeats)))


if __name__ == "__main__":
    main(sys.argv[1:])
