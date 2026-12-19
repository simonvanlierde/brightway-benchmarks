"""Interleaved ratios between environments, and the result file that holds them.

``bwbench compare`` (``bwbench.compare``) runs a case in several environments, the arms of a
comparison, in randomized multiple interleaved trials (RMIT): each round runs every arm once,
in a new random order, so drift on a shared machine lands on all arms alike. An arm's time in
a round is the median of a few calls in one fresh process. A candidate's ratio is the
geometric mean over rounds of its time over the baseline's in the same round, with a 95%
percentile bootstrap interval over rounds. Below 1 the candidate is faster. The seconds are
context only: on a shared runner they move from week to week, the ratio much less.

The file's shape is ``ratios.schema.json`` beside this module, which documents every field.
``problems(doc)`` checks a file against it and against what the schema cannot express: no
control or format character in any key or string, an RFC 3339 ``created``, valid fingerprints
(each arm's with its lock), one time per round, one ratio per candidate arm, and a ratio and
interval that follow from the times and the seed (``ratio_seed``), recomputed.
Standard library only, apart from ``jsonschema`` in ``problems``.
"""

from __future__ import annotations

import json
import math
import random
import re
import statistics
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from bwbench.fingerprint import problems as fingerprint_problems

FORMAT = "bwbench-ratios/1"
SCHEMA = Path(__file__).with_name("ratios.schema.json")
ECOINVENT_SOLVER_CASES = {
    "solvers-ecoinvent-first-score": "bench_lca.SingleScore.time_first_score",
    "solvers-ecoinvent-new-demand": "bench_lca.NewDemand.time_redo_lci",
}
RESAMPLES = 10_000
LEVEL = 0.95
RTOL = 1e-6  # a stored ratio against the one recomputed from the stored seconds (JSON keeps 17 digits)

CONTRIBUTED = re.compile(r"(?:^|/)ratios/contributed/([a-z0-9][a-z0-9-]*)/(\d{4}-\d{2}-\d{2})\.json$")
COUNTS = ("rounds", "repeats", "seed", "resamples")  # the file's integer fields
MAX_ROUNDS = 200  # as ratios.schema.json: ten times the default, so the bootstraps stay bounded
MAX_BYTES = 256 * 1024  # the solvers comparison at 20 rounds is about 5 KiB
# Labels a machine's own name gives: a domain name, a macOS default computer name ("Ada's
# MacBook Pro", "Adas-MacBook-Pro"), Ubuntu's <user>-<model> ("ada-ThinkPad-X1"), a Windows
# default one (DESKTOP-4F2K9QX). A domain ends in a common top-level label or a country code, so
# "ubuntu-24.04", "m2.max" and "intel.xe" pass.
# shortcut: only these defaults; a custom host name passes, and the pull request review catches it.
LAPTOPS = (
    "thinkpad|ideapad|yoga|legion|xps|latitude|precision|inspiron|vostro|elitebook|probook|zbook"
    "|pavilion|envy|zenbook|vivobook|rog|aspire|swift|surface|virtualbox"
)
VENDORS = "lenovo|dell|hp|asus|acer|microsoft|msi|framework|apple"
# Country-code top-level domains: the two-letter entries of IANA's root zone list, version
# 2026111500. Refresh: curl -s https://data.iana.org/TLD/tlds-alpha-by-domain.txt | grep -x '..'
CCTLDS = (
    "ac|ad|ae|af|ag|ai|al|am|ao|aq|ar|as|at|au|aw|ax|az|ba|bb|bd|be|bf|bg|bh|bi|bj|bm|bn|bo|br|bs|bt|bv|bw|by|bz|"
    "ca|cc|cd|cf|cg|ch|ci|ck|cl|cm|cn|co|cr|cu|cv|cw|cx|cy|cz|de|dj|dk|dm|do|dz|ec|ee|eg|er|es|et|eu|fi|fj|fk|fm|"
    "fo|fr|ga|gb|gd|ge|gf|gg|gh|gi|gl|gm|gn|gp|gq|gr|gs|gt|gu|gw|gy|hk|hm|hn|hr|ht|hu|id|ie|il|im|in|io|iq|ir|is|"
    "it|je|jm|jo|jp|ke|kg|kh|ki|km|kn|kp|kr|kw|ky|kz|la|lb|lc|li|lk|lr|ls|lt|lu|lv|ly|ma|mc|md|me|mg|mh|mk|ml|mm|"
    "mn|mo|mp|mq|mr|ms|mt|mu|mv|mw|mx|my|mz|na|nc|ne|nf|ng|ni|nl|no|np|nr|nu|nz|om|pa|pe|pf|pg|ph|pk|pl|pm|pn|pr|"
    "ps|pt|pw|py|qa|re|ro|rs|ru|rw|sa|sb|sc|sd|se|sg|sh|si|sj|sk|sl|sm|sn|so|sr|ss|st|su|sv|sx|sy|sz|tc|td|tf|tg|"
    "th|tj|tk|tl|tm|tn|to|tr|tt|tv|tw|tz|ua|ug|uk|us|uy|uz|va|vc|ve|vg|vi|vn|vu|wf|ws|ye|yt|za|zm|zw"
)
HOST_LIKE = re.compile(
    rf"^[\w-]+(\.[\w-]+)*\.(com|net|org|edu|gov|io|dev|local|lan|home|internal|corp|{CCTLDS})$"
    "|['\u2019`]?s[ -]?(macbook|imac|mac\\b)"  # U+2019, the curly apostrophe macOS writes
    rf"|^(?!({VENDORS})-)[a-z0-9]+-({LAPTOPS})\b"
    r"|^(desktop|laptop)-[a-z0-9]{7}$",
    re.IGNORECASE,
)
# A home folder, with either separator; in a file's JSON text a backslash is escaped as \\.
# /home/linuxbrew (Homebrew on Linux) and /Users/Shared are no one's home.
USER_FOLDER = re.compile(
    r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"]+|/home/(?!linuxbrew\b)[^/\s\"]+|/Users/(?!Shared\b)[^/\s\"]+|/root(?=/)",
    re.IGNORECASE,
)


def interleave(arms: list[str], rounds: int, rng: random.Random) -> list[list[str]]:
    """The run order: ROUNDS rounds, each every arm once in a fresh random order."""
    return [rng.sample(arms, len(arms)) for _ in range(rounds)]


def geometric_mean_ratio(baseline: list[float], candidate: list[float]) -> float:
    """The geometric mean over rounds of candidate / baseline, paired by round."""
    if len(baseline) != len(candidate) or not baseline:
        msg = f"{len(candidate)} candidate rounds against {len(baseline)} baseline rounds"
        raise ValueError(msg)
    return math.exp(statistics.fmean(math.log(c / b) for b, c in zip(baseline, candidate, strict=True)))


def ratio_seed(seed: int, comparison: str, candidate: str) -> int:
    """The bootstrap seed of one ratio, from the file's SEED: a validator can recompute the interval."""
    return random.Random(f"{seed}/{comparison}/{candidate}").randrange(2**32)  # noqa: S311 - not a secret


def bootstrap_interval(
    baseline: list[float], candidate: list[float], seed: int, resamples: int = RESAMPLES, level: float = LEVEL
) -> tuple[float, float]:
    """A percentile bootstrap interval for ``geometric_mean_ratio``, resampling whole rounds.

    A round's pair stays together: it shares the machine's state at that moment, which is the
    point of interleaving. Each resample draws len(rounds) rounds with replacement.
    """
    logs = [math.log(c / b) for b, c in zip(baseline, candidate, strict=True)]
    if not logs:
        msg = "no rounds to resample"
        raise ValueError(msg)
    rng = random.Random(seed)  # noqa: S311 - resampling, not a secret
    n = len(logs)
    means = sorted(statistics.fmean(rng.choices(logs, k=n)) for _ in range(resamples))
    tail = (1 - level) / 2
    lo = means[math.floor(tail * (resamples - 1))]
    hi = means[math.ceil((1 - tail) * (resamples - 1))]
    return math.exp(lo), math.exp(hi)


def problems(doc: object) -> list[str]:
    """What makes DOC not a valid ratio result file; empty when it is one."""
    from jsonschema import Draft202012Validator  # noqa: PLC0415 - only the validator needs it

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    found = [f"{'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}" for e in validator.iter_errors(doc)]
    found += _text_problems(doc)
    if isinstance(doc, dict):  # the schema's "integer" lets 4.0 through, and range(4.0) fails
        found += [f"{k}: {doc[k]!r} is not written as a whole number" for k in COUNTS if isinstance(doc.get(k), float)]
    if found or not isinstance(doc, dict):
        return found  # the checks below assume the shape
    found += _created_problems(doc["created"])
    found += [f"fingerprint: {p}" for p in fingerprint_problems(doc["fingerprint"])]
    ids = Counter(c["id"] for c in doc["comparisons"])
    found += [f"comparisons: comparison {i!r} twice" for i, n in ids.items() if n > 1]
    for c in doc["comparisons"]:
        found += _comparison_problems(c, doc["rounds"], doc["seed"], doc["resamples"])
    return found


def _text_problems(value: object, where: str = "") -> list[str]:
    """Control and format characters (Unicode Cc, Cf) in VALUE's keys and strings: the site shows them.

    A bidi override or an escape sequence would change how a public page or a terminal reads.
    """
    if isinstance(value, str):
        bad = sorted({f"U+{ord(ch):04X}" for ch in value if unicodedata.category(ch) in {"Cc", "Cf"}})
        return [f"{where or '(top)'}: control or format character {', '.join(bad)}"] if bad else []
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    found = []
    for key, v in items:
        path = f"{where}/{ascii(key)[1:-1]}" if where else ascii(key)[1:-1]
        if isinstance(key, str):
            found += [f"{p} (a key)" for p in _text_problems(key, path)]
        found += _text_problems(v, path)
    return found


def _created_problems(created: str) -> list[str]:
    """Jsonschema checks ``format: date-time`` only where rfc3339-validator is installed."""
    try:
        when = datetime.fromisoformat(created)
    except ValueError:
        when = None
    if when is None or when.tzinfo is None or "T" not in created.upper():
        return [f"created: not an RFC 3339 date-time: {created!r}"]
    return []


def _arm_problems(where: str, arm: dict, rounds: int, *, large_solver: bool) -> list[str]:
    """Check per-round timing, memory and environment evidence for one arm."""
    has_peak = "peak_rss_bytes" in arm
    if arm["missing"] is not None:
        return [f"{where}: peak RSS on a missing arm"] if has_peak else []
    found = [f"{where}/fingerprint: {p}" for p in fingerprint_problems(arm["fingerprint"], need_lock=True)]
    if len(arm["seconds"]) != rounds:
        found.append(f"{where}: {len(arm['seconds'])} times for {rounds} rounds")
    if large_solver:
        os_name = (arm["fingerprint"] or {}).get("os")
        if os_name in ("Darwin", "Linux") and not has_peak:
            found.append(f"{where}: missing peak RSS")
        elif os_name not in ("Darwin", "Linux") and has_peak:
            found.append(f"{where}: peak RSS is unavailable on {os_name!r}")
    return found


def _comparison_problems(c: dict, rounds: int, seed: int, resamples: int) -> list[str]:
    """What is wrong with comparison C beyond its shape."""
    found, where, arms = [], f"comparisons/{c['id']}", c["arms"]
    expected_case = ECOINVENT_SOLVER_CASES.get(c["id"])
    if expected_case and (c["case"] != expected_case or c["params"] != {"size": "ecoinvent", "cls": "LCA"}):
        found.append(f"{where}: expected {expected_case} on the ecoinvent profile with LCA")
    is_solver_comparison = c["id"] == "solvers" or expected_case is not None
    for name, arm in arms.items():
        if is_solver_comparison and arm["missing"] is None and arm["solver"] != name:
            found.append(f"{where}/arms/{name}: measured solver {arm['solver']!r} does not match the arm")
        found += _arm_problems(f"{where}/arms/{name}", arm, rounds, large_solver=expected_case is not None)
    if c["baseline"] not in arms:
        return [*found, f"{where}: baseline {c['baseline']!r} is not an arm"]
    per = Counter(r["candidate"] for r in c["ratios"])
    found += [
        f"{where}: candidate {name!r} has {per[name] or 'no'} ratio{'' if per[name] == 0 else 's'}"
        for name in arms
        if name != c["baseline"] and per[name] != 1
    ]
    for r in c["ratios"]:
        cand = arms.get(r["candidate"])
        if cand is None or r["candidate"] == c["baseline"]:
            found.append(f"{where}: candidate {r['candidate']!r} is not a candidate arm")
            continue
        if per[r["candidate"]] != 1:
            continue  # reported above; each copy would rerun its bootstrap
        bootstrap = (ratio_seed(seed, c["id"], r["candidate"]), resamples)
        found += _ratio_problems(f"{where}/ratios/{r['candidate']}", r, arms[c["baseline"]], cand, rounds, bootstrap)
    return found


def _close(stored: float, want: float) -> bool:
    """Whether the STORED number matches the recomputed WANT; a stored integer past float range matches nothing."""
    try:
        return math.isfinite(want) and math.isclose(stored, want, rel_tol=RTOL)
    except OverflowError:
        return False


def _ratio_problems(where: str, r: dict, base: dict, cand: dict, rounds: int, bootstrap: tuple[int, int]) -> list[str]:
    """What is wrong with ratio R between BASE and CAND; BOOTSTRAP is its seed and resample count."""
    both = base["missing"] is None and cand["missing"] is None
    if r["missing"] is not None:
        return [f"{where}: missing, but both arms have times"] if both else []
    if not both:
        return [f"{where}: a ratio from a missing arm"]
    if len(base["seconds"]) != rounds or len(cand["seconds"]) != rounds:
        return []  # reported with the arm
    try:
        want = geometric_mean_ratio(base["seconds"], cand["seconds"])
        window = bootstrap_interval(base["seconds"], cand["seconds"], *bootstrap)
        medians = {"baseline": statistics.median(base["seconds"]), "candidate": statistics.median(cand["seconds"])}
    except (ArithmeticError, ValueError):  # a time of 1e400, or one so small a division overflows
        return [f"{where}: the seconds are too large or too small to give a ratio"]
    out = [
        f"{where}/seconds/{side}: {r['seconds'][side]!r}, but the round median is {median!r}"
        for side, median in medians.items()
        if not _close(r["seconds"][side], median)
    ]
    if not _close(r["ratio"], want):
        out.append(f"{where}: ratio {r['ratio']!r}, but the seconds give {want!r}")
    lo, hi = r["ci95"]
    if lo > hi:
        out.append(f"{where}: interval [{lo!r}, {hi!r}] has its low above high")
    elif not lo <= r["ratio"] <= hi:
        out.append(f"{where}: ratio {r['ratio']!r} outside its interval [{lo!r}, {hi!r}]")
    # 10,000 resamples of 20 rounds take about 0.01 s per ratio.
    w_lo, w_hi = window
    if not (_close(lo, w_lo) and _close(hi, w_hi)):
        out.append(f"{where}: interval [{lo!r}, {hi!r}], but the seed gives [{w_lo!r}, {w_hi!r}]")
    return out


def slug(machine: str) -> str:
    """The folder name for a machine label: lower case, each run of other characters one dash."""
    return re.sub(r"[^a-z0-9]+", "-", machine.lower()).strip("-")


def contribution_problems(path: Path, doc: dict) -> list[str]:
    """What keeps the file at PATH, holding DOC, out of ``ratios/contributed/``; empty when it may go in.

    On top of ``problems``: the path is ``ratios/contributed/<slug of machine>/<date created>.json``,
    the tier is ``contributed`` (only an attestation proves ``hosted``), the machine label is
    not a default host name, no user folder appears, and the file is small and regular.
    """
    if found := contribution_file_problems(path):
        return found
    found = []
    machine, day = str(doc.get("machine", "")), str(doc.get("created", ""))[:10]
    m = CONTRIBUTED.search(path.as_posix())
    if m is None:
        found.append(
            f"goes in ratios/contributed/<machine>/<YYYY-MM-DD>.json: ratios/contributed/{slug(machine)}/{day}.json"
        )
    else:
        if m[1] != slug(machine):
            found.append(f"folder {m[1]!r}, but machine {machine!r} gives {slug(machine)!r}")
        if m[2] != day:
            found.append(f"file name {m[2]!r}, but the run was created on {day!r}")
    if doc.get("tier") != "contributed":
        found.append(f"tier is {doc.get('tier')!r}; a contributed file says 'contributed'")
    if HOST_LIKE.search(machine):
        found.append(f"machine {machine!r} looks like a host name; use a label such as the CPU model")
    if USER_FOLDER.search(path.read_text(encoding="utf-8")):
        found.append("names a user folder (/Users/..., /home/..., /root/... or C:\\Users\\...); replace it with ~")
    return found


def contribution_file_problems(path: Path) -> list[str]:
    """Why the file at PATH is not safe to read as a contribution: a link, not a regular file, too large."""
    if path.is_symlink() or not path.is_file():
        return [f"{path.as_posix()} is not a regular file"]
    if (size := path.stat().st_size) > MAX_BYTES:
        return [f"{size // 1024} KiB, more than {MAX_BYTES // 1024} KiB"]
    return []
