"""Rules every GitHub workflow must follow, read from the YAML so a new workflow cannot skip them."""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).resolve().parents[1] / ".github" / "workflows").glob("*.yml"))

# Scheduled workflows that open no issue when they fail, and why.
NOTIFY_EXEMPT = {
    "python-probe.yml": "maps which Pythons Brightway works on: red cells are findings, shown on the site",
    "scorecard.yml": "publish_results allows only approved actions in the workflow; the README badge shows the score",
}


def load(path: Path) -> dict:
    workflow = yaml.safe_load(path.read_text())
    workflow["on"] = workflow.pop(True, workflow.get("on"))  # YAML 1.1 reads the `on` key as True
    return workflow


def scheduled() -> list[Path]:
    return [p for p in WORKFLOWS if isinstance(load(p)["on"], dict) and "schedule" in load(p)["on"]]


@pytest.mark.parametrize("path", scheduled(), ids=lambda p: p.name)
def test_a_scheduled_workflow_reports_its_failure(path: Path):
    if path.name in NOTIFY_EXEMPT:
        return
    jobs = load(path)["jobs"]
    notify = [job for job in jobs.values() if str(job.get("uses", "")).endswith("/report-failure.yml")]
    assert notify, f"{path.name} runs on a schedule but never calls report-failure.yml; call it or exempt it"
    for job in notify:
        assert "github.event_name == 'schedule'" in job["if"]
        assert job["permissions"] == {"issues": "write"}
    others = [job for job in jobs.values() if job not in notify]
    assert all("issues" not in (job.get("permissions") or {}) for job in others), "only the notify job may write issues"


def test_the_exempt_list_names_only_scheduled_workflows():
    assert set(NOTIFY_EXEMPT) <= {p.name for p in scheduled()}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_that_sets_up_uv_sets_the_malware_check(path: Path):
    workflow = load(path)
    for name, job in workflow["jobs"].items():
        if not any(str(step.get("uses", "")).startswith("astral-sh/setup-uv@") for step in job.get("steps", [])):
            continue
        env = {**workflow.get("env", {}), **job.get("env", {})}
        assert env.get("UV_MALWARE_CHECK") == "1", f"{path.name} job {name} installs uv without UV_MALWARE_CHECK"
        assert "malware-check" in env.get("UV_PREVIEW_FEATURES", "")
