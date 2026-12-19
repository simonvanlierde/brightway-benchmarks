"""scripts/merge_results.py's merge of two asv result files."""

import importlib
import json
import math
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "merge_results.py"
with pytest.MonkeyPatch.context() as monkeypatch:
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    module = importlib.import_module("merge_results")
    kept_fingerprints = importlib.import_module("fingerprints").kept_fingerprints
merge = module.merge

COLUMNS = ["result", "params", "version", "started_at", "duration", "stats_q_25"]


def result(row: list) -> str:
    return json.dumps({"result_columns": COLUMNS, "results": {"b": row}, "durations": {}})


def merged_row(old: list, new: list) -> list:
    return json.loads(merge(result(old), result(new)))["results"]["b"]


def test_cells_merge_across_two_axes_in_asvs_order():
    old = [[1, 2, 3, 4], [["'s'", "'e'"], ["'A'", "'B'"]], "v", 10, 5, [0.1, 0.2, 0.3, 0.4]]
    new = [[7, 8], [["'u'"], ["'A'", "'B'"]], "v", 20, 1, [0.7, 0.8]]
    assert merged_row(old, new) == [
        [7, 8, 1, 2, 3, 4],
        [["'u'", "'s'", "'e'"], ["'A'", "'B'"]],
        "v",
        20,
        1,
        [0.7, 0.8, 0.1, 0.2, 0.3, 0.4],
    ]


def test_a_new_failure_replaces_the_old_time():
    old = [[1, 2], [["'s'", "'e'"]], "v"]
    new = [[None], [["'s'"]], "v"]
    assert merged_row(old, new)[0] == [None, 2]


def test_the_later_run_wins_when_the_staged_copy_is_older():
    old = [[1], [["'s'"]], "v", 20, 5, [0.1]]
    new = [[2], [["'s'"]], "v", 10, 1, [0.2]]
    assert merged_row(old, new) == old


def test_a_changed_benchmark_keeps_only_the_new_cells():
    new = [[7], [["'u'"]], "v2"]
    assert merged_row([[1], [["'s'"]], "v1"], new) == new


def test_files_that_are_not_results_pass_through():
    assert merge('{"machine": "m"}', '{"machine": "n"}') == '{"machine": "n"}'


def test_a_benchmark_only_in_the_old_file_stays():
    old = {"result_columns": COLUMNS, "results": {"a": [[1], [["'s'"]], "v"], "b": [[2], [["'s'"]], "v"]}}
    new = {"result_columns": COLUMNS, "results": {"a": [[3], [["'u'"]], "v"]}}
    assert json.loads(merge(json.dumps(old), json.dumps(new)))["results"] == {
        "a": [[3, 1], [["'u'", "'s'"]], "v"],
        "b": [[2], [["'s'"]], "v"],
    }


def test_durations_keep_old_keys_and_take_new_values():
    old = {"result_columns": COLUMNS, "results": {"b": [[1], [["'s'"]], "v"]}, "durations": {"b": 1, "c": 2}}
    new = {"result_columns": COLUMNS, "results": {"b": [[3], [["'u'"]], "v"]}, "durations": {"b": 3}}
    assert json.loads(merge(json.dumps(old), json.dumps(new)))["durations"] == {"b": 3, "c": 2}


def test_a_different_number_of_axes_keeps_the_new_row():
    new = [[7], [["'u'"]], "v"]
    assert merged_row([[1, 2], [["'s'"], ["'A'", "'B'"]], "v"], new) == new


def test_an_old_row_without_params_keeps_the_new_row():
    new = [[7], [["'u'"]], "v"]
    assert merged_row([], new) == new


def test_other_result_columns_keep_the_new_text():
    old = json.dumps({"result_columns": [*COLUMNS, "samples"], "results": {"b": [[1], [["'s'"]], "v"]}})
    new = result([[7], [["'u'"]], "v"])
    assert merge(old, new) == new


def test_trailing_empty_columns_are_left_out():
    assert merged_row([[1], [["'s'"]], "v"], [[2], [["'u'"]], "v"]) == [[2, 1], [["'u'", "'s'"]], "v"]


def custom_row(columns: list[str], old: list, new: list) -> list:
    def text(row: list) -> str:
        return json.dumps({"result_columns": columns, "results": {"b": row}})

    return json.loads(merge(text(old), text(new)))["results"]["b"]


def test_a_cell_column_empty_in_both_stays_empty():
    columns = ["result", "params", "version", "stats_q_25", "started_at"]
    old, new = [[1], [["'s'"]], "v", None, 10], [[2], [["'u'"]], "v", None, 20]
    assert custom_row(columns, old, new) == [[2, 1], [["'u'", "'s'"]], "v", None, 20]


def test_samples_merge_per_cell():
    columns = ["result", "params", "version", "samples"]
    old, new = [[1], [["'s'"]], "v", [[1.0, 1.1]]], [[2], [["'u'"]], "v", [[2.0]]]
    assert custom_row(columns, old, new) == [[2, 1], [["'u'", "'s'"]], "v", [[2.0], [1.0, 1.1]]]


@pytest.mark.parametrize("new_labels", [["a", "b"], ["a", "c"]])
def test_a_skipped_cell_keeps_the_old_measurement(new_labels: list[str]):
    columns = ["result", "params", "version", "samples", "stats_q_25"]
    old = [[1, 2], [["a", "b"]], "v", [[1.0, 1.1], [2.0]], [0.1, 0.2]]
    new = [[math.nan, 3], [new_labels], "v", [None, [3.0]], [None, 0.3]]
    row = custom_row(columns, old, new)
    assert [row[i][0] for i in (0, 3, 4)] == [1, [1.0, 1.1], 0.1]
    assert [row[i][1] for i in (0, 3, 4)] == [3, [3.0], 0.3]


def test_cells_neither_run_timed_are_skipped_not_failed():
    old = [[1], [["'s'"], ["'A'"]], "v", 10, 5, [0.1]]
    new = [[2], [["'u'"], ["'B'"]], "v", 20, 1, [0.2]]
    row = merged_row(old, new)
    times = row.pop(0)
    assert times[0] == 2
    assert math.isnan(times[1])  # asv writes NaN for a skipped cell, None for a failed one
    assert math.isnan(times[2])
    assert times[3] == 1
    assert row == [[["'u'", "'s'"], ["'B'", "'A'"]], "v", 20, 1, [0.2, None, None, 0.1]]


def stamped(row: list, fingerprint: object, **extra: object) -> str:
    return json.dumps(json.loads(result(row)) | {"fingerprint": fingerprint, **extra})


def test_a_rerun_that_kept_the_cells_keeps_the_earlier_fingerprints():
    """With --skip-existing-successful the new file holds the old cells itself; their fingerprints stay."""
    old = stamped([[1, 9], [["'s'", "'e'"]], "v"], {"kernel": "6.1"}, kept_fingerprints=[None])
    new = stamped([[2, 9], [["'s'", "'e'"]], "v"], {"kernel": "6.8"})
    merged = json.loads(merge(old, new))
    assert merged["fingerprint"] == {"kernel": "6.8"}
    assert merged["kept_fingerprints"] == [None, {"kernel": "6.1"}]


A, B, C = {"kernel": "6.1"}, {"kernel": "6.8"}, {"kernel": "7.0"}


@pytest.mark.parametrize(
    ("earlier", "new", "kept"),
    [
        ([], C, []),
        ([None, A], C, [None, A]),
        ([A, B, A, None, None], C, [A, B, None]),  # in order, each once
        ([A, C, B], C, [A, B]),  # an earlier list that already holds the new one leaves it out
        ([C, C], C, []),
        ([None, A], None, [A]),
    ],
)
def test_kept_fingerprints_rule(earlier: list, new: object, kept: list):
    assert kept_fingerprints(earlier, new) == kept


def test_a_merge_leaves_the_new_fingerprint_out_of_the_kept_ones():
    old = stamped([[1, 9], [["'s'", "'e'"]], "v"], A, kept_fingerprints=[B, None])
    new = stamped([[2, 9], [["'s'", "'e'"]], "v"], B)
    assert json.loads(merge(old, new))["kept_fingerprints"] == [None, A]


def test_a_rerun_that_timed_nothing_new_keeps_the_committed_file():
    old = stamped([[1, 9], [["'s'", "'e'"]], "v"], {"kernel": "6.1"}, kept_fingerprints=[None])
    new = stamped([[1, 9], [["'s'", "'e'"]], "v"], None)
    assert merge(old, new) == old


def test_cells_read_short_columns_and_a_case_without_parameters():
    columns = ["result", "params", "stats_q_25"]
    # One quartile for two combinations: the second has none.
    assert module.cells([[1.0, 2.0], [["a", "b"]], [0.9]], columns) == {
        ("a",): {"result": 1.0, "stats_q_25": 0.9},
        ("b",): {"result": 2.0, "stats_q_25": None},
    }
    # A case without parameters, its value written as a single number.
    assert module.cells([3.0, []], ["result", "params"]) == {(): {"result": 3.0}}


def staged_tree(tmp_path: Path, old: list, new: list) -> Path:
    """A git worktree with a result file committed as OLD and staged as NEW."""
    import subprocess  # noqa: PLC0415 - only these tests need git

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)  # noqa: S607

    git("init", "-q")
    git("-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "--allow-empty", "-m", "base")
    path = tmp_path / "m" / "r.json"
    path.parent.mkdir()
    path.write_text(result(old))
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "old")
    path.write_text(result(new))
    git("add", ".")
    return tmp_path


def test_a_run_that_timed_nothing_is_refused(tmp_path: Path):
    tree = staged_tree(tmp_path, [[1.0], [["'s'"]], "v"], [[math.nan], [["'e'"]], "v"])
    with pytest.raises(SystemExit, match=r"(?s)timed nothing.*m/r\.json"):
        module.main(str(tree))


def test_a_run_with_one_new_time_is_committed(tmp_path: Path):
    tree = staged_tree(tmp_path, [[1.0], [["'s'"]], "v"], [[math.nan, 2.0], [["'e'", "'u'"]], "v"])
    module.main(str(tree))
    assert module.finite_cells((tree / "m" / "r.json").read_text()) == {("b", ("'s'",), 1.0), ("b", ("'u'",), 2.0)}
