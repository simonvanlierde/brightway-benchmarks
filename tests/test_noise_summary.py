"""scripts/noise_summary.py on a hand-written asv result file."""

import importlib
import json
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def load() -> ModuleType:
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.syspath_prepend(str(SCRIPTS))  # so that asv_results resolves
        return importlib.import_module("noise_summary")


def test_spread_per_case_and_parameter(tmp_path: Path):
    module = load()
    result = {
        "env_name": "env-a",
        "result_columns": ["result", "params", "samples"],
        "results": {
            "bench_lca.SingleScore.time_first_score": [
                [1.0, 2.0],
                [["'smoke'"], ["'LCA'", "'IterativeLCA'"]],
                [[1.0, 1.1, 0.9, 1.0], [2.0, 2.0, 2.0, 4.0]],
            ],
            "bench_lca.SingleScore.track_relative_error": [[0.0], [], [[0.0]]],
            "bench_import.timeraw_import_bw2data": [[0.05], [], [[0.05, 0.051]]],
            # Skipped at every parameter: asv drops the trailing empty samples column.
            "bench_lca.MonteCarlo.time_iterations": [[float("nan")], [["'smoke'"]]],
        },
    }
    (tmp_path / "abc-env-a.json").write_text(json.dumps(result))
    (tmp_path / "machine.json").write_text("{}")
    # A run without --append-samples has no samples column, and adds no rows.
    (tmp_path / "def-env-b.json").write_text(
        json.dumps({"result_columns": ["result", "params"], "results": result["results"]})
    )
    # result_columns sets the order, so samples first reads the same.
    order = ["samples", "params", "result"]
    by_name = {n: dict(zip(result["result_columns"], r, strict=False)) for n, r in result["results"].items()}
    reordered = {n: [cell.get(c) for c in order] for n, cell in by_name.items()}
    env_c = result | {"env_name": "env-c", "result_columns": order, "results": reordered}
    (tmp_path / "ghi-env-c.json").write_text(json.dumps(env_c))
    rows = module.rows(tmp_path)
    assert [r[0] for r in rows] == 2 * [
        "bench_lca.SingleScore.time_first_score('smoke', 'LCA')",
        "bench_lca.SingleScore.time_first_score('smoke', 'IterativeLCA')",
        "bench_import.timeraw_import_bw2data",
    ]
    assert rows[3:] == [(r[0], "env-c", *r[2:]) for r in rows[:3]]
    _case, env, n, median, iqr, spread = rows[1]
    assert (env, n, median, spread) == ("env-a", 4, 2.0, 2.0)
    assert iqr == pytest.approx(0.25)


def test_preempted_samples_are_counted(tmp_path: Path):
    module = load()
    case = {"case": "bench_lca.SingleScore.time_first_score", "params": "'smoke', 'LCA'", "env": "env-a"}
    samples = [
        {"wall": 1.0, "cpu": 0.99, "nivcsw": 2},
        {"wall": 1.15, "cpu": 1.0, "nivcsw": 300},  # waited 13% of its time for the core
        {"wall": 2.0, "cpu": 1.98, "nivcsw": 4},
        {"wall": 1.0, "cpu": 0.88, "child_cpu": 0.11, "nivcsw": 1},  # forked a library search: busy, not preempted
    ]
    (tmp_path / "rounds.jsonl").write_text("".join(json.dumps(case | s) + "\n" for s in samples))
    ((name, env, n, low, most, preempted),) = module.usage_rows(tmp_path / "rounds.jsonl")
    assert (name, env, n, preempted) == ("bench_lca.SingleScore.time_first_score('smoke', 'LCA')", "env-a", 4, 1)
    assert low == pytest.approx(1.0 / 1.15)
    assert most == pytest.approx(300 / 1.15)
