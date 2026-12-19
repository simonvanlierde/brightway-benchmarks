"""scripts/results-commit.sh in throwaway git repos, with a fixed host name."""

import getpass
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from bwbench.fingerprint import FIELDS, VERSION

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "results-commit.sh"
GIT = shutil.which("git") or "git"
HOST = "benchhost7"  # what the hostname shim reports; long enough to count as a name
# A valid fingerprint of a made-up machine, which every result the tests commit carries.
FP = dict.fromkeys(FIELDS) | {
    "version": VERSION,
    "os": "Linux",
    "cpu_model": "Example CPU",
    "lock": {"name": "pylock.abc.toml", "sha256": "0" * 64},
}
STAMPED = json.dumps({"fingerprint": FP})


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    if not shutil.which("rsync"):
        pytest.skip("needs rsync")
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "hostname").write_text(f'#!/bin/sh\n[ "$1" = -f ] && echo {HOST}.example.org || echo {HOST}\n')
    (shim / "hostname").chmod(0o755)
    return os.environ | {
        "PATH": f"{shim}:{os.environ['PATH']}",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.org",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.org",
    }


def git(repo: Path, env: dict[str, str], *args: str) -> str:
    return subprocess.run([GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env).stdout


def commit_results(repo: Path, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run([str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=False, env=env)


def write(repo: Path, name: str, text: str = STAMPED) -> None:
    path = repo / "results" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def files_on_branch(repo: Path, env: dict[str, str]) -> list[str]:
    """The result files on the branch, without the RO-Crate written over them."""
    files = git(repo, env, "ls-tree", "-r", "--name-only", "refs/heads/results").split()
    return [f for f in files if f != "ro-crate-metadata.json"]


@pytest.fixture
def repo(tmp_path: Path, env: dict[str, str]) -> Path:
    repo = tmp_path / "a"
    repo.mkdir()
    git(repo, env, "init", "-q", "-b", "main")
    (repo / "README").write_text("x")
    git(repo, env, "add", "README")
    git(repo, env, "commit", "-q", "-m", "init")
    return repo


def test_first_run_starts_an_empty_branch_with_result_files_only(repo: Path, env: dict[str, str]):
    write(repo, "bw2calc/pinned-e0/abc-env.json")
    write(repo, "bw2calc/pinned-e0/evil.sh", "echo hi")
    (repo / "results" / "bw2calc" / "pinned-e0" / "link.json").symlink_to("/etc/hostname")
    assert commit_results(repo, env).returncode == 0
    assert files_on_branch(repo, env) == ["bw2calc/pinned-e0/abc-env.json"]
    assert git(repo, env, "log", "--format=%P", "-1", "refs/heads/results").strip() == ""  # its own history
    assert "nothing new" in commit_results(repo, env).stdout
    assert "results-branch" not in git(repo, env, "worktree", "list")


def test_updates_files_and_never_deletes_them(repo: Path, env: dict[str, str]):
    write(repo, "bw2calc/pinned-e0/a.json", json.dumps({"v": 1, "fingerprint": FP}))
    write(repo, "bw2calc/pinned-e0/b.json")
    assert commit_results(repo, env).returncode == 0
    write(repo, "bw2calc/pinned-e0/a.json", json.dumps({"v": 2, "fingerprint": FP}))
    (repo / "results" / "bw2calc" / "pinned-e0" / "b.json").unlink()
    assert commit_results(repo, env).returncode == 0
    assert files_on_branch(repo, env) == ["bw2calc/pinned-e0/a.json", "bw2calc/pinned-e0/b.json"]
    assert json.loads(git(repo, env, "show", "refs/heads/results:bw2calc/pinned-e0/a.json"))["v"] == 2
    assert git(repo, env, "rev-list", "--count", "refs/heads/results").strip() == "2"


def test_a_commit_hook_does_not_stop_it(repo: Path, env: dict[str, str]):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    write(repo, "bw2calc/pinned-e0/a.json")
    assert commit_results(repo, env).returncode == 0


def test_clones_share_one_history(repo: Path, env: dict[str, str], tmp_path: Path):
    write(repo, "bw2calc/pinned-e0/a.json")
    assert commit_results(repo, env).returncode == 0
    clone = tmp_path / "b"
    git(tmp_path, env, "clone", "-q", str(repo), str(clone))
    write(clone, "bw2calc/pinned-p0/b.json")
    assert commit_results(clone, env).returncode == 0  # builds on origin/results
    git(clone, env, "merge-base", "refs/heads/results", "refs/remotes/origin/results")
    git(clone, env, "push", "-q", "origin", "results")

    # The first clone's local branch is now behind origin: it moves forward first.
    git(repo, env, "fetch", "-q", str(clone), "results:refs/remotes/origin/results")
    write(repo, "bw2calc/pinned-e0/c.json")
    # asv.sh's crate of this clone, which knows nothing of the other clone's b.json.
    graph = [{"@id": "./", "hasPart": [{"@id": "bw2calc/pinned-e0/a.json"}, {"@id": "bw2calc/pinned-e0/c.json"}]}]
    write(repo, "ro-crate-metadata.json", json.dumps({"@graph": graph}))
    assert commit_results(repo, env).returncode == 0
    assert files_on_branch(repo, env) == [
        "bw2calc/pinned-e0/a.json",
        "bw2calc/pinned-e0/c.json",
        "bw2calc/pinned-p0/b.json",
    ]
    # The crate on the branch covers both clones' results, not only the last one's.
    crate = json.loads(git(repo, env, "show", "refs/heads/results:ro-crate-metadata.json"))
    (dataset,) = [e for e in crate["@graph"] if e["@id"] == "./"]
    assert [p["@id"] for p in dataset["hasPart"]] == files_on_branch(repo, env)


def test_refuses_a_branch_that_diverged_from_origin(repo: Path, env: dict[str, str], tmp_path: Path):
    write(repo, "bw2calc/pinned-e0/a.json")
    assert commit_results(repo, env).returncode == 0
    clone = tmp_path / "b"
    git(tmp_path, env, "clone", "-q", str(repo), str(clone))
    write(clone, "bw2calc/pinned-p0/b.json")
    assert commit_results(clone, env).returncode == 0
    write(repo, "bw2calc/pinned-e0/d.json")
    assert commit_results(repo, env).returncode == 0  # origin moves on without the clone's commit
    git(clone, env, "fetch", "-q", "origin")
    run = commit_results(clone, env)
    assert run.returncode == 1
    assert "rerun with --replay" in run.stderr


def test_names_the_worktree_a_killed_run_left(repo: Path, env: dict[str, str], tmp_path: Path):
    write(repo, "bw2calc/m/abc-env.json")
    assert commit_results(repo, env).returncode == 0
    # A SIGKILL skips the EXIT trap, so the run's worktree stays registered and holds the branch.
    stale = tmp_path / "killed" / "results-branch"
    git(repo, env, "worktree", "add", "-q", str(stale), "results")
    write(repo, "bw2calc/m/def-env.json")
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert f"git worktree remove --force {stale}" in run.stderr
    assert stale.is_dir(), "another run may still own it"


def test_replay_puts_the_local_branch_on_origin(repo: Path, env: dict[str, str], tmp_path: Path):
    write(repo, "bw2calc/pinned-e0/a.json")
    assert commit_results(repo, env).returncode == 0
    clone = tmp_path / "b"
    git(tmp_path, env, "clone", "-q", str(repo), str(clone))
    write(clone, "bw2calc/pinned-p0/b.json")
    assert commit_results(clone, env).returncode == 0
    write(repo, "bw2calc/pinned-e0/d.json")
    assert commit_results(repo, env).returncode == 0
    git(clone, env, "fetch", "-q", "origin")
    (clone / "results" / "bw2calc" / "pinned-p0" / "b.json").unlink()  # a later night's results/ may lack it
    write(clone, "bw2calc/pinned-p0/c.json")
    run = subprocess.run([str(SCRIPT), "--replay"], cwd=clone, capture_output=True, text=True, check=False, env=env)
    assert run.returncode == 0, run.stderr
    assert git(clone, env, "rev-list", "--left-right", "--count", "results...origin/results").split() == ["1", "0"]
    names = files_on_branch(clone, env)
    for name in ("a.json", "b.json", "c.json", "d.json"):
        assert any(n.endswith(name) for n in names), names


@pytest.mark.parametrize(
    ("name", "text", "extra"),
    [
        ("bw2calc/m/machine.json", f'{{"machine": "{HOST}-e0"}}', {}),  # in the contents
        (f"bw2calc/{HOST.upper()}-e0/x.json", "{}", {}),  # in a folder name, any case
        ("bw2calc/m/machine.json", '{"machine": "lab-alias-1"}', {"BWBENCH_PRIVATE_NAMES": "lab-alias-1"}),
    ],
)
def test_refuses_results_that_name_this_host(repo: Path, env: dict[str, str], name: str, text: str, extra: dict):
    write(repo, name, text)
    run = commit_results(repo, env | extra)
    assert run.returncode == 1
    assert "name this host" in run.stderr
    assert "results" not in git(repo, env, "branch")


@pytest.mark.parametrize("folder", ["/home/{u}/x", "/Users/{u}/x", "C:\\Users\\{u}\\x"])
def test_refuses_results_that_name_a_user_folder(repo: Path, env: dict[str, str], folder: str):
    write(repo, "bw2calc/m/note.txt", folder.format(u=getpass.getuser()))
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert "user folder" in run.stderr
    assert "results" not in git(repo, env, "branch")


def test_refuses_energy_results(repo: Path, env: dict[str, str]):
    write(
        repo,
        "bw2calc/m/abc-env.json",
        json.dumps({"fingerprint": FP, "results": {"bench_lca.track_energy_score": [1.5]}}),
    )
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert "track_energy_" in run.stderr
    assert "results" not in git(repo, env, "branch")


def test_files_it_does_not_publish_are_not_checked(repo: Path, env: dict[str, str]):
    write(repo, "bw2calc/m/a.json")
    write(repo, "bw2calc/m/run.log", f"ran on {HOST}")
    assert commit_results(repo, env).returncode == 0
    assert files_on_branch(repo, env) == ["bw2calc/m/a.json"]


def asv_result(times: dict[str, float], version: str = "1", fingerprint: dict | None = FP, **extra: object) -> str:
    """One benchmark over `size` and `cls`, with one class, as asv writes it."""
    row = [list(times.values()), [[f"'{s}'" for s in times], ["'LCA'"]], version]
    return json.dumps(
        {
            "result_columns": ["result", "params", "version"],
            "results": {"bench_lca.Score.time_score": row},
            "fingerprint": fingerprint,
            **extra,
        }
    )


def test_a_run_at_one_size_keeps_the_other_sizes(repo: Path, env: dict[str, str]):
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0, "ecoinvent": 9.0}))
    assert commit_results(repo, env).returncode == 0
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.5}))
    assert commit_results(repo, env).returncode == 0
    row = json.loads(git(repo, env, "show", "refs/heads/results:bw2calc/m/abc-env.json"))["results"][
        "bench_lca.Score.time_score"
    ]
    assert row == [[1.5, 9.0], [["'smoke'", "'ecoinvent'"], ["'LCA'"]], "1"]


def test_the_same_run_twice_is_nothing_new(repo: Path, env: dict[str, str]):
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0, "ecoinvent": 9.0}))
    assert commit_results(repo, env).returncode == 0
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.5}))
    assert commit_results(repo, env).returncode == 0
    run = commit_results(repo, env)
    assert run.returncode == 0, run.stderr
    assert "nothing new" in run.stdout
    assert git(repo, env, "rev-list", "--count", "refs/heads/results").strip() == "2"


def record(repo: Path, commit: str, text: str) -> None:
    """asv.sh's run record for one result file."""
    sha = hashlib.sha256(text.encode()).hexdigest()
    write(
        repo,
        f"bw2calc/m/bwbench-run-20260101T00000{commit[0]}Z-{commit}.txt",
        f"commit {commit}\ngenerator 3\n{sha}  .asv/results/bw2calc/m/abc-env.json\n",
    )


def test_a_merged_file_is_credited_to_the_run_that_wrote_it(repo: Path, env: dict[str, str]):
    full, partial = asv_result({"smoke": 1.0, "ecoinvent": 9.0}), asv_result({"smoke": 1.5})
    write(repo, "bw2calc/m/abc-env.json", full)
    record(repo, "1aaa", full)
    assert commit_results(repo, env).returncode == 0
    write(repo, "bw2calc/m/abc-env.json", partial)
    record(repo, "2bbb", partial)
    assert commit_results(repo, env).returncode == 0
    crate = json.loads(git(repo, env, "show", "refs/heads/results:ro-crate-metadata.json"))
    (run,) = [e for e in crate["@graph"] if {"@id": "bw2calc/m/abc-env.json"} in e.get("result", [])]
    assert run["@id"] == "#run-2bbb"


@pytest.mark.parametrize("fingerprint", [None, FP | {"smt": "yes"}, {k: v for k, v in FP.items() if k != "kernel"}])
def test_refuses_a_new_result_without_a_valid_fingerprint(repo: Path, env: dict[str, str], fingerprint: dict | None):
    write(repo, "bw2calc/m/old.json", json.dumps({"v": 1}))
    write(repo, "bw2calc/m/machine.json", '{"machine": "m"}')  # asv's, which carries none
    stamped = {"v": 1} if fingerprint is None else {"v": 1, "fingerprint": fingerprint}
    write(repo, "bw2calc/m/abc-env.json", json.dumps(stamped))
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert "bw2calc/m/abc-env.json" in run.stderr
    assert "results" not in git(repo, env, "branch")


def test_an_asv_result_must_name_its_lock(repo: Path, env: dict[str, str]):
    write(repo, "canary/m/20260101T000000Z.json", json.dumps({"fingerprint": FP | {"lock": None}}))
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0}, fingerprint=FP | {"lock": None}))
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert "bw2calc/m/abc-env.json: no lock" in run.stderr
    assert "canary" not in run.stderr


@pytest.mark.parametrize("kept", [FP, [FP | {"smt": "yes"}], [FP | {"lock": None}], ["x"]])
def test_refuses_kept_fingerprints_that_are_not_a_list_of_valid_ones(repo: Path, env: dict[str, str], kept: object):
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0}, kept_fingerprints=kept))
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert "kept_fingerprints" in run.stderr


def test_cells_kept_from_another_environment_keep_its_fingerprint(repo: Path, env: dict[str, str]):
    """A merged file names the fingerprints of every run whose cells it kept, null for pre-fingerprint ones."""
    other = FP | {"kernel": "6.1"}
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0, "ecoinvent": 9.0, "xl": 20.0}, fingerprint=None))
    git(repo, env, "switch", "-q", "--orphan", "results")
    git(repo, env, "--work-tree", str(repo / "results"), "add", "bw2calc/m/abc-env.json")
    git(repo, env, "commit", "-q", "-m", "an older result")
    git(repo, env, "switch", "-q", "main")
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.5, "ecoinvent": 8.0}, fingerprint=other))
    assert commit_results(repo, env).returncode == 0
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.4}))
    run = commit_results(repo, env)
    assert run.returncode == 0, run.stderr
    merged = json.loads(git(repo, env, "show", "refs/heads/results:bw2calc/m/abc-env.json"))
    assert merged["fingerprint"] == FP
    assert merged["kept_fingerprints"] == [None, other]
    # The same environment again adds nothing.
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.3}))
    assert commit_results(repo, env).returncode == 0
    again = json.loads(git(repo, env, "show", "refs/heads/results:bw2calc/m/abc-env.json"))
    assert again["kept_fingerprints"] == [None, other]


def test_results_committed_before_the_fingerprint_stay(repo: Path, env: dict[str, str]):
    write(repo, "bw2calc/m/old.json", json.dumps({"v": 1}))
    git(repo, env, "switch", "-q", "--orphan", "results")
    git(repo, env, "--work-tree", str(repo / "results"), "add", "bw2calc/m/old.json")
    git(repo, env, "commit", "-q", "-m", "an older result")
    git(repo, env, "switch", "-q", "main")
    write(repo, "bw2calc/m/new.json")
    run = commit_results(repo, env)
    assert run.returncode == 0, run.stderr
    assert files_on_branch(repo, env) == ["bw2calc/m/new.json", "bw2calc/m/old.json"]


def test_a_result_stamped_before_the_image_and_data_fields_still_commits(repo: Path, env: dict[str, str]):
    v1 = {k: v for k, v in FP.items() if k not in {"image", "data"}} | {"version": 1}
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0}, fingerprint=v1))
    run = commit_results(repo, env)
    assert run.returncode == 0, run.stderr


def test_an_old_local_file_the_branch_already_covers_does_not_block(repo: Path, env: dict[str, str]):
    """Another clone added cells to a file this clone holds unfingerprinted: the merge rebuilds the branch's."""
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0, "ecoinvent": 9.0}))
    git(repo, env, "switch", "-q", "--orphan", "results")
    git(repo, env, "--work-tree", str(repo / "results"), "add", "bw2calc/m/abc-env.json")
    git(repo, env, "commit", "-q", "-m", "another clone's result")
    git(repo, env, "switch", "-q", "main")
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 1.0}, fingerprint=None))
    write(repo, "bw2calc/m/new.json")
    run = commit_results(repo, env)
    assert run.returncode == 0, run.stderr
    assert json.loads(git(repo, env, "show", "refs/heads/results:bw2calc/m/abc-env.json"))["fingerprint"] == FP
    # Cells it changes still need a fingerprint.
    write(repo, "bw2calc/m/abc-env.json", asv_result({"smoke": 2.0}, fingerprint=None))
    run = commit_results(repo, env)
    assert run.returncode == 1
    assert "bw2calc/m/abc-env.json" in run.stderr
