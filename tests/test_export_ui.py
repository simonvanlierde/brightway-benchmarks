"""scripts/export_ui.py on hand-written asv result files, checked against ui/schema/."""

import hashlib
import importlib
import itertools
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from jsonschema import Draft202012Validator, ValidationError
from jsonschema.protocols import Validator

GIT = shutil.which("git") or "git"
ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "ui" / "schema"
STACK = "-BWBENCH_STACKaaaa1111"
PARAMS = [["'ecoinvent'"], ["'LCA'", "'IterativeLCA'"]]
NAMES = ["size", "cls"]
KINDS = {  # asv's benchmark type, as in benchmarks.json
    "bench_lca.SingleScore.time_first_score": "time",
    "bench_lca.SingleScore.peakmem_first_score": "peakmemory",
    "bench_lca.SingleScore.track_relative_error": "track",
}
INFO = {k: {"type": t, "param_names": NAMES} for k, t in KINDS.items()}
COLUMNS = ["result", "params", "version", "started_at", "duration", "stats_q_25", "stats_q_75"]
TIME = "bench_lca.SingleScore.time_first_score"


def result(commit: str, env: str, date: int, first: list, ci: tuple[list, list]) -> dict:
    """An asv result file with a time case (with its quartiles), peak memory and a track case."""
    res = {
        TIME: [first, PARAMS, "v", 0, 1.0, *ci],
        "bench_lca.SingleScore.peakmem_first_score": [[5e8, 6e8], PARAMS],
        "bench_lca.SingleScore.track_relative_error": [[1e-15, 1e-15], PARAMS],
    }
    return {"commit_hash": commit, "env_name": env, "date": date, "result_columns": COLUMNS, "results": res}


def schema(name: str) -> Validator:
    """A validator for ui/schema/NAME.schema.json that checks formats such as date-time too."""
    return Draft202012Validator(
        json.loads((SCHEMA / f"{name}.schema.json").read_text()), format_checker=Draft202012Validator.FORMAT_CHECKER
    )


@pytest.fixture
def export_ui(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    # Imported by name, so that the other scripts resolve.
    module = importlib.import_module("export_ui")
    # Otava runs in an environment of its own; test_change_points_through_uv runs it for real.
    monkeypatch.setattr(module, "otava", lambda values: [[] for _ in values])
    return module


def layout(tmp_path: Path, files: dict[str, dict], stack: str = "", info: dict = INFO) -> Path:
    """results/s/MACHINE/NAME.json for each "MACHINE/NAME" in FILES, and asv/s.stack.txt."""
    (tmp_path / "results" / "s").mkdir(parents=True)
    (tmp_path / "results" / "s" / "benchmarks.json").write_text(json.dumps({"version": 2} | info))
    for where, data in files.items():
        path = tmp_path / "results" / "s" / f"{where}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))
    (tmp_path / "asv").mkdir()
    if stack:
        (tmp_path / "asv" / "s.stack.txt").write_text(stack)
    return tmp_path / "results"


def run(
    export_ui: ModuleType, results: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[dict, dict[tuple[str, str], dict]]:
    """The index, and each report by (machine name, commit), after an export from RESULTS."""
    monkeypatch.chdir(results.parent)
    out = results.parent / "out"
    index = export_ui.export(results, out)
    assert json.loads((out / "index.json").read_text()) == index
    machines = {m["id"]: m["name"] for m in index["machines"]}
    return index, {
        (machines[r["machine"]], r["commit"]): json.loads((out / r["path"]).read_text()) for r in index["reports"]
    }


def value(index: dict, report: dict, params: list[str], env: str, measure: str = "latency") -> dict:
    """The metric for the time case at PARAMS in ENV, looked up through the index as the UI does."""
    envs = {e["id"]: e["name"] for e in index["environments"]}
    benchmarks = {b["id"]: b["name"] for b in index["benchmarks"]}
    (case,) = [
        c
        for c in index["cases"]
        if c["params"] == params and envs[c["environment"]] == env and benchmarks[c["benchmark"]] == TIME
    ]
    return report[case["id"]][measure]


def test_one_metric_per_case_parameters_and_environment(export_ui: ModuleType):
    data = result("ab" * 20, "uv-py3.12-umfpack" + STACK, 0, [9.05, None], ([9.0, None], [9.1, None]))
    out = export_ui.metrics(data, KINDS)
    # Seconds become latency in nanoseconds, with the samples' quartiles as the bounds.
    first = [m for n, p, _, m in out if n == TIME and p == ("'ecoinvent'", "'LCA'")]
    assert first == [{"value": pytest.approx(9.05e9), "lower_value": 9.0e9, "upper_value": pytest.approx(9.1e9)}]
    # A failed case (None) has no metric; peak memory is its own measure; track_ cases are left out.
    assert not [p for n, p, _, _ in out if n == TIME and p == ("'ecoinvent'", "'IterativeLCA'")]
    assert {(n.rsplit(".", 1)[1], measure) for n, _, measure, _ in out} == {
        ("time_first_score", "latency"),
        ("peakmem_first_score", "peak-memory"),
    }


def test_the_measure_comes_from_the_asv_type_not_the_name(export_ui: ModuleType):
    data = result("ab" * 20, "e", 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))
    data["results"]["bench_x.Odd.track_wall_time"] = [[3.0], [["1"]]]
    # A track_ name asv reports as a time still counts, and a time_ name of another type does not.
    kinds = KINDS | {"bench_x.Odd.track_wall_time": "time", TIME: "track"}
    measures = {(n, m) for n, _, m, _ in export_ui.metrics(data, kinds)}
    assert ("bench_x.Odd.track_wall_time", "latency") in measures
    assert not [n for n, _ in measures if n == TIME]


def test_a_skipped_case_and_a_case_without_parameters(export_ui: ModuleType):
    data = result("ab" * 20, "e", 0, [math.nan, 1.0], ([math.nan, 1.0], [math.nan, 1.0]))
    data["results"]["bench_import.timeraw_import_bw2calc"] = [0.5]
    out = export_ui.metrics(data, KINDS | {"bench_import.timeraw_import_bw2calc": "time"})
    assert not [p for n, p, _, _ in out if n == TIME and p == ("'ecoinvent'", "'LCA'")]  # NaN: skipped
    assert ("bench_import.timeraw_import_bw2calc", (), "latency", {"value": pytest.approx(5e8)}) in out


def test_bounds_are_read_per_parameter_set(export_ui: ModuleType):
    # The first parameter set has no interval, the second has one: its bounds are its own.
    data = result("ab" * 20, "e", 0, [1.0, 2.0], ([None, 1.9], [None, 2.1]))
    out = {p: m for n, p, _, m in export_ui.metrics(data, KINDS) if n == TIME}
    assert out[("'ecoinvent'", "'LCA'")] == {"value": 1e9}
    second = out[("'ecoinvent'", "'IterativeLCA'")]
    assert (second["lower_value"], second["upper_value"]) == pytest.approx((1.9e9, 2.1e9))


def test_one_report_per_machine_and_commit_oldest_first(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    old, new = "11" * 20, "22" * 20
    files = {
        f"m/{c[:8]}-{env}": result(c, env + STACK, date, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))
        for c, date, env in [(new, 2_000_000, "a"), (old, 1_000_000, "a"), (old, 1_000_000, "b")]
    }
    files["n/22222222-a"] = result(new, "a" + STACK, 2_000_000, [3.0, 4.0], ([3.0, 4.0], [3.0, 4.0]))
    index, reports = run(export_ui, layout(tmp_path, files), monkeypatch)
    # Each machine folder is a machine of its own, so its results are never pooled with another's.
    assert sorted(reports) == [("m", old), ("m", new), ("n", new)]
    assert value(index, reports["m", new], ["'ecoinvent'", "'LCA'"], "a")["value"] == 1e9
    assert value(index, reports["n", new], ["'ecoinvent'", "'LCA'"], "a")["value"] == 3e9
    assert len(reports["m", old]) == 2 * 2 * 2  # both environments, both measures, both parameter sets
    # Commits oldest first; asv's date is in milliseconds.
    assert [(c["id"], c["date"]) for c in index["commits"]] == [
        (old, "1970-01-01T00:16:40Z"),
        (new, "1970-01-01T00:33:20Z"),
    ]


def test_a_point_invalid_toml_lists_is_left_out(export_ui: ModuleType):
    bad, good = "11" * 20, "22" * 20
    entry = {"benchmark": TIME, "params": {"cls": "IterativeLCA"}, "commits": [bad], "reason": "r", "link": "l"}
    catalog = export_ui.Catalog(invalid=[entry])

    def points(commit: str) -> set[tuple[str, ...]]:
        report = catalog.report("s", [result(commit, "e", 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))], INFO)
        cases = {c["id"]: tuple(c["params"]) for c in catalog.cases.values()}
        return {cases[case] for case, metric in report.items() if "latency" in metric}

    # The listed value at the listed commit goes; another value, or the same value at another commit, stays.
    assert points(bad) == {("'ecoinvent'", "'LCA'")}
    assert points(good) == {("'ecoinvent'", "'LCA'"), ("'ecoinvent'", "'IterativeLCA'")}


def test_invalid_toml_entries_are_complete_with_full_commits(export_ui: ModuleType):
    for entry in export_ui.Catalog().invalid:
        assert all(re.fullmatch(r"[0-9a-f]{40}", c) for c in entry["commits"])
        assert entry.keys() >= {"benchmark", "params", "commits", "reason", "link"}


def test_one_stack_per_commit_and_environment(export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    commit = "44" * 20
    current = hashlib.sha256(b"numpy==2.5.3\n").hexdigest()[:8]
    files = {
        f"m/{commit[:8]}-{stack}": result(commit, f"a-BWBENCH_STACK{stack}", 0, [v, 1.0], ([v, 1.0], [v, 1.0]))
        for stack, v in [("00000000", 10.4), (current, 12.5), ("ffffffff", 15.4)]
    }
    # The current stack (asv/s.stack.txt) wins over the others, whatever order the files load in.
    index, reports = run(export_ui, layout(tmp_path, files, "numpy==2.5.3\n"), monkeypatch)
    assert value(index, reports["m", commit], ["'ecoinvent'", "'LCA'"], "a")["value"] == pytest.approx(12.5e9)
    # With no result on the current stack, the lowest stack hash wins.
    del files[f"m/{commit[:8]}-{current}"]
    index, reports = run(export_ui, layout(tmp_path / "x", files, "numpy==2.5.3\n"), monkeypatch)
    assert value(index, reports["m", commit], ["'ecoinvent'", "'LCA'"], "a")["value"] == pytest.approx(10.4e9)


def test_the_winning_stack_takes_the_cases_it_lacks_from_the_losing_stacks(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    commit = "45" * 20
    current = hashlib.sha256(b"numpy==2.5.3\n").hexdigest()[:8]
    old = result(commit, "a-BWBENCH_STACK00000000", 0, [10.4, 3.0], ([10.4, 3.0], [10.4, 3.0]))
    # A rerun on the current stack of one case at one parameter set, which it skipped.
    new = old | {"env_name": f"a-BWBENCH_STACK{current}", "results": {TIME: [[math.nan], [["'ecoinvent'"], ["'LCA'"]]]}}
    files = {f"m/{commit[:8]}-old": old, f"m/{commit[:8]}-new": new}
    index, reports = run(export_ui, layout(tmp_path, files, "numpy==2.5.3\n"), monkeypatch)
    report = reports["m", commit]
    # The cell the current stack skipped stays skipped; the cells and case it did not run come from the older stack.
    with pytest.raises(ValueError, match="not enough values"):  # no such case in the index
        value(index, report, ["'ecoinvent'", "'LCA'"], "a")
    assert value(index, report, ["'ecoinvent'", "'IterativeLCA'"], "a")["value"] == pytest.approx(3.0e9)
    assert sorted(m["peak-memory"]["value"] for m in report.values() if "peak-memory" in m) == [5e8, 6e8]


def test_a_result_of_an_older_benchmark_version_is_left_out(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    old, new = "55" * 20, "66" * 20
    info = {k: v | {"version": "5-x"} for k, v in INFO.items()}

    def stamped(commit: str, stack: str, version: str, v: float) -> dict:
        data = result(commit, f"a-BWBENCH_STACK{stack}", 0, [v, 1.0], ([v, 1.0], [v, 1.0]))
        for row in data["results"].values():
            row[2:3] = [version]  # the TIME row has the column, the others gain it
        return data

    files = {
        f"m/{old[:8]}-1": stamped(old, "00000000", "3-x", 10.0),  # only a stale result: no report
        f"m/{new[:8]}-1": stamped(new, "00000000", "3-x", 10.0),  # lowest stack hash, but stale
        f"m/{new[:8]}-2": stamped(new, "ffffffff", "5-x", 15.0),
    }
    index, reports = run(export_ui, layout(tmp_path, files, info=info), monkeypatch)
    assert list(reports) == [("m", new)]
    assert value(index, reports["m", new], ["'ecoinvent'", "'LCA'"], "a")["value"] == pytest.approx(15e9)


def test_a_file_keeps_its_current_cases_and_drops_its_stale_ones(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    commit = "77" * 20
    info = {k: v | {"version": "5-x"} for k, v in INFO.items()}
    data = result(commit, "a" + STACK, 0, [10.0, 1.0], ([10.0, 1.0], [10.0, 1.0]))
    data["results"][TIME][2] = "5-x"
    data["results"]["bench_lca.SingleScore.peakmem_first_score"][2:3] = ["3-x"]
    index, reports = run(export_ui, layout(tmp_path, {f"m/{commit[:8]}-1": data}, info=info), monkeypatch)
    report = reports["m", commit]
    assert value(index, report, ["'ecoinvent'", "'LCA'"], "a")["value"] == pytest.approx(10e9)
    assert not [m for case in report.values() for m in case if m != "latency"]


def test_a_case_written_twice_is_refused(export_ui: ModuleType):
    data = result("ab" * 20, "e" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))
    with pytest.raises(SystemExit, match="twice in one report"):
        export_ui.Catalog().report("s", [data, data], INFO)


def test_ids_are_stable_slugs_unique_when_names_differ_only_at_the_end(export_ui: ModuleType):
    a = "bench_lca.MultiScores.time_scores('ecoinvent', 1, 'MultiLCA') [uv-py3.12-numpy2.5.3-scipy1.18.1]"
    b = a.replace("[uv-py3.12", "[uv-py3.13")
    assert export_ui.slug(a) != export_ui.slug(b)
    assert len(export_ui.slug(a)) <= 64
    assert export_ui.slug(a) == "bench-lca-multiscores-time-scores-ecoinvent-1-multi-122957eba918"  # links use it


def test_the_export_follows_the_schema(export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    files = {
        f"m/{c[:8]}-a": result(c, "a" + STACK, date, [1.0, None], ([0.9, None], [1.1, None]))
        for c, date in [("11" * 20, 1_000_000), ("22" * 20, 2_000_000)]
    }
    results = layout(tmp_path, files)
    (results.parent / "asv" / "s.hashes").write_text("1111111111111111111111111111111111111111\n")
    index, reports = run(export_ui, results, monkeypatch)
    schema("index").validate(index)
    check = schema("report")
    for report in reports.values():
        check.validate(report)
    # Hash-only experiments remain in the history without becoming releases.
    assert [c.get("release") for c in index["commits"]] == [None, None]
    # Every id a record names is one the index defines.
    ids = {k: {x["id"] for x in index[k]} for k in ("groups", "measures", "machines", "environments", "benchmarks")}
    assert {m for b in index["benchmarks"] for m in b["measures"]} <= ids["measures"]
    assert {c["benchmark"] for c in index["cases"]} == ids["benchmarks"]
    assert {c["environment"] for c in index["cases"]} == ids["environments"]
    assert {r["machine"] for r in index["reports"]} == ids["machines"]
    assert {r["group"] for r in index["reports"]} == ids["groups"]
    cases = {c["id"] for c in index["cases"]}
    assert all(report.keys() <= cases for report in reports.values())
    # Each metric is in a measure its benchmark lists, and its bounds hold its value.
    measures = {
        c["id"]: {*next(b for b in index["benchmarks"] if b["id"] == c["benchmark"])["measures"]}
        for c in index["cases"]
    }
    for report in reports.values():
        for case, metrics in report.items():
            assert metrics.keys() <= measures[case]
            for m in metrics.values():
                assert m.get("lower_value", m["value"]) <= m["value"] <= m.get("upper_value", m["value"])
    assert {m["id"]: (m["better"], m["statistic"]) for m in index["measures"]} == {
        "latency": ("lower", "median"),
        "peak-memory": ("lower", "max"),
    }
    # The axes hold the values that ran: IterativeLCA failed in every commit.
    assert [(a["name"], a["values"], a["labels"]) for a in index["benchmarks"][0]["params"]] == [
        ("size", ["'ecoinvent'"], ["ecoinvent"]),
        ("cls", ["'LCA'"], ["LCA"]),
    ]


@pytest.mark.parametrize("folder", ["data", "real"])
def test_the_ui_fixtures_follow_the_schema(folder: str):
    # The UI's tests read these through its own validator; this one keeps both readings in step,
    # and catches a tool that rewrote an id in one file but not the others.
    data = ROOT / "ui" / "test" / "fixtures" / folder
    index = json.loads((data / "index.json").read_text())
    schema("index").validate(index)
    check = schema("report")
    cases = {c["id"] for c in index["cases"]}
    for report in index["reports"]:
        body = json.loads((data / report["path"]).read_text())
        check.validate(body)
        assert body.keys() <= cases, report["path"]
    # Changes come grouped by series, each oldest first; and no report file is left unlisted.
    order = {(c["group"], c["id"]): (c["date"], c["id"]) for c in index["commits"]}
    group = {c["id"]: b["group"] for c in index["cases"] for b in index["benchmarks"] if b["id"] == c["benchmark"]}
    keys = [
        ((c["case"], c["machine"], c["measure"]), order[group[c["case"]], c["commit"]])
        for c in index.get("changes", [])
    ]
    assert keys == sorted(keys)
    listed = {data / r["path"] for r in index["reports"]}
    assert set((data / "reports").rglob("*.json")) <= listed


def test_a_parameter_count_mismatch_is_skipped_with_one_warning(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    files = {
        f"m/{c[:8]}-a": result(c, "a" + STACK, date, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))
        for c, date in [("11" * 20, 1_000_000), ("22" * 20, 2_000_000)]
    }
    info = INFO | {TIME: {"type": "time", "param_names": ["size"]}}  # the results have two
    index, reports = run(export_ui, layout(tmp_path, files, info=info), monkeypatch)
    assert [b["name"] for b in index["benchmarks"]] == ["bench_lca.SingleScore.peakmem_first_score"]
    assert all(len(r) == 2 for r in reports.values())  # peak memory's two parameter sets
    warnings = capsys.readouterr().err.splitlines()
    assert warnings == [f"export_ui: s {TIME} has 2 parameters where benchmarks.json names 1; skipped"]


def test_a_nan_bound_is_left_out(export_ui: ModuleType):
    data = result("ab" * 20, "e", 0, [1.0, 2.0], ([math.nan, 1.9], [1.1, math.inf]))
    out = {p: m for n, p, _, m in export_ui.metrics(data, KINDS) if n == TIME}
    assert out == {("'ecoinvent'", "'LCA'"): {"value": 1e9}, ("'ecoinvent'", "'IterativeLCA'"): {"value": 2e9}}


def test_nan_is_never_written(export_ui: ModuleType, tmp_path: Path):
    # NaN is not JSON: the browser's parser would refuse the whole file.
    with pytest.raises(ValueError, match="not JSON compliant"):
        export_ui.write(tmp_path / "x.json", {"case": {"latency": {"value": math.nan}}})


def test_bounds_that_do_not_hold_the_value_are_left_out(export_ui: ModuleType):
    data = result("ab" * 20, "e", 0, [1.0, 2.0], ([1.1, 1.9], [1.2, 2.1]))  # 1.0 is below its interval
    out = {p: m for n, p, _, m in export_ui.metrics(data, KINDS) if n == TIME}
    assert out[("'ecoinvent'", "'LCA'")] == {"value": 1e9}
    assert out[("'ecoinvent'", "'IterativeLCA'")]["lower_value"] == pytest.approx(1.9e9)


def test_a_release_tag_resolves_through_the_mirror(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    # asv's mirror: a bare repository with one commit, tagged 1.0. 2.0 is in the hashes file only.
    mirror = tmp_path / ".asv" / "s"
    git = [GIT, "--git-dir", str(mirror)]
    subprocess.run([GIT, "init", "-q", "--bare", str(mirror)], check=True)
    tree = subprocess.run([*git, "mktree"], input="", capture_output=True, text=True, check=True).stdout.strip()
    commit = subprocess.run(
        [*git, "-c", "user.name=t", "-c", "user.email=t@t.test", "commit-tree", tree, "-m", "1.0"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    subprocess.run([*git, "tag", "1.0", commit], check=True)
    files = {f"m/{commit[:8]}-a": result(commit, "a" + STACK, 1_000_000, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    results = layout(tmp_path, files)
    (tmp_path / "asv" / "s.hashes").write_text("1.0\n2.0\n")
    index, _ = run(export_ui, results, monkeypatch)
    assert [(c["id"], c.get("release")) for c in index["commits"]] == [(commit, "1.0")]
    assert capsys.readouterr().err == "export_ui: .asv/s lacks 2.0; `just bench s` refreshes it\n"


def test_a_fork_commit_is_not_the_latest_release(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    commits = [("11" * 20, 1.0), ("22" * 20, 1.5), ("33" * 20, 3.0)]
    files = {
        f"m/{c[:8]}-a": result(c, "a" + STACK, (i + 1) * 1_000_000, [v, None], ([v, None], [v, None]))
        for i, (c, v) in enumerate(commits)
    }
    results = layout(tmp_path, files)
    (tmp_path / "asv" / "s.hashes").write_text(f"1.0\n2.0\n{commits[-1][0]}\n")
    release_changes = importlib.import_module("release_changes")
    monkeypatch.setattr(release_changes, "sha", lambda _, tag: {"1.0": "11111111", "2.0": "22222222"}.get(tag, tag[:8]))
    index, reports = run(export_ui, results, monkeypatch)
    assert [c.get("release") for c in index["commits"]] == ["1.0", "2.0", None]
    assert len(reports) == 3
    assert [(c["baseline"], c["commit"]) for c in index["changes"] if c["method"] == "release"] == [
        (commits[0][0], commits[1][0])
    ]


def test_axes_follow_benchmarks_json_and_show_plain_values(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {f"m/{'11' * 4}-a": result("11" * 20, "a" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    files["m/11111111-a"]["results"][TIME][1] = [["'ecoinvent'"], ["'LCA'", "'IterativeLCA'", "<lambda>"]]
    files["m/11111111-a"]["results"][TIME] = [[1.0, 2.0, 3.0], files["m/11111111-a"]["results"][TIME][1]]
    # benchmarks.json lists the axes in their own order, with a size that never ran here.
    params = [["'smoke'", "'ecoinvent'"], ["'IterativeLCA'", "'LCA'"]]
    info = INFO | {TIME: {"type": "time", "param_names": NAMES, "params": params}}
    index, _ = run(export_ui, layout(tmp_path, files, info=info), monkeypatch)
    (time,) = [b for b in index["benchmarks"] if b["name"] == TIME]
    shown = ("name", "values", "labels")
    assert [{k: a[k] for k in shown} for a in time["params"]] == [
        {"name": "size", "values": ["'ecoinvent'"], "labels": ["ecoinvent"]},
        # Listed values first, in benchmarks.json's order; then the rest as they came. Text that
        # is not a Python literal is shown as it is.
        {
            "name": "cls",
            "values": ["'IterativeLCA'", "'LCA'", "<lambda>"],
            "labels": ["IterativeLCA", "LCA", "<lambda>"],
        },
    ]
    assert {tuple(c["params"]) for c in index["cases"] if c["benchmark"] == time["id"]} == {
        ("'ecoinvent'", "'LCA'"),
        ("'ecoinvent'", "'IterativeLCA'"),
        ("'ecoinvent'", "<lambda>"),
    }


def test_descriptions_follow_the_shown_values(export_ui: ModuleType):
    bench = {
        "name": "b",
        "params": [
            {"name": "cls", "values": ["'LCA'", "'Other'"], "labels": ["LCA", "Other"]},
            {"name": "unknown", "values": ["1"]},
        ],
    }
    about = {
        "benchmarks": {"b": "Bee."},
        "params": {"cls": "The class."},
        "values": {"cls": {"LCA": "Direct."}},
        "labels": {"benchmarks": {"b": "B"}, "params": {"cls": "Class"}},
    }
    export_ui.describe([bench], about)
    assert bench["description"] == "Bee."
    assert bench["label"] == "B"
    assert bench["params"][0] == {
        "name": "cls",
        "label": "Class",
        "values": ["'LCA'", "'Other'"],
        "labels": ["LCA", "Other"],
        "description": "The class.",
        "notes": ["Direct.", ""],
    }
    assert bench["params"][1] == {"name": "unknown", "values": ["1"]}


def test_links_follow_the_shown_values_and_the_solver(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {
        f"m/11111111-{i}": result("11" * 20, env + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))
        for i, env in enumerate(["uv-py3.12-pypardiso", "uv-py3.12"])
    }
    results = layout(tmp_path, files)
    (tmp_path / "asv" / "s.json").write_text(json.dumps({"benchmark_dir": "../benchmarks/bench_bw2calc"}))
    about = tmp_path / "descriptions.toml"
    about.write_text(
        '[links.solvers]\nPyPardiso = "https://example.org/pardiso"\n'
        '[links.values.cls]\nIterativeLCA = "https://example.org/iterative"\n'
        '[links.groups.s]\ndocs = "https://example.org/s"\nsource = "https://example.org/src"\n'
        'issues = "https://example.org/issues"\n'
    )
    monkeypatch.setattr(export_ui, "DESCRIPTIONS", about)
    monkeypatch.setattr(export_ui, "FINDINGS", tmp_path / "none.toml")
    monkeypatch.setattr(export_ui, "codspeed_tests", lambda *_: {"bench_lca": {"first_score"}})
    (tmp_path / "none.toml").write_text("findings = []\n")
    index, _ = run(export_ui, results, monkeypatch)
    schema("index").validate(index)
    assert {e.get("label"): e.get("url") for e in index["environments"]} == {
        "PyPardiso": "https://example.org/pardiso",
        "SuperLU": None,
    }
    bench = next(b for b in index["benchmarks"] if b["name"] == TIME)
    assert bench["params"][1]["links"] == ["", "https://example.org/iterative"]
    assert bench["url"].endswith("/blob/main/benchmarks/bench_bw2calc/bench_lca.py")
    assert bench["codspeed"].startswith(
        f"{export_ui.CODSPEED}/benchmarks/benchmarks/codspeed/test_s.py::test_first_score"
    )
    assert index["groups"][0]["url"] == "https://example.org/s"
    assert index["groups"][0]["links"] == [
        {"name": "Source", "url": "https://example.org/src"},
        {"name": "Issues and pull requests from these benchmarks", "url": "https://example.org/issues"},
    ]


def test_codspeed_url_follows_the_pytest_test_id(export_ui: ModuleType):
    tests = export_ui.codspeed_tests("bw2calc", ROOT)  # read from the real suite, as the export does
    assert "first_score" in tests["bench_lca"]
    assert export_ui.codspeed_tests("bw2calc-conda", ROOT) == {}
    axes = [
        {"name": "size", "values": ["'ecoinvent'"], "labels": ["ecoinvent"]},
        {"name": "cls", "values": ["'LCA'"], "labels": ["LCA"]},
    ]
    bench = {"name": "bench_lca.SingleScore.time_first_score", "params": axes}
    assert export_ui.codspeed_url(bench, "bw2calc", tests, {"params": {"size": "smoke"}}) == (
        "https://app.codspeed.io/simonvanlierde/brightway-benchmarks/benchmarks/benchmarks/codspeed/"
        "test_bw2calc.py::test_first_score%5BLCA-smoke%5D?runnerMode=Simulation"
    )
    # An asv track_ method and a benchmark outside the re-exported modules have no test.
    for name in ["bench_lca.SingleScore.track_relative_error", "bench_import.Other.time_first_score"]:
        assert export_ui.codspeed_url(bench | {"name": name}, "bw2calc", tests, {}) is None
    # A case CodSpeed never runs, here one that needs a solver its job does not install.
    assert export_ui.codspeed_url(bench, "bw2calc", tests, {"skip": [bench["name"]]}) is None


def test_a_finding_opens_its_history_or_stops_the_export(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {"m/11111111-a": result("11" * 20, "a" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    results = layout(tmp_path, files)
    found = tmp_path / "findings.toml"
    monkeypatch.setattr(export_ui, "FINDINGS", found)
    entry = 'title = "T"\ntext = "X."\ngroup = "s"\nbenchmark = "%s"\nparams = %s\ndoc = "d"\n'
    other = 'title = "O"\ntext = "Y."\ngroup = "elsewhere"\nbenchmark = "b"\nparams = {}\ndoc = "e"\n'
    found.write_text(
        "[[findings]]\n" + entry % (TIME, '{ size = "ecoinvent", cls = "IterativeLCA" }') + "[[findings]]\n" + other
    )
    index, _ = run(export_ui, results, monkeypatch)
    schema("index").validate(index)
    bench = next(b for b in index["benchmarks"] if b["name"] == TIME)
    assert index["findings"] == [
        {
            "title": "T",
            "text": "X.",
            "benchmark": bench["id"],
            "params": ["ecoinvent", "IterativeLCA"],
            "url": "https://simonvanlierde.com/brightway-benchmarks/findings/#d",
        }
    ]  # the finding about a group this export lacks is left out
    for params, error in [
        ('{ cls = "Fast" }', "no value Fast"),
        ('{ solver = "x" }', "no parameter solver"),
        # /findings/ links by position, so a skipped or reordered axis would open the wrong view.
        ('{ cls = "IterativeLCA", size = "ecoinvent" }', "in axis order"),
    ]:
        found.write_text("[[findings]]\n" + entry % (TIME, params))
        shutil.rmtree(tmp_path / "out")
        with pytest.raises(SystemExit, match=error):
            run(export_ui, results, monkeypatch)


def test_a_finding_links_its_profile_or_stops_the_export(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {"m/11111111-a": result("11" * 20, "a" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    results = layout(tmp_path, files)
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "p.html").write_text("<html>")
    found = tmp_path / "findings.toml"
    monkeypatch.setattr(export_ui, "FINDINGS", found)
    monkeypatch.setattr(export_ui, "PROFILES", profiles)
    entry = 'title = "T"\ntext = "X."\ngroup = "s"\nbenchmark = "%s"\nparams = {}\ndoc = "d"\nprofile = "%s"\n'
    for value, url in [
        ("profiles/p.html", "https://simonvanlierde.com/brightway-benchmarks/profiles/p.html"),
        ("p.html", "https://simonvanlierde.com/brightway-benchmarks/profiles/p.html"),
        ("https://example.org/q.html", "https://example.org/q.html"),
    ]:
        found.write_text("[[findings]]\n" + entry % (TIME, value))
        shutil.rmtree(tmp_path / "out", ignore_errors=True)
        index, _ = run(export_ui, results, monkeypatch)
        schema("index").validate(index)
        assert index["findings"][0]["profile"] == url
    for value in ["profiles/missing.html", "profiles/p.json", "../p.html", "http://example.org/p.html"]:
        found.write_text("[[findings]]\n" + entry % (TIME, value))
        shutil.rmtree(tmp_path / "out", ignore_errors=True)
        with pytest.raises(SystemExit, match=r"nor an \.html file"):
            run(export_ui, results, monkeypatch)


def test_a_finding_names_its_story_or_stops_the_export(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {"m/11111111-a": result("11" * 20, "a" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    results = layout(tmp_path, files)
    found = tmp_path / "findings.toml"
    stories = tmp_path / "stories"
    stories.mkdir()
    (stories / "solver-choice.astro").write_text("---\n---\n")
    monkeypatch.setattr(export_ui, "FINDINGS", found)
    monkeypatch.setattr(export_ui, "STORIES", stories)
    entry = 'title = "T"\ntext = "X."\ngroup = "s"\nbenchmark = "%s"\nparams = {}\ndoc = "d"\nstory = "%s"\n'
    # A finding a story tells without a benchmark of its own yet: on the findings page, not in the viewer.
    told = 'title = "H"\ntext = "Y."\ndoc = "h"\nstory = "solver-choice"\n'
    found.write_text("[[findings]]\n" + entry % (TIME, "solver-choice") + "[[findings]]\n" + told)
    index, _ = run(export_ui, results, monkeypatch)
    schema("index").validate(index)
    assert [(f["title"], f["story"]) for f in index["findings"]] == [("T", "solver-choice")]
    for text, error in [
        ("[[findings]]\n" + entry % (TIME, "missing"), "no story missing"),
        ('[[findings]]\ntitle = "H"\ntext = "Y."\ndoc = "h"\n', "names neither a benchmark nor a story"),
    ]:
        found.write_text(text)
        shutil.rmtree(tmp_path / "out", ignore_errors=True)
        with pytest.raises(SystemExit, match=error):
            run(export_ui, results, monkeypatch)


def test_every_finding_opens_a_history_in_the_published_data(export_ui: ModuleType):
    index = json.loads((ROOT / "ui" / "test" / "fixtures" / "real" / "index.json").read_text())
    listed = export_ui.tomllib.loads(export_ui.FINDINGS.read_text())["findings"]
    assert len(export_ui.findings(index)) == len([f for f in listed if "benchmark" in f])


def test_every_benchmark_and_parameter_the_ui_shows_is_described():
    index = json.loads((ROOT / "ui" / "test" / "fixtures" / "real" / "index.json").read_text())
    assert [b["name"] for b in index["benchmarks"] if not b.get("description")] == []
    assert {a["name"] for b in index["benchmarks"] for a in b["params"] if not a.get("description")} == set()
    assert [b["name"] for b in index["benchmarks"] if not b.get("label")] == []
    assert {a["name"] for b in index["benchmarks"] for a in b["params"] if not a.get("label")} == set()
    assert [g["name"] for g in index["groups"] if not g.get("description")] == []


def test_groups_take_their_label_and_line_from_the_descriptions(export_ui: ModuleType):
    groups = [{"id": "a", "name": "a"}, {"id": "b", "name": "b"}]
    export_ui.describe_groups(groups, {"groups": {"a": "Pip wheels."}, "labels": {"groups": {"a": "A (pip)"}}})
    assert groups == [
        {"id": "a", "name": "a", "label": "A (pip)", "description": "Pip wheels."},
        {"id": "b", "name": "b"},
    ]


def test_environments_take_the_note_of_their_label(export_ui: ModuleType):
    envs = [{"id": "a", "label": "KLU"}, {"id": "b", "label": "UMFPACK"}, {"id": "c"}]
    export_ui.describe_environments(envs, {"notes": {"environments": {"KLU": "Patched in."}}})
    assert [e.get("description") for e in envs] == ["Patched in.", None, None]


def test_a_name_without_letters_still_makes_an_id(export_ui: ModuleType):
    assert re.fullmatch(r"x-[0-9a-f]{12}", export_ui.slug("!!!"))


def test_parameter_values_with_commas_make_distinct_cases(export_ui: ModuleType):
    data = result("ab" * 20, "e", 0, [1.0, 2.0, 3.0, 4.0], ([1.0] * 4, [4.0] * 4))
    data["results"] = {TIME: [[1.0, 2.0, 3.0, 4.0], [["x, y", "x"], ["z", "y, z"]]]}
    # Joined with ", ", (x, y; z) and (x; y, z) would read the same.
    report = export_ui.Catalog().report("s", [data], INFO)
    assert len(report) == 4


def test_the_schema_checks_formats():
    index = json.loads((ROOT / "ui" / "test" / "fixtures" / "data" / "index.json").read_text())
    with pytest.raises(ValidationError, match="is not a 'date-time'"):
        schema("index").validate(index | {"generated_at": "yesterday"})


def test_a_release_change_counts_only_beyond_the_case_noise(export_ui: ModuleType):
    released = {"a", "b", "c", "d", "e"}
    series = {
        ("quiet", "m", "latency"): [("a", 1.0, 0.001), ("b", 1.03, 0.001), ("x", 2.0, None), ("c", 1.031, 0.001)],
        ("noisy", "m", "latency"): [("a", 1.0, 0.03), ("b", 1.05, 0.03), ("c", 1.2, 0.01)],
        ("memory", "m", "peak-memory"): [("d", 100.0, None), ("e", 101.0, None)],
    }
    found = {(c["case"], c["baseline"], c["commit"]): c for c in export_ui.release_changes(series, released)}
    # 3% is above the 2% floor; b to c skips x, which is no release, and moved 0.1%.
    assert found["quiet", "a", "b"] | {"ratio": 1.03} == {
        "case": "quiet",
        "machine": "m",
        "measure": "latency",
        "commit": "b",
        "baseline": "a",
        "ratio": 1.03,
        "method": "release",
        "threshold": 0.02,
    }
    # A 5% move is within three spreads of 3%; 1.05 to 1.2 is beyond them.
    assert found["noisy", "b", "c"]["threshold"] == pytest.approx(0.09)
    assert set(found) == {("quiet", "a", "b"), ("noisy", "b", "c")}  # memory moved 1%, under the floor


def test_each_measure_carries_the_noise_rule_the_viewer_draws(export_ui: ModuleType):
    # The viewer draws value * (1 ± max(floor, spreads * spread)) as the noise band.
    for m in export_ui.MEASURE_INFO:
        rule = m["noise"]
        for s in (None, 0.001, 0.05):
            assert max(rule["floor"], rule["spreads"] * (s or 0)) == export_ui.noise_threshold(s)


def test_the_real_fixture_carries_the_exporters_noise_rule(export_ui: ModuleType):
    index = json.loads((ROOT / "ui" / "test" / "fixtures" / "real" / "index.json").read_text())
    assert [m.get("noise") for m in index["measures"]] == [export_ui.NOISE] * len(index["measures"])


def test_the_noise_band_holds_most_release_steps_on_the_real_data(export_ui: ModuleType):
    data = ROOT / "ui" / "test" / "fixtures" / "real"
    index = json.loads((data / "index.json").read_text())
    order = {c["id"]: i for i, c in enumerate(index["commits"]) if "release" in c}
    series: dict[tuple[str, str], list[tuple[int, dict]]] = {}
    for r in index["reports"]:
        if r["commit"] in order:
            for case, metrics in json.loads((data / r["path"]).read_text()).items():
                if "latency" in metrics:
                    series.setdefault((r["group"], case), []).append((order[r["commit"]], metrics["latency"]))
    spreads: dict[str, list[float]] = {}
    inside: dict[str, list[bool]] = {}
    for (group, _), points in series.items():
        points.sort(key=lambda p: p[0])
        spreads.setdefault(group, []).extend(s for _, m in points if (s := export_ui.spread(m)) is not None)
        for (_, a), (_, b) in itertools.pairwise(points):
            allowed = export_ui.noise_threshold(export_ui.spread(a), export_ui.spread(b))
            inside.setdefault(group, []).append(abs(b["value"] / a["value"] - 1) <= allowed)
    assert len(inside) == len(index["groups"])
    for group, steps in inside.items():
        # Within one run, the middle half of the samples spans 0.2 to 1.1% in each suite's median
        # case, so the 2% floor sets most of the band. bw_timex holds 5 of its 10 steps: it changed.
        assert statistics.median(spreads[group]) < 0.02, group
        assert sum(steps) / len(steps) >= 0.5, group
    every = [s for steps in inside.values() for s in steps]
    assert sum(every) / len(every) > 0.85


def test_changes_land_in_the_index_with_their_commits(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    commits = [("11" * 20, 1.0), ("22" * 20, 1.0), ("33" * 20, 1.5)]
    files = {
        f"m/{c[:8]}-a": result(c, "a" + STACK, (i + 1) * 1_000_000, [v, None], ([v * 0.99, None], [v * 1.01, None]))
        for i, (c, v) in enumerate(commits)  # a 2% spread
    }
    results = layout(tmp_path, files)
    (results.parent / "asv" / "s.hashes").write_text("1.0\n2.0\n3.0\n")
    release_changes = importlib.import_module("release_changes")
    monkeypatch.setattr(
        release_changes, "sha", lambda _, tag: {"1.0": "11111111", "2.0": "22222222", "3.0": "33333333"}[tag]
    )
    seen = []

    def otava(values: list[list[float]]) -> list[list[dict]]:
        seen.extend(values)
        return [[{"index": 2, "ratio": 1.5, "pvalue": 1.234e-5}] if v[-1] == 1.5e9 else [] for v in values]

    monkeypatch.setattr(export_ui, "otava", otava)
    index, _ = run(export_ui, results, monkeypatch)
    schema("index").validate(index)
    assert [1e9, 1e9, 1.5e9] in seen  # each series oldest first
    (case,) = [c["id"] for c in index["cases"] if c["params"] == ["'ecoinvent'", "'LCA'"] and "time" in c["id"]]
    mine = sorted((c["method"], c["baseline"][:2], c["commit"][:2]) for c in index["changes"] if c["case"] == case)
    assert mine == [("change-point", "22", "33"), ("release", "22", "33")]
    (release,) = [c for c in index["changes"] if c["case"] == case and c["method"] == "release"]
    assert release["threshold"] == pytest.approx(0.06)  # three times the 2% spread
    (point,) = [c for c in index["changes"] if c["method"] == "change-point"]
    assert point["pvalue"] == 1.23e-5
    # One series, oldest change first, the release change before the change point at a commit.
    assert [c["method"] for c in index["changes"] if c["case"] == case] == ["change-point", "release"]


def test_changes_are_oldest_first_within_each_series(export_ui: ModuleType):
    series = {("c", "m", "latency"): [("a", 1.0, None), ("b", 2.0, None), ("c", 4.0, None)]}
    late = export_ui.change("c", "m", "latency", "b", "c", 2.0, "release")
    early = export_ui.change("c", "m", "latency", "a", "b", 2.0, "change-point")
    assert export_ui.ordered([late, early], series) == [early, late]


def test_an_earlier_export_leaves_no_report_behind(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {"m/11111111-a": result("11" * 20, "a" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    results = layout(tmp_path, files)
    stale = results.parent / "out" / "reports" / "old" / "gone.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    run(export_ui, results, monkeypatch)
    assert not stale.exists()


@pytest.mark.skipif(shutil.which("uv") is None, reason="Otava runs through uv")
def test_change_points_through_uv(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.import_module("export_ui")
    step = [1.0, 1.01, 0.99, 1.0, 1.3, 1.29, 1.31, 1.3]
    flat = [1.0, 1.0, 1.0, 1.01, 1.01, 1.01]  # Otava finds this 1% step; under 2%, it does not count
    found = module.otava([step, flat, []])
    assert [[p["index"] for p in s] for s in found] == [[4], [], []]
    assert found[0][0]["ratio"] == pytest.approx(1.3, abs=0.01)
    assert found[0][0]["pvalue"] < 0.001


def test_a_quartile_below_zero_is_no_bound(export_ui: ModuleType):
    data = result("ab" * 20, "e", 0, [1.0, 2.0], ([-0.5, 1.9], [1.5, 2.1]))
    out = {p: m for n, p, _, m in export_ui.metrics(data, KINDS) if n == TIME}
    assert out[("'ecoinvent'", "'LCA'")] == {"value": 1e9}  # a time is never negative
    assert out[("'ecoinvent'", "'IterativeLCA'")]["lower_value"] == pytest.approx(1.9e9)


def test_environments_are_labelled_by_their_solver_and_blas(export_ui: ModuleType):
    names = [
        "uv-py3.12-numpy2.5.3-pyklu0.2.0-scipy1.18.1-BWBENCH_SOLVERklu",
        "uv-py3.12-numpy2.5.3-pypardiso-scipy1.18.1",
        "uv-py3.12-numpy2.5.3-scikit-umfpack-scipy1.18.1",
        "uv-py3.12-numpy2.5.3-scikit-umfpack-scipy1.18.1-BWBENCH_SOLVERumfpack-T",
        "uv-py3.12-numpy2.5.3-scipy1.18.1",
    ]
    assert export_ui.solver_labels(names) == ["KLU", "PyPardiso", "UMFPACK", "UMFPACK on Aᵀ", "SuperLU"]
    conda = [
        "rattler-py3.12-libblas_=__mkl-mkl2026.1.0-numpy2.5.3-scikit-umfpack0.4.2-scipy1.18.1",
        "rattler-py3.12-mkl2026.1.0-numpy2.5.3-pypardiso0.4.7-scipy1.18.1",
        "rattler-py3.12-libblas_=__openblas-numpy2.5.3-scikit-umfpack0.4.2-scipy1.18.1",
        "rattler-py3.12-numpy2.5.3-scipy1.18.1",
    ]
    assert export_ui.solver_labels(conda) == ["UMFPACK, MKL", "PyPardiso", "UMFPACK, OpenBLAS", "SuperLU"]
    # No solver pinned anywhere: the names differ in something else, so no labels.
    assert export_ui.solver_labels(["uv-py3.12-bw_processing1.6", "uv-py3.12-bw_processinggit"]) is None
    # Two that read the same: the UI sees the clash and shows their full names.
    assert export_ui.solver_labels(["a-pypardiso", "b-pypardiso"]) == ["PyPardiso", "PyPardiso"]


def test_the_label_lands_in_the_index(export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    files = {
        f"m/11111111-{i}": result("11" * 20, env + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))
        for i, env in enumerate(["uv-py3.12-pypardiso", "uv-py3.12"])
    }
    index, _ = run(export_ui, layout(tmp_path, files), monkeypatch)
    schema("index").validate(index)
    assert {e["name"]: e.get("label") for e in index["environments"]} == {
        "uv-py3.12-pypardiso": "PyPardiso",
        "uv-py3.12": "SuperLU",
    }


def test_a_commit_hash_that_is_not_a_hash_stops_the_export(
    export_ui: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    files = {"m/11111111-a": result("../../escape", "a" + STACK, 0, [1.0, 2.0], ([1.0, 2.0], [1.0, 2.0]))}
    with pytest.raises(SystemExit, match="not a full hash"):
        run(export_ui, layout(tmp_path, files), monkeypatch)


@pytest.mark.parametrize("link", ["index", "reports", "root", "ancestor"])
def test_output_symlinks_are_rejected_before_reports_are_removed(export_ui: ModuleType, tmp_path: Path, link: str):
    results = tmp_path / "results"
    results.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "sentinel"
    victim.write_text("keep")
    out = tmp_path / "out"
    if link == "root":
        out.symlink_to(outside, target_is_directory=True)
    elif link == "ancestor":
        out.symlink_to(outside, target_is_directory=True)
        out = out / "nested"
        out.mkdir()
    else:
        out.mkdir()
    if link == "index":
        (out / "index.json").symlink_to(victim)
    if link == "reports":
        (out / "reports").symlink_to(outside, target_is_directory=True)
    else:
        (out / "reports").mkdir()
        (out / "reports" / "old.json").write_text("old report")
    with pytest.raises(ValueError, match="symlink"):
        export_ui.export(results, out)
    assert victim.read_text() == "keep"
    if link != "reports":
        assert (out / "reports" / "old.json").read_text() == "old report"


def test_json_write_rejects_a_symlink_in_a_report_path(export_ui: ModuleType, tmp_path: Path):
    victim = tmp_path / "victim.json"
    victim.write_text("keep")
    target = tmp_path / "report.json"
    target.symlink_to(victim)
    with pytest.raises(ValueError, match="symlink"):
        export_ui.write(target, {"latency": {"value": 1}})
    assert victim.read_text() == "keep"


def test_the_command_refuses_a_folder_without_results(tmp_path: Path):
    """An empty export would wipe the UI's fixture data or publish an empty site."""
    out = tmp_path / "out"
    script = ROOT / "scripts" / "export_ui.py"
    run = subprocess.run([sys.executable, script, tmp_path, out], capture_output=True, text=True, check=False)
    assert run.returncode == 1
    assert "results branch" in run.stderr
    assert not out.exists()
