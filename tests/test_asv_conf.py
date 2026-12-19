"""scripts/asv_conf.py: what the shell scripts read from asv/SUBJECT.json."""

import importlib
import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "asv_conf.py"
CONF = {
    "repo": "https://example.org/s.git",
    "matrix": {
        "req": {
            "numpy": ["2.5.3"],
            "pip+asv_runner": ["0.2.5"],
            "bw_processing": ["1.6", "git+https://example.org/bwp@abc"],
        }
    },
    "include": [{"python": "3.13", "req": {"numpy": "2.5.3", "scikit-umfpack": ""}}],
    "install_command": ["in-dir={env_dir} python -m pip install --no-deps threadpoolctl==3.7.0"],
}


def load():
    spec = importlib.util.spec_from_file_location("asv_conf", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "asv").mkdir()
    (tmp_path / "asv" / "s.json").write_text(json.dumps(CONF))
    (tmp_path / "asv" / "s.hashes").write_text("v1.0.0\nv1.2.0\n")
    (tmp_path / "asv" / "s.stack.txt").write_text("numpy==2.5.3\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.usefixtures("repo")
def test_stack_in_is_the_latest_release_and_the_matrix_pins():
    assert load().stack_in("s") == [
        "s==1.2.0",
        "numpy==2.5.3",
        "asv_runner==0.2.5",
        "bw_processing==1.6",
    ]


@pytest.mark.usefixtures("repo")
def test_drop_is_what_the_config_varies_and_the_subject():
    # numpy is in an include, but every environment pins it, so the stack keeps it.
    assert load().drop("s") == ["bw-processing", "s", "scikit-umfpack"]


@pytest.mark.usefixtures("repo")
def test_pins_are_the_matrix_and_install_command_pins():
    assert load().pins("s") == [
        "numpy==2.5.3",
        "bw_processing==1.6",
        "threadpoolctl==3.7.0",
    ]


@pytest.mark.usefixtures("repo")
def test_conf_refuses_an_unknown_solver():
    with pytest.raises(SystemExit, match="not cholmod"):
        load().conf("s", "m", "superlu,cholmod", "x86_64")


def test_results_find_the_stack_hash_environments_carry(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    current_stack = importlib.import_module("asv_results").current_stack
    assert current_stack("s") == load().stack_hash("s")
    (repo / "asv" / "s.stack.txt").unlink()
    assert current_stack("s") == ""


def test_every_subject_config_reads(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(REPO)
    module = load()
    for path in (REPO / "asv").glob("*.json"):
        s = path.stem
        assert module.stack_in(s)[0].startswith(f"{s}==")
        assert s.replace("_", "-") in module.drop(s)
        assert module.pins(s)
        assert module.load(s)["repo"].startswith("https://")


@pytest.mark.usefixtures("repo")
@pytest.mark.parametrize(
    ("machine", "results"), [("smoke", ".asv/smoke/s"), ("noise", ".asv/noise/s"), ("stack", ".asv/stack/s")]
)
def test_conf_keeps_the_results_of_a_scratch_machine_under_asv(machine: str, results: str):
    assert load().conf("s", machine, "superlu", "x86_64")[0]["results_dir"] == f"../{results}"
    assert "results_dir" not in load().conf("s", "bench", "superlu", "x86_64")[0]


@pytest.mark.usefixtures("repo")
def test_conf_keeps_energy_results_out_of_the_publishable_history(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("BWBENCH_ENERGY", "1")
    conf = load().conf
    assert conf("s", "bench", "superlu", "x86_64")[0]["results_dir"] == "../.asv/energy/s"
    assert conf("s", "noise", "superlu", "x86_64")[0]["results_dir"] == "../.asv/noise/s"


@pytest.mark.usefixtures("repo")
def test_drop_leaves_out_bw2data_for_bw2calc():
    (Path("asv") / "bw2calc.json").write_text(json.dumps(CONF))
    assert "bw2data" in load().drop("bw2calc")
    assert "bw2data" not in load().drop("s")


@pytest.mark.usefixtures("repo")
def test_stack_in_takes_a_git_pin_whole():
    conf = {**CONF, "matrix": {"req": {"bw_processing": ["git+https://example.org/bwp@abc"]}}}
    Path("asv/s.json").write_text(json.dumps(conf))
    assert load().stack_in("s") == ["s==1.2.0", "git+https://example.org/bwp@abc"]


@pytest.mark.usefixtures("repo")
@pytest.mark.parametrize("solver", ["pypardiso", "klu"])
def test_conf_refuses_an_x86_only_solver_on_another_arch(solver: str):
    with pytest.raises(SystemExit, match=f"{solver} has wheels for x86_64 only"):
        load().conf("s", "m", f"superlu,{solver}", "aarch64")


@pytest.mark.usefixtures("repo")
def test_conf_replaces_the_local_config_whole(monkeypatch: pytest.MonkeyPatch):
    """A rename swaps the file under an asv still reading the old one; a rewrite would truncate it."""
    monkeypatch.setenv("BWBENCH_SOLVERS", "superlu")
    local = Path(".asv/.s.local.json")
    local.parent.mkdir()
    local.write_text("{}")
    with local.open() as reader:
        load().main(["conf", "s", "smoke"])
        assert reader.read() == "{}"  # the old file, untouched
    assert json.loads(local.read_text())["repo"] == CONF["repo"]
    assert [p.name for p in local.parent.iterdir()] == [local.name]  # no temporary file left
