# How it works

The repository times Brightway's packages release by release and shows the history on a
static site. Four things happen in order: asv builds and times each release inside a throwaway
box, the timings are committed to a `results` branch, a script turns them into JSON files with a
fixed shape, and a static viewer draws those files.

```mermaid
flowchart LR
    hashes["asv/*.hashes, asv/*.json<br/>which releases, on which stack"] --> box
    docker["docker/Dockerfile"] --> box
    bench["benchmarks/<br/>@bench cases"] --> box
    synth["src/bwbench/<br/>synthetic and real systems"] --> bench
    box["box: throwaway container<br/>scripts/box.sh, scripts/asv.sh"] --> results[("results branch<br/>asv JSON")]
    compat["compat workflow<br/>scripts/compat.sh"] --> compatb[("compat branch<br/>tested sets")]
    results --> export["scripts/export_ui.py"]
    descr["benchmarks/descriptions.toml<br/>findings.toml, invalid.toml"] --> export
    export --> json["index.json + reports<br/>ui/schema/"]
    json --> ui["ui/<br/>Astro + Svelte viewer"]
    compatb --> guide["scripts/export_guidance.py<br/>guidance.json"]
    guide --> ui
    compatb --> site["site workflow<br/>just site + just ui-data"]
    hosted["ratios workflow"] --> ratios[("ratios branch<br/>attested hosted runs")]
    ratios --> comparison["scripts/export_ratios.py<br/>ratios.json"]
    contributed["ratios/contributed/<br/>validated submissions"] --> comparison
    comparison --> ui
    ui --> site
    site --> pages["GitHub Pages"]
```

## What gets timed

- [`asv/`](../asv/) holds one `SUBJECT.hashes` file per Brightway package (`bw2calc`, `bw2data`,
  `bw_graph_tools`, `bw_processing`, `bw_timex`, `matrix_utils`): the releases and commits to
  time. `bw2calc-conda` is a seventh file, a second bw2calc suite on conda-forge's builds.
  `SUBJECT.json` is asv's configuration and `SUBJECT.stack.txt` is the fixed set of
  dependencies every release runs on, so a timing change belongs to the subject and not to its
  dependencies. [`scripts/asv_conf.py`](../scripts/asv_conf.py) reads these files.
- [`benchmarks/`](../benchmarks/) has one `bench_SUBJECT/` folder per package. A case is a setup
  function marked `@bench` that returns the call to time and a check of its result
  ([`src/bwbench/bench.py`](../src/bwbench/bench.py)). One case runs under asv
  ([`src/bwbench/asv.py`](../src/bwbench/asv.py)) and under CodSpeed
  ([`src/bwbench/pytest.py`](../src/bwbench/pytest.py), suites in [`benchmarks/codspeed/`](../benchmarks/codspeed/)).
- [`src/bwbench/`](../src/bwbench/) builds the systems the cases run on. Seeded synthetic
  systems come from [`src/bwbench/synth.py`](../src/bwbench/synth.py) and the profile
  shapes in [`src/bwbench/profiles.py`](../src/bwbench/profiles.py); the calibration data they
  were fitted to is in [`src/bwbench/profiles/`](../src/bwbench/profiles/). Cache folders and
  their hash keys are in [`src/bwbench/cache.py`](../src/bwbench/cache.py). USEEIO and BAFU are read from their
  archives ([`src/bwbench/useeio.py`](../src/bwbench/useeio.py), [`src/bwbench/bafu.py`](../src/bwbench/bafu.py)).
  [`src/bwbench/matrices.py`](../src/bwbench/matrices.py) holds a system and its reference scores.
  [`docs/method.md`](method.md) says what is measured and why the systems look as they do.

Not to be confused with the above: the top-level [`profiles/`](../profiles/) folder holds
pyinstrument reports that a finding links to, not synthetic profiles.

## Where it runs

Brightway's code runs in four places. Each answers a different question and holds a different
token.

| Tier | Where Brightway's code runs | Token and permissions | Question it answers |
| --- | --- | --- | --- |
| CodSpeed (`codspeed` workflow) | A GitHub-hosted runner, under CodSpeed's CPU simulation | `contents: read`, plus `id-token: write` for the upload to CodSpeed | Did this pull request change how many instructions a case takes? |
| Bare-metal asv (`just bench`, `just smoke`) | The box: a throwaway container on a pinned machine, built from [`docker/Dockerfile`](../docker/Dockerfile) | None. The maintainer pushes the `results` branch by hand | How fast is each release, and which release changed it? |
| Hosted ratios (`ratios` workflow) | GitHub-hosted Linux, macOS and Windows runners, no container | `contents: read` to measure; the attest job adds `id-token: write` and `attestations: write`; the publish job, on `main` only, adds `contents: write` for the `ratios` branch | Which set-up is faster on this OS, and by how much? ([method](method.md#hosted-ratios)) |
| Contributed ratios (`bwbench compare` on someone's own machine) | The contributor's machine, in uv environments that `bwbench compare` builds, with no container | None on our side. The `contributed` workflow only validates the file, with `contents: read` | Does the hosted answer hold on other hardware? ([running](running.md#contribute-a-run)) |

This project's own runs use the box. [`scripts/box.sh`](../scripts/box.sh) starts it, and
[`scripts/asv.sh`](../scripts/asv.sh) runs asv inside it. It sees this repository and nothing
else. [`just/local.just`](../just/local.just) holds the benchmark recipes, and [`docs/running.md`](running.md) lists every
recipe and variable. A contributor who runs `bwbench compare` installs Brightway's releases
on their own machine, as any Brightway user does.

The macOS and Windows jobs of `compat`, the `python-probe` workflow, the `python` workflow's
scaling job and the manual `mkl-windows` and `refine-macos` probes also install Brightway straight onto a hosted runner, a
throwaway machine with a read-only token. `cold-install` does so in a fresh container on one.
The Linux jobs of `compat`, `smoke` and `noise-hosted` run the box on a hosted runner. The `compat`
archive job holds `contents: write`, to push the `compat` branch; it installs no Brightway release.

## Where results go

asv writes timings under `results/` in the working checkout. `just results-commit`
([`scripts/results-commit.sh`](../scripts/results-commit.sh)) checks and merges new cells into
the local `results` branch. The [compat workflow](../.github/workflows/compat.yml) writes tested
install sets to the `compat` branch. The [ratios workflow](../.github/workflows/ratios.yml)
publishes attested hosted comparisons to `ratios`. Contributed runs live in `ratios/contributed/`
on `main`.

## The data contract

[`scripts/export_ui.py`](../scripts/export_ui.py) reads the `results` checkout and writes `index.json`
and one report per machine, commit and subject. It also finds the changes between releases.
[`scripts/export_guidance.py`](../scripts/export_guidance.py) writes the install and Python
tables to `guidance.json`. [`scripts/export_ratios.py`](../scripts/export_ratios.py) writes the
comparisons and their summaries to `ratios.json`.
[`ui/src/lib/contract.ts`](../ui/src/lib/contract.ts) validates those files against
[`ui/schema/`](../ui/schema/) and checks the version in each index and the report format.
[`benchmarks/descriptions.toml`](../benchmarks/descriptions.toml) and
[`benchmarks/findings.toml`](../benchmarks/findings.toml) supply the text beside the numbers.
[`benchmarks/invalid.toml`](../benchmarks/invalid.toml) lists results that measured a wrong
calculation, by benchmark, commit and parameter values, each with its reason and a link. The
export leaves those points out of the reports, so the viewer neither plots nor compares them;
the `results` branch keeps the raw files.

## The viewer and the site

[`ui/`](../ui/) is an Astro project with Svelte components: the benchmark explorer, the Setup
page, the about page and the stories (pages in [`ui/src/pages/`](../ui/src/pages/)). It fetches
the JSON at runtime. [`ui/scripts/size.mjs`](../ui/scripts/size.mjs) holds the size budget.

The [site workflow](../.github/workflows/site.yml) checks out `main`, `results` and `compat`, runs
`just site` (which fetches the `ratios` branch too) and `just ui-data`, builds the viewer and publishes everything on GitHub Pages at
<https://simonvanlierde.com/brightway-benchmarks/>. It runs daily and when the viewer or its data
scripts change on `main`.

## Other workflows

All of them are in [`.github/workflows/`](../.github/workflows/).

- Pull requests: `ui` (lint, types, tests, build, size, browser tests), `python`, `checks` (git
  hooks), `pr-title`, `dco`, `codspeed`, `fuzz` (when the release report script changes) and
  `cold-install` (when the README or the workflow changes).
- Scheduled: `compat` (nightly), `python-probe` (daily, plus the end-of-life Pythons on Mondays;
  [running](running.md#which-pythons-work)), `smoke` and `cold-install` (weekly, an install of a
  tested set in a clean container), `links` (weekly web link check), `fair` (weekly),
  `advisories`, `scorecard`, `ratios` (weekly interleaved ratios on three OSes, attested, onto the
  `ratios` branch; [method](method.md#hosted-ratios)).
- Manual: `noise-hosted` (the noise floor on a hosted runner), `mkl-windows` and `refine-macos`
  (solver probes on a Windows and a macOS runner).
- `release` makes the GitHub release when a `vX.Y.Z` tag is pushed, then dispatches `site`.
