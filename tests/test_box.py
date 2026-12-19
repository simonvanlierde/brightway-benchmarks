import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
IMAGE_ID = "sha256:" + "ab" * 32


@pytest.fixture
def box(tmp_path: Path) -> tuple[Path, Path]:
    """A copy of box.sh in a scratch repo, with a docker stub that logs its arguments."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "scripts" / "box.sh", tmp_path / "scripts")
    shutil.copytree(REPO / "docker", tmp_path / "docker")
    stub = tmp_path / "stub"
    stub.mkdir()
    log = tmp_path / "docker.log"
    # `docker image inspect` fails when STUB_NO_IMAGE is set, as if the image were missing;
    # asked for the image's ID (once built), it prints IMAGE_ID.
    (stub / "docker").write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" >> {log}\necho --- >> {log}\n'
        f'[ "$1 $3" != "image --format" ] || {{ echo {IMAGE_ID}; exit 0; }}\n'
        '[ "$1 ${STUB_NO_IMAGE:-}" != "image 1" ]\n'
    )
    (stub / "docker").chmod(0o755)
    return tmp_path, log


def run_box(repo: Path, **env: str) -> subprocess.CompletedProcess:
    path = f"{repo / 'stub'}:/usr/bin:/bin"
    return subprocess.run(
        ["/bin/bash", str(repo / "scripts" / "box.sh"), "echo", "hi"],
        env={"PATH": path, **env},
        capture_output=True,
        text=True,
        check=False,
    )


def test_box_runs_with_no_bwbench_variables(box: tuple[Path, Path]):
    repo, log = box
    out = run_box(repo)
    assert out.returncode == 0, out.stderr
    assert "run" in log.read_text().split("\n")


def test_box_passes_bwbench_variables(box: tuple[Path, Path]):
    repo, log = box
    assert run_box(repo, BWBENCH_SIZES="smoke").returncode == 0
    assert "BWBENCH_SIZES=smoke" in log.read_text().split("\n")


def test_box_passes_the_image_id(box: tuple[Path, Path]):
    """The fingerprint records the ID of the image the box ran, not only its tag."""
    repo, log = box
    assert run_box(repo, BWBENCH_IMAGE_ID="stale").returncode == 0
    args = log.read_text().split("\n")
    assert f"BWBENCH_IMAGE_ID={IMAGE_ID}" in args
    assert "BWBENCH_IMAGE_ID=stale" not in args


def test_box_mounts_the_repo_read_only_and_drops_privileges(box: tuple[Path, Path]):
    repo, log = box
    assert run_box(repo).returncode == 0
    args = log.read_text().split("\n")
    assert f"{repo}:/src:ro" in args
    writable = {a for a in args if a.startswith(str(repo)) and not a.endswith(":ro")}
    # asv/ holds the tracked configs and release lists, so it stays read-only too.
    assert writable == {f"{repo}/{d}:/src/{d}" for d in (".asv", "results", "site")}
    for flag in ("--init", "--cap-drop", "--security-opt", "--pids-limit"):
        assert flag in args


def test_box_rebuilds_an_image_only_when_its_stages_change(box: tuple[Path, Path]):
    repo, log = box
    dockerfile = repo / "docker" / "Dockerfile"

    def built_tag(target: str = "box") -> str:
        log.write_text("")
        out = run_box(repo, STUB_NO_IMAGE="1", BWBENCH_TARGET=target)
        assert out.returncode == 0, out.stderr
        assert f"building the {target} image" in out.stderr
        args = log.read_text().split("\n")
        return args[args.index("-t") + 1]

    def edit(after: str, line: str) -> None:
        text = dockerfile.read_text()
        assert after in text
        dockerfile.write_text(text.replace(after, f"{after}\n{line}", 1))

    box_tag, codspeed, conda = built_tag(), built_tag("codspeed"), built_tag("conda")
    assert box_tag.startswith("bwbench-box:")
    assert built_tag() == box_tag
    # The codspeed and conda stages, and comments anywhere, are not the box image's.
    edit("AS codspeed", "RUN true")
    edit("AS conda", "RUN true")
    edit("AS box", "# a comment")
    assert built_tag() == box_tag
    assert built_tag("codspeed") != codspeed
    assert built_tag("conda") != conda
    # codspeed builds on box, so a box edit is a codspeed edit too.
    codspeed = built_tag("codspeed")
    edit("AS box", "RUN true")
    assert built_tag() != box_tag
    assert built_tag("codspeed") != codspeed


def test_box_image_prints_the_image_without_running_it(box: tuple[Path, Path]):
    repo, log = box
    out = subprocess.run(
        ["/bin/bash", str(repo / "scripts" / "box.sh"), "--image"],
        env={"PATH": f"{repo / 'stub'}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.startswith("bwbench-box:")
    assert "run" not in log.read_text().split("\n")


def run_in_box(tmp_path: Path, command: str, path: str = "/usr/bin:/bin") -> tuple[int, str]:
    """in-box.sh with /src moved into a scratch folder, running a shell command: its pid and stdout."""
    script = tmp_path / "in-box.sh"
    script.write_text((REPO / "scripts" / "in-box.sh").read_text().replace("/src", str(tmp_path)))
    with subprocess.Popen(
        ["/bin/sh", str(script), "sh", "-c", command],
        env={"PATH": path, "HOME": str(tmp_path), "TMPDIR": str(tmp_path)},
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        out, _ = proc.communicate()
    return proc.pid, out


def test_in_box_execs_the_command(tmp_path: Path):
    # The command must replace in-box.sh, so signals sent to the box reach it directly.
    pid, out = run_in_box(tmp_path, "echo $$")
    assert out.strip() == str(pid)


def test_in_box_runs_without_git(tmp_path: Path):
    # The conda image (the conda-forge compat column) has no git.
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for tool in ("sh", "mktemp"):
        (bin_ / tool).symlink_to(shutil.which(tool, path="/usr/bin:/bin") or tool)
    _, out = run_in_box(tmp_path, "echo ran", path=str(bin_))
    assert out == "ran\n"


def test_in_box_config_does_not_outlive_the_run(tmp_path: Path):
    """A run that writes config to its home leaves nothing for the next; the caches stay in .asv/."""
    _, first = run_in_box(tmp_path, "mkdir -p $HOME/.config/pip && touch $HOME/.config/pip/pip.conf && echo $HOME")
    _, second = run_in_box(tmp_path, "echo $HOME; ls -A $HOME; echo $UV_NO_CONFIG $PIP_CONFIG_FILE")
    home, *rest = second.split()
    assert home != first.strip()
    assert rest == [".gitconfig", "1", "/dev/null"]  # only what in-box.sh itself writes
    _, caches = run_in_box(tmp_path, "echo $XDG_CACHE_HOME $UV_CACHE_DIR")
    assert caches.split() == [f"{tmp_path}/.asv/home/.cache", f"{tmp_path}/.asv/uv-cache"]


def test_box_lets_codspeed_turn_aslr_off_with_seccomp_on(box: tuple[Path, Path]):
    repo, log = box
    assert run_box(repo).returncode == 0
    assert not any(a.startswith("seccomp=") for a in log.read_text().split("\n"))
    log.write_text("")
    assert run_box(repo, BWBENCH_TARGET="codspeed").returncode == 0
    args = log.read_text().split("\n")
    assert f"seccomp={repo}/docker/seccomp-noaslr.json" in args
    assert not any("unconfined" in a for a in args)
    for flag in ("--cap-drop", "no-new-privileges"):
        assert flag in args


def runner(repo: Path) -> Path:
    """A runner on PATH that logs the contract variables box.sh hands it, then its arguments."""
    stub = repo / "stub" / "bwbench-runner"
    stub.write_text(
        "#!/bin/sh\nfor v in IMAGE RW TMPFS MEM NOASLR; do "
        'eval "echo $v=\\${BWBENCH_RUNNER_$v-unset}"; done >&2\necho "args $*" >&2\n'
    )
    stub.chmod(0o755)
    return stub


def test_box_hands_the_run_to_a_runner_on_path(box: tuple[Path, Path]):
    repo, log = box
    runner(repo)
    out = run_box(repo, BWBENCH_TARGET="codspeed", BWBENCH_MEM="16g")
    assert out.returncode == 0, out.stderr
    assert "RW=.asv results site" in out.stderr
    assert "TMPFS=6g" in out.stderr
    assert "MEM=16g" in out.stderr
    assert "NOASLR=1" in out.stderr
    assert f"args {repo} env " in out.stderr
    assert out.stderr.rstrip().endswith("scripts/in-box.sh echo hi")
    assert "run" not in log.read_text().split("\n"), "docker ran as well"
    # Unset, the runner keeps its own memory default; a plain box sets no ASLR flag.
    out = run_box(repo)
    assert "MEM=unset" in out.stderr
    assert "NOASLR=unset" in out.stderr


def test_box_runner_can_be_turned_off(box: tuple[Path, Path]):
    repo, log = box
    runner(repo)
    out = run_box(repo, BWBENCH_RUNNER="")
    assert out.returncode == 0, out.stderr
    assert "IMAGE=" not in out.stderr
    assert "run" in log.read_text().split("\n")


def test_seccomp_profile_is_dockers_default_plus_addr_no_randomize():
    profile = json.loads((REPO / "docker" / "seccomp-noaslr.json").read_text())
    assert profile["defaultAction"] == "SCMP_ACT_ERRNO"
    personality = [r for r in profile["syscalls"] if r["names"] == ["personality"]]
    allowed = {r["args"][0]["value"] for r in personality}
    assert 0x40000 in allowed  # ADDR_NO_RANDOMIZE; the rest are Docker's own, which moby may change
    assert all(r["action"] == "SCMP_ACT_ALLOW" and r["args"][0]["op"] == "SCMP_CMP_EQ" for r in personality)


def test_box_passes_the_commit_in(box: tuple[Path, Path]):
    """Git cannot read a worktree's .git from inside the box, so box.sh names the commit."""
    repo, log = box
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t.test", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert run_box(repo).returncode == 0
    assert f"BWBENCH_COMMIT={head}" in log.read_text().split("\n")


def energy_box(repo: Path, gate: str | None = "ok", **env: str) -> subprocess.CompletedProcess:
    """An energy run against a scratch RAPL counter, with a gate stub that logs the CPUs it protects."""
    rapl = repo / "rapl"
    rapl.mkdir(exist_ok=True)
    (rapl / "energy_uj").write_text("1000\n")
    runner(repo)
    path = repo / "stub" / "bwbench-gate"
    if gate is not None:
        path.write_text('#!/bin/sh\necho "gate on ${BWBENCH_GATE_CPUS-unset}" >&2\nexec "$@"\n')
        path.chmod(0o755 if gate == "ok" else 0o644)
    return run_box(repo, BWBENCH_ENERGY="1", BWBENCH_RAPL=str(rapl), **env)


def test_box_energy_run_gates_the_cpus_it_runs_on(box: tuple[Path, Path]):
    """A runner takes no extra mounts, so an energy run goes to docker, through the quiet gate."""
    repo, log = box
    cpus = "0-5"
    out = energy_box(repo, BWBENCH_CPUSET=cpus)
    assert out.returncode == 0, out.stderr
    assert "IMAGE=" not in out.stderr, "the runner took an energy run"
    assert f"gate on {cpus}" in out.stderr, "the quiet gate does not protect the CPUs the box runs on"
    args = log.read_text().split("\n")
    # Docker masks /sys/devices/virtual/powercap in the box, so the counter goes elsewhere.
    assert f"type=bind,source={repo / 'rapl'},target=/run/rapl,readonly" in args
    assert args[args.index("--group-add") + 1] == str((repo / "rapl" / "energy_uj").stat().st_gid)
    assert args[args.index("--cpuset-cpus") + 1] == cpus
    assert "BWBENCH_RAPL=/run/rapl" in args


@pytest.mark.parametrize(("gate", "cpuset"), [(None, "0-5"), ("not executable", "0-5"), ("ok", None)])
def test_box_energy_run_refuses_to_run_without_the_quiet_gate(
    box: tuple[Path, Path], gate: str | None, cpuset: str | None
):
    repo, log = box
    out = energy_box(repo, gate=gate, **({"BWBENCH_CPUSET": cpuset} if cpuset else {}))
    assert out.returncode == 2
    assert "quiet gate" in out.stderr
    assert "run" not in log.read_text().split("\n")


def test_box_puts_tmp_on_a_tmpfs(box: tuple[Path, Path]):
    """bw2data and bw_timex write their projects under /tmp; every run keeps them off the overlay disk."""
    repo, log = box
    assert run_box(repo).returncode == 0
    args = log.read_text().split("\n")
    assert args[args.index("--tmpfs") + 1] == "/tmp:rw,exec,size=6g,mode=1777"  # noqa: S108 - the container's /tmp, not the host's


def test_running_md_lists_every_bwbench_variable() -> None:
    # The BWBENCH_RUNNER_* names belong to the runner contract at the top of box.sh, not the table.
    names = {
        m
        for folder in ("src", "scripts", "benchmarks", "just")
        for f in (REPO / folder).rglob("*")
        if f.is_file() and f.suffix in {".py", ".sh", ".just", ""}
        for text in [f.read_text(errors="ignore")]
        for m in [
            *re.findall(r"\bBWBENCH_[A-Z_]*[A-Z]\b", text),
            # knob("scenarios", ...) reads BWBENCH_SCENARIOS without spelling it out
            *(f"BWBENCH_{k.upper()}" for k in re.findall(r"\bknob\(\s*\"([a-z_]+)\"", text)),
        ]
        if not m.startswith("BWBENCH_RUNNER_")
    }
    running = (REPO / "docs" / "running.md").read_text()
    table = running[running.index("## Environment variables") :]
    missing = sorted(n for n in names if f"`{n}`" not in table)
    assert not missing, f"docs/running.md's environment table misses {missing}"
