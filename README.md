# brightway-benchmarks

[![python](https://github.com/simonvanlierde/brightway-benchmarks/actions/workflows/python.yml/badge.svg)](https://github.com/simonvanlierde/brightway-benchmarks/actions/workflows/python.yml)
[![CodSpeed](https://img.shields.io/endpoint?url=https://codspeed.io/badge.json)](https://app.codspeed.io/simonvanlierde/brightway-benchmarks?utm_source=badge)
[![license](https://img.shields.io/badge/license-BSD--3--Clause-blue.svg)](LICENSE)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/simonvanlierde/brightway-benchmarks/badge)](https://scorecard.dev/viewer/?uri=github.com/simonvanlierde/brightway-benchmarks)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/15991/badge)](https://www.bestpractices.dev/projects/15991)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.23727602.svg)](https://doi.org/10.5281/zenodo.23727602)

How fast is [Brightway](https://docs.brightway.dev), and does it still give the right answer?
This repository times everyday LCA calculations across Brightway's releases: a single score,
many functional units at once, and Monte Carlo. Reference checks run alongside the timings;
[the method](docs/method.md) explains the checks and their limits. A release that slows a
calculation or changes a checked score shows up in the history.

Most benchmarks run on synthetic databases sized and structured like ecoinvent, so anyone can
rerun them and publish the results. A direct-solver score on the synthetic database takes 1.4
to 1.6 times as long as factorizing the real ecoinvent matrix
([#54](https://github.com/simonvanlierde/brightway-benchmarks/issues/54)). Two real databases sit
beside them: USEEIO 1.1 (US EPA, public domain) and BAFU 2025 (Swiss Federal Office for the
Environment), downloaded from [files.brightway.dev](https://files.brightway.dev/) by pinned
SHA-256 when `BWBENCH_SIZES=useeio` or `bafu` is set. BAFU 2025 is never copied into this
repository or its results.

Every case's history is in the
[benchmark explorer](https://simonvanlierde.com/brightway-benchmarks/).

## Results so far

[Make your Brightway faster](docs/faster.md) lists what to install or call. Four findings
(all single-threaded on a pinned benchmark machine, `bw2calc 3.1.0` unless noted):

- [The solver sets the time for one score.](docs/findings.md#the-solver-sets-the-time-for-one-score) On an ecoinvent-sized synthetic database (1 thread),
  UMFPACK on OpenBLAS takes 1.03 s, PyPardiso 2.22 s and SciPy's SuperLU 4.98 s. (PyPardiso also scales across threads.)
- [bw2calc 3.0.0 made `IterativeLCA` about 12 times slower with UMFPACK](docs/findings.md#bw2calc-300-slowed-iterativelca-without-pypardiso-and-310-fixed-it), and
  about 25 times with SuperLU. 3.1.0 fixed it.
- [bw2data 4.7 lost a faster database write](docs/findings.md#bw2data-47-lost-the-faster-database-write): an earlier commit had
  cut its time by 35%.
- [bw_timex 1.3.0 made the time-explicit LCI about 19 times slower.](docs/findings.md#bw_timex-130-made-the-time-explicit-lci-about-19-times-slower) 1.3.2
  fixed it, and 1.4.0 is faster again.

## Install a set that works

The [Setup page](https://simonvanlierde.com/brightway-benchmarks/) shows a tested starting setup
and the latest check and last passing set for each tested environment, including coverage gaps.
It gives install commands for uv, pip, conda and pixi, pinned to a dated set.
[docs/running.md](docs/running.md#install-a-set-that-works) explains the installation files.

## Run it yourself

You need Docker and [just](https://just.systems). These recipes run Brightway's code in a
throwaway container, not on your machine. [How it works](docs/architecture.md#where-it-runs)
lists where else it runs. Without Docker, you can still add your machine's solver ratios with
`bwbench compare` ([Contribute a run](docs/running.md#contribute-a-run)).

```sh
just smoke                                 # every package's oldest and latest release, small database
BWBENCH_SIZES=ecoinvent just bench bw2calc # every bw2calc release on the ecoinvent-sized database
just compat 3.13                           # today's releases together on Python 3.13
```

## More

- [Findings](docs/findings.md): what the histories show
- [Method](docs/method.md): what is measured, the synthetic databases, the noise floor
- [Calibration experiments](docs/generator-calibration.md#checking-the-profile-with-the-sweep): check a profile against the calibration guards over several seeds
- [How it works](docs/architecture.md): how a run becomes the site, and where each part lives
- [Running](docs/running.md): every recipe, the compat columns and the `BWBENCH_*` variables
- [CONTRIBUTING.md](.github/CONTRIBUTING.md): checks, tests and how to sign off commits
- [SECURITY.md](.github/SECURITY.md) and the [assurance case](docs/assurance-case.md)
- [GOVERNANCE.md](.github/GOVERNANCE.md), [ROADMAP.md](ROADMAP.md) and
  [CHANGELOG.md](CHANGELOG.md)
- [Code of conduct](.github/CODE_OF_CONDUCT.md) and [license](LICENSE)
