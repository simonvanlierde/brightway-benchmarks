"""`just --list` shows the comment line right above each recipe, so that line must stand alone."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JUST = shutil.which("just")


@pytest.mark.skipif(JUST is None, reason="just is not installed")
def test_each_recipe_summary_is_a_whole_sentence():
    assert JUST is not None
    listing = subprocess.run(
        [JUST, "--list", "--list-heading", "", "--list-prefix", ""],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    sources = [
        line
        for f in [ROOT / "justfile", *sorted((ROOT / "just").glob("*.just"))]
        for line in f.read_text().splitlines()
    ]
    docs = [line.partition(" # ")[2] for line in listing.splitlines() if " # " in line]
    assert docs
    for doc in docs:
        assert doc[0].isupper(), f"summary starts mid-sentence: {doc}"
        at = sources.index(f"# {doc}")
        above = sources[at - 1]
        assert not above.startswith("#") or above.rstrip().endswith((".", ")", ":", "`")), (
            f"summary continues the line above: {doc}"
        )
