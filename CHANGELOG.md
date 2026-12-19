# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Each result's fingerprint (version 2) records the box image's ID (`sha256:…`) and the data
  the cases ran on: the generator version, and the USEEIO and BAFU releases with their archive
  checksums and LCIA methods. Results with a version 1 fingerprint stay valid.
- `just results-commit --replay` puts a local `results` branch that diverged from
  `origin/results` on top of it, keeping both sides' cells.
- `benchmarks/invalid.toml` lists results that measured a wrong calculation, and the viewer leaves
  their points out. It lists `JacobiGMRESLCA`'s Monte Carlo points on bw2calc 2.4.0 and 2.5.0.
- With `BWBENCH_ENERGY=1`, ASV records CPU package joules per call as `track_energy_NAME` beside
  time in [local results under `.asv/`](docs/running.md#energy-per-operation). They stay off the
  published history and the site ([decision 0008](docs/decisions/0008-energy-stays-local.md)), and
  `just results-commit` refuses a result file that holds one.
- With `BWBENCH_ENERGY=1`, the round log records the CPU package temperature at the end of each
  sample (`temp_c`), and `scripts/energy_summary.py` prints each case's lowest and highest sample
  and temperature beside the median.
- The round log (`BWBENCH_ROUNDLOG`) records voluntary context switches and minor and major page
  faults per timed sample, so a wait that is not preemption shows.
- bw_processing 2.0 and matrix_utils 1.0 join the release histories. The matrix_utils history
  runs every release against bw_processing 2.0 and stats-arrays 5.0.1.
- `just tidy-envs` (`scripts/tidy_envs.py`) removes asv environments asv has not used in 30
  days and hardlinks identical files across the rest. asv never removes an environment whose
  matrix entry is gone, and installs the matrix packages with pip, which copies about 300 MB of
  numpy, scipy and pandas into each one: on the benchmark node, 62 stale environments held 37 GB.
- `bwbench compare solvers-ecoinvent` times the solvers' first score and a second demand on the
  synthetic ecoinvent-sized profile, and records each arm's peak resident memory on Linux and
  macOS. The comparisons page shows that peak RSS beside the ratio
  ([method.md](docs/method.md#hosted-ratios)).
- When scikit-umfpack fails to build, `bwbench compare` names the packages it needs, in the
  terminal and in the arm's `missing` reason: `brew install suite-sparse swig` on macOS, and the
  apt packages on Linux. On Apple Silicon the PyPardiso arm is recorded as missing because MKL has no build there.
- bw2calc 4.0.0 joins the bw2calc history. [Make your Brightway faster](docs/faster.md) shows how
  to turn off UMFPACK's iterative refinement with `CalculationConfig(iterative_refinement=False)`.
- A contributed Apple M1 run (`ratios/contributed/apple-m1/`) joins the comparisons page.
- The Setup page's conda-forge column runs on macOS and Windows too, not only on Linux.
- New findings: [PyPardiso's MKL search](docs/findings.md#every-new-lca-object-under-pypardiso-searches-for-mkl-again)
  on real USEEIO and on a Windows runner, and
  [`JacobiGMRESLCA` Monte Carlo at 100,000 products](docs/findings.md#jacobigmreslca-draws-monte-carlo-about-175-times-faster-than-iterativelca-at-100000-products).
- `scripts/refine_probe.py` and the manual `refine-macos` workflow time UMFPACK solves with
  iterative refinement on and off on macOS.

### Changed

- The round log records `child_cpu`, the CPU of child processes, and `noise_summary.py` counts it
  as busy time. PyPardiso's MKL search forks `ldconfig` and `gcc` in every call, which read as
  13% idle before.
- The box image installs its Debian packages from a dated snapshot.debian.org archive, each pinned
  to the version the current image holds, so a rebuild gets the same SuiteSparse and SWIG.
- The Findings page lists its stories and no longer repeats a story's finding under Headlines.
  Its sidebar groups fold.
- A result file may hold at most 200 rounds, and `bwbench compare --rounds` refuses more.

### Fixed

- `just results-commit` refuses a run that timed no case: every new cell skipped or failed. The
  message names the result files, as a file left in `results/` by an earlier, dropped run trips it too.
- The Monte Carlo correctness check solves the matrices bw2calc sampled (`technosphere_mm.matrix`),
  not `technosphere_matrix`. bw2calc 2.5.0's `JacobiGMRESLCA` kept a copy there that draws never
  reached, so it solved the first draw's matrix every time and the old check agreed with it
  ([brightway2-calc#187](https://github.com/brightway-lca/brightway2-calc/issues/187)).
- The finding that bw2calc 3.0.0 doubled `JacobiGMRESLCA`'s Monte Carlo time is corrected: 2.4.0
  and 2.5.0 were faster only because their draws skipped the solve. The old link still reaches it.
- bw2calc's Monte Carlo benchmarks skip a case whose solver holds a copy of the technosphere matrix
  that draws never reach (`JacobiGMRESLCA` on 2.4.0 and 2.5.0), instead of failing its score check.
- After a stack change, the viewer keeps a commit's cases that only the older stack's file holds.
  A partial rerun on the new stack used to hide them.
- A later run that skips a cell keeps the earlier timing and samples for it.
- bw2data's database write checks compare scores at the precision the datapackage stores, so
  bw_processing 2.0's float64 amounts pass the same tolerance as older float32 ones.
- The Setup page's floors column runs its cases. Every floors job failed before, at pytest's
  plugin load and on SciPy older than 1.15.
- When a benchmark is killed at its timeout, the next benchmark removes its leftovers: the
  temporary Brightway folder and a partial USEEIO download over an hour old.
- Back on the Across machines page returns to the Benchmarks overview instead of leaving the site.
- A report that fails to load on the Benchmarks overview loads again the next time you open it.
- Setup's solver tip names the release its figures come from.
- A value at a unit boundary reads in the next unit up: "1.00 s", not "1000 ms".
- `bwbench validate` no longer reruns the bootstrap for each duplicate ratio.
- `bwbench compare --help` shows the full list of comparisons.

### Removed

- `scripts/registry_vs_sqlite.py` and `just registry-vs-sqlite`, the one-off comparison with
  sentier-brightway's Parquet registry.

## [0.3.0] - 2026-11-16

### Upgrading

- Python 3.13 or newer is required (`requires-python = ">=3.13"`). Run `uv sync` on 3.13.
- The first run rebuilds the box image once under its new tag, and the benchmark environments get
  new names from each `asv/<package>.stack.txt`'s first line.
- An energy run (`BWBENCH_ENERGY=1`) needs `BWBENCH_CPUSET` and a quiet gate (`BWBENCH_GATE` or
  `bwbench-gate` on `PATH`): neither has a default any more ([running](docs/running.md)).

### For readers of the history pages

- The findings, the solver story and the site's masthead quote the generator v5 histories. A
  direct-solver score on the synthetic database now takes 1.4 to 1.6 times as long as factorizing
  real ecoinvent 3.12, against 4 to 7.6 times on v4. So the solver gaps shrink: SuperLU against
  conda-forge's UMFPACK goes from about 10 to about 5 times, and bw2calc 3.0.0's `IterativeLCA`
  slowdown grows from 5 to 12 times with UMFPACK ([findings](docs/findings.md)).
- The box's `/tmp` is a tmpfs from the v5 rerun on, so bw2data's `DatabaseWrite` times a write to
  memory, about 6% faster than to the container's disk. bw_timex's times do not change
  ([method](docs/method.md#how-the-results-stay-reproducible)).
- Every benchmark's history starts again from the rerun after the change to generator version 5 in
  this release. Earlier times stay in the results branch's git history
  ([method](docs/method.md#how-the-results-stay-reproducible)). The site and its release table
  now leave out the earlier generator versions' times, which had stayed in the histories of the
  commits the rerun did not cover.
- The synthetic ecoinvent profile shares supplier lists across activity families and passes its
  structural and solver-fill checks over four seeds ([calibration](docs/generator-calibration.md)).
- bw_timex's timeline cases (`TimelineLCI`, `HeatingTimeline`) time every sample as a first
  `TimexLCA.lci()` of its session, with bw_timex's in-session caches cleared before it. Before,
  each sample after a process's first could take the functional unit's solve from that cache.
- `MultiScores` runs `MultiLCA` at 30 demands only, as the stories read it: it has no direction
  to switch, and at 1 and 10 demands it timed the same factorization. The forward and adjoint
  variants keep 1, 10 and 30.
- `Conditioning` is recorded in the SuperLU environment only. It is SciPy's estimate, with the
  same SciPy in every environment, so the PyPardiso and UMFPACK environments timed the same
  factorization again: a quarter of each bw2calc release's run.

### Added

- An Atheris harness over `bwbench validate --contribution` (`tests/fuzz_ratios.py`) runs in the
  `fuzz` workflow in place of the release report's, and a Hypothesis test holds the same contract
  in `pytest`: a result file from outside is refused with its problems, never a traceback or a hang.
- A weekly `ratios` workflow on GitHub's Linux, macOS and Windows runners: interleaved ratios with
  95% intervals between solvers, install paths (PyPI against conda-forge), Pythons (3.12, 3.14 and
  3.15 against 3.13) and, on macOS and Windows, each of bw2calc's and bw2data's latest two
  releases. Each result file is attested and published on the `ratios` branch, one folder per run
  (`hosted/<YYYY-MM-DD>-<run id>/<OS>.json`). The same measurement runs anywhere as
  `bwbench compare`, and `bwbench validate` checks a result file ([method](docs/method.md#hosted-ratios)).
- An "Across machines" view under Benchmarks shows those ratios one row per machine, with the
  95% interval drawn around 1 and a summary per choice over the reference and hosted machines: the
  range where they agree, or "Differs between machines" when they do not ([decision 0007](docs/decisions/0007-comparisons-across-machines.md)).
- Apple Accelerate's sparse LU as an arm of `bwbench compare solvers` on macOS 15.5 or newer,
  patched into bw2calc through a small C wrapper that compiles on first use. Elsewhere the arm
  is recorded as missing ([running](docs/running.md#contribute-a-run)).
- Contributed runs: anyone can time the solvers on their own machine with
  `uvx --from git+https://github.com/simonvanlierde/brightway-benchmarks bwbench compare` and add
  the result file by pull request to `ratios/contributed/`. The `contributed` workflow runs
  `bwbench validate --contribution`, which also checks the file's path, tier and labels
  ([running](docs/running.md#contribute-a-run)).
- Every result file carries an environment fingerprint (CPU, core type, kernel, SMT, governor,
  power profile, Python, BLAS, lock), and `just results-commit` refuses a new result without one.
  A file that keeps cells from a run in another environment lists that run's fingerprint under
  `kept_fingerprints` ([method](docs/method.md#how-the-results-stay-reproducible)).
- Result files keep each case's raw samples next to its median, so the noise rule can be rerun
  from the `results` branch.
- A nightly canary on the benchmark machine: a fixed workload whose drift is the machine's, kept
  apart from the histories (`just canary`, `just canary-check`,
  [running](docs/running.md#the-nightly-canary)).
- `MonteCarloConvergence` compares IID and scrambled Sobol sampling on the smoke model at 16, 64
  and 256 draws. Its error uses an independent 4096-draw Monte Carlo mean
  ([benchmark](benchmarks/bench_bw2calc/bench_lca.py)).
- A Python support probe outside the asv harness (`scripts/py_probe.py`, the `python-probe`
  workflow): install, import and one score on Python 3.11 to 3.15 daily on three operating
  systems, and on 3.9 and 3.10 weekly on Linux ([running](docs/running.md#which-pythons-work)). A
  package with no release for a Python is left out there, not counted as a failure.
- A condition estimate for every size, recorded next to its times (`bench_lca.Conditioning`), so a
  solver's score error reads against how hard the matrix is: USEEIO about 6, BAFU 2025 about 1e22
  ([findings](docs/findings.md#a-score-error-reads-against-the-matrixs-condition-number)).
- BAFU 2025, the Swiss Federal Administration's LCI database, as a real size beside USEEIO
  (`BWBENCH_SIZES=bafu`). It is downloaded once and never copied into this repository
  ([real databases](docs/method.md#the-real-databases)).
- A home-heating case on BAFU 2025: a heat pump against a gas boiler in the Netherlands, as
  bw2calc's `MultiLCA` and as a sweep over COP and renewable share, rebuilt per scenario or solved
  with `redo_lci` on one factorization ([method](docs/method.md#the-home-heating-case)).
- A [solver-choice story](https://simonvanlierde.com/brightway-benchmarks/stories/solver-choice/):
  what to install for a fast bw2calc on conda, pip, uv or Apple silicon, with the real-ecoinvent times
  behind it.
- A [cuDSS finding](docs/findings.md#cudss-refactorizes-real-ecoinvent-in-37-ms-but-that-isnt-a-monte-carlo-draw-yet):
  GPU factorization times on real ecoinvent next to the CPU solvers, and what they don't cover.
- `BWBENCH_ENERGY=1` logs each timed sample's CPU package energy on Intel CPUs, and
  `scripts/energy_summary.py` gives the joules and watts per case. The numbers stay local
  ([running](docs/running.md#energy-per-operation)).
- `just profile` runs one benchmark case under pyinstrument, and findings link the profiles behind
  them ([running](docs/running.md#benchmarks)).
- Full-size runs time bw_processing and matrix_utils at 10,000 resource groups; the first numbers
  come with the rerun.
- The synthetic ecoinvent profile's sparse-LU fill can now be compared with real databases'
  ([#54](https://github.com/simonvanlierde/brightway-benchmarks/issues/54)).
- `just dataset` builds the synthetic systems as a dataset for Zenodo: per profile, its matrices
  and ecoSpold2 files, with a dataset card, metadata and SHA-256 sums. It refuses the real
  databases and scans every ecoSpold2 file for licensed identifiers
  ([running](docs/running.md#publish-the-synthetic-inputs)).

### Changed

- `scripts/box.sh` hands the box to a host's own runner, such as a CPU-slot runner, through
  `BWBENCH_RUNNER` or `bwbench-runner` on `PATH`, with the contract at the top of the script. An
  energy run needs a quiet gate (`BWBENCH_GATE` or `bwbench-gate`) and `BWBENCH_CPUSET`; neither
  has a default any more.
- The bw_timex cases write their background databases once per process, not before every
  sample: about 25 s a sample at the ecoinvent size.
- The heating cases cache their expanded factors and process indices beside the BAFU archive, so
  after a run's first heating process each one reads the archive once, not three times (about
  6 s a process).
- `scripts/asv.sh`, `scripts/stack.sh`, `scripts/codspeed-venv.sh` and `just site` read the asv
  configs through one tested script, `scripts/asv_conf.py`, instead of inline Python.
- Each `asv/<package>.stack.txt` names the cutoff it was resolved at, and `just stack` refuses to
  resolve at any other than `scripts/in-box.sh`'s. The new first line renames the benchmark
  environments once.
- The box image's tag covers its own Dockerfile stage only, so an edit to the CodSpeed or conda
  stage no longer rebuilds it. The first run after this change rebuilds it once under the new tag.
  `scripts/box.sh --image` prints the tag.
- `bwbench.synth` holds only the generator. The profiles are in `bwbench.shapes`, the system
  container and its reference scores in `bwbench.matrices`, and the calibration statistics in
  `bwbench.stats`. `scripts/run_crate.py` now runs without numpy or scipy.

### Removed

- **Breaking:** Python 3.12 is no longer supported. The
  benchmark environments, box image and compat matrix (now 3.13 and 3.14) run on 3.13, and the
  generator v5 rerun is timed on 3.13.
- `scripts/compat_changes.py`, the report of newly failing compat jobs, which no recipe or workflow
  ran. The compat workflow's issue drafts and the Setup page show failures.
- The generator's experimental input-sharing controls, which were off in every registered profile
  and did not bring the fill down
  ([calibration choices](docs/generator-calibration.md#keeping-fill-explicit)).

### Fixed

- `just codspeed` stops with "no instruction counts" when no callgrind file gives one, instead of
  reporting success with an empty `instructions.tsv`. The compat suites' tag download retries and
  times out, so one transient GitHub error no longer reads as "no tag". `results-commit.sh`
  refuses results that name a user folder of the person running it.
- `bwbench validate --contribution` refuses a result file that used to crash or hang it, instead of
  failing with a traceback: JSON nested thousands deep, a time or interval of 1e400, a `rounds` or
  `resamples` written as `4.0`, and `resamples` above 100,000 (the schema now caps it).
- `HeatingTimeline` skips bw_timex 1.1.0 and 1.2.0 with `NotApplicable`. Their biosphere `flip_array` has one
  entry however many flows a process has, which bw_processing 1.5 and later reject with `ShapeMismatch`
  on BAFU's multi-flow processes. bw_timex 1.2.1 fixed it
  ([issue 212](https://github.com/brightway-lca/bw_timex/issues/212)).
- A run at one database size no longer wipes the other sizes' results.
- `bwbench validate --contribution` takes a machine label such as `intel.xe`: only a real
  country-code domain counts as a host name, not every label ending in two letters.
- `BWBENCH_MEM` now reaches a host's runner too; it used to keep the runner's own memory limit.
- `bwbench compare` writes a file its own validator accepts when an arm prints coloured errors or
  the CPU model is too long for a machine label (it then uses the OS and architecture).
- `scripts/dataset.py` stops with exit code 2 and writes nothing when every profile asked for is
  left out, instead of writing an empty dataset that blocks its output folder.

### Viewer

#### Added

- A Findings item in the masthead and a `/findings/` page: the headline findings grouped by package,
  each with its history and its story where it has one, then every write-up of `docs/findings.md`,
  rendered on the page. Stories keep their URLs and mark Findings as current ([decision
  0005](docs/decisions/0005-findings-in-the-masthead.md)).
- A benchmark view that shows a finding names it and links its write-up.
- The masthead search lists benchmarks and the sections of Findings, the stories and About as you
  type, from a [Pagefind](https://pagefind.app/) index built after the site. Words match in any
  order, and arrow keys move through the results.
- Findings has an outline of every write-up beside it on a wide screen.
- The footer names the copyright holder and the BSD 3-Clause licence.
- A Python versions table (3.11 to 3.15 on Linux, macOS and Windows) and an end-of-life table (3.9
  and 3.10) on Benchmarks, with a one-line summary on Setup, from the optional `pythonSupport` field
  of `guidance.json`. A failure shows with its reason; a package no release of which declares the
  Python reads "Not declared".
- An "Across machines" view under Benchmarks shows the hosted and contributed ratios one row per
  machine, with the 95% interval drawn around 1 and a summary per choice over the reference and
  hosted machines: the range where they agree, or "Differs between machines" when they do not
  ([decision 0007](docs/decisions/0007-comparisons-across-machines.md)).
- The viewer links each subject to its Brightway docs and each benchmark to its CodSpeed page.

#### Changed

- Setup and the other viewer pages end where their content ends, with the footer right after it,
  instead of filling at least one screen height. On a large screen the whole of Setup shows,
  footer included. The footer appears once the page's data has loaded, and Setup's heading, check
  grid and "From the benchmarks" list no longer move as the data arrives.
- Setup's copy is shorter and plainer. The check results under the selects no longer repeat the
  Python version, a failed test-suite result takes one sentence instead of three, the check grid
  says "Select a result to show its install command", and the comparison link reads "Does it hold
  on other machines?", since it shows the published machines, not yours. Without tested setups,
  Setup says so ("No tested setups to show") and points to Benchmarks once.
- The Benchmarks view draws its first content about 24% sooner: 2.70 s to 2.06 s for both the
  first heading and LCP (median of 9 runs), with first contentful paint and layout shift unchanged. The page now preloads the
  viewer's three script chunks from its HTML, so the browser no longer finds the Svelte runtime a
  round trip after the other two. Measured on a 390 px phone with Chromium's Fast 3G profile (1.6
  Mbit/s down, 562 ms round trip) and a 4x CPU slowdown, from a gzipping server.
- Setup is about installing ([decision 0006](docs/decisions/0006-setup-installs.md)): the solver
  comparison, the Python versions table and the release changes moved to Benchmarks, and a short
  "From the benchmarks" list links to them. The check grid sits beside the install set, the check
  descriptions fold under "What each check covers", and the files, package versions and "Copy
  latest" fold under "What's in this set". Setup opens on the visitor's own operating system.
- The Python versions table takes one row for a package that gives the same result on every system.
- Benchmarks drops its finding cards for a link to Findings, groups each regression's environments
  into one row, and folds the improvements behind their count.
- The footer links Method, Cite, GitHub and About only; the stories are reached from Findings.
- A headline on Findings opens its story where it has one and its write-up otherwise; its history is
  a link of its own.
- Typing in the search no longer leaves Setup for Benchmarks.
- A finding's write-up link in `index.json` opens the site's `/findings/` page, not the Markdown on
  GitHub.
- PyPardiso has one colour on every chart, story and preview card: its conda-forge environments are
  labelled "PyPardiso", not "PyPardiso, MKL", as it only runs on MKL. UMFPACK's BLAS variants keep
  their own colours.
- A history's band is the noise allowance its release changes are counted against, not the middle
  half of the samples, so a move that leaves it reads as a change. The tip and the data table give
  each value's allowance ([method](docs/method.md#changes-on-the-history-pages)).
- Benchmarks and Setup use readable names, open with what the site checks, and show a plain
  message when data fails to load.
- From a design review:
  - The Benchmarks catalogue is one collapsible group per package, with the current benchmark's
    group open, and a shade at the foot while more is below. Names that several packages share
    say which package they are in.
  - Evidence a reader acts on (change evidence, check-grid headers, install notes, the chart's
    reading guide) is 14px; 12px stays for dates, build ids and captions.
  - Benchmarks sections, toolbar, tables and chart end on one right edge.
  - The chart's environment notes sit in two columns, its focus hint on one line beside Download
    SVG, and each line is named at its end where there is room. The series colours are re-stepped
    so KLU, PyPardiso and UMFPACK differ in hue, and the focused series draws larger.
  - The heating story opens with its totals as bars in tonnes of CO2-eq, one unit throughout, and
    moves the model's assumptions below the table. It links the benchmark charts that run on it.
  - About and the stories share a centred measure, show the current page in the nav and footer, end
    with a link back to Setup.
  - Setup spans its intro over both columns, groups the install files under "Files for this set",
    puts a failed check's explanation beside its status and makes Copy latest a bordered button.
  - Up to 60rem wide the masthead is one row with the search behind an icon. On a phone benchmark
    parameters stack at full width, and disclosure summaries, footer links and install file links
    are 44px high (the other targets keep their own sizes).
  - The viewer's gzip budget is 182 KB (was 180 KB).

#### Fixed

- Setup's line on Python versions no longer says "The reasons are below the table" when a
  version fails in part: Setup has no table there, only the link to it on Benchmarks.
- Following "compare it across machines", or a link to a chart, inside Benchmarks moves keyboard focus
  to the new content instead of leaving it on the page.
- With JavaScript off, the note that the page needs it shows on the first screen instead of below a
  blank one.
- Setup keeps its install guidance when the site build cannot reach the compatibility data, and
  shows the night's checks the same morning: the compat run now starts the site build itself.
- Moving between Setup and Benchmarks no longer shifts the page: the masthead links keep their width
  when one turns bold, and the scrollbar's gutter is always reserved. The viewer draws its masthead
  before its script runs, so arriving from a static page does not flash an empty page.
- The check grid on Setup no longer scrolls vertically: hidden cell labels hung below its last row.
- Setup marks the selected check cell with a fill and a bottom bar, so a keyboard user can tell it from
  the focused cell, which keeps the outline.
- Site polish: Findings and the stories link a benchmark's history only when the published data has
  it, and say so otherwise. An unknown address gets a 404 page with links to Setup, Benchmarks and
  Findings. Setup draws its heading and intro before the viewer's script, so a phone shows them
  about 2 s sooner. Changes past twice or half read "about 5 times faster", the install command
  wraps at spaces only, phone charts keep their marker shapes, each page's title is its one h1,
  and an empty search links the catalogue.
- The search on Findings, the stories and About lists results as you type, as it does on Setup and
  Benchmarks. Before, it showed nothing until Enter, and Enter then opened Benchmarks with the
  words and the results list at once. Enter now opens the first result.
- The search results no longer open as an empty box under the field while the page results load.
- On a phone, the interval graphic on Across machines is labelled "Against 1", not "Interval", which sat directly under the "95% interval" value and read as the same column twice.

## [0.2.0] - 2026-11-01

### Added

- A benchmark viewer with Setup and Benchmarks pages, searchable histories, release comparisons,
  solver evidence and linked findings. It includes accessible charts and data tables, phone layouts,
  a theme switch, sharing previews and project metadata ([viewer](ui/README.md)).
- Dated installation sets for uv, pip, conda and pixi, retained beyond workflow artifact expiry.
  Setup shows each check’s latest result and last passing set, including failed checks and coverage
  limits ([installation sets](docs/running.md#install-a-set-that-works)).
- A 39-job nightly compatibility matrix covering Python 3.12, 3.13 and 3.14 on Linux, macOS and
  Windows, including dependency floors, pre-releases and upstream test suites. Conda checks remain
  Linux-only ([coverage](docs/running.md#the-nightly-runs)).
- Compatibility reports identify new failures, recoveries and continuing failures. Failed diagnostic
  jobs retain an upstream issue draft for a person to review and post
  ([compatibility reports](https://github.com/simonvanlierde/brightway-benchmarks/blob/v0.2.0/docs/running.md#report-newly-failing-jobs)).
- USEEIO 1.1 as a public-domain input for bw2calc benchmarks, fetched by a pinned checksum and checked
  against a reference solve ([real database](docs/method.md#the-real-databases)).
- Synthetic ecoSpold2 import benchmarks that require no ecoinvent licence, plus optional benchmarks
  of a licensed release. The import checks that every exchange links ([method](docs/method.md)).
- Experimental controls for shared input lists and locality, with seed-by-seed calibration reports.
  These controls remain off in registered profiles ([calibration](docs/generator-calibration.md#checking-the-profile-with-the-sweep)).
- GPU factorization and fixed-sparsity update probes for cuDSS, PARDISO analysis reuse timings, and
  a benchmark of UMFPACK iterative refinement ([method](docs/method.md)).
- A versioned JSON export for the viewer, including benchmark explanations, release changes beyond
  measurement noise and Apache Otava change points ([viewer data](ui/README.md#the-data)).
- Findings and installation guidance explaining measured regressions and solver choices, including
  the Monte Carlo slowdown in JacobiGMRESLCA ([findings](docs/findings.md),
  [faster workflows](docs/faster.md)).
- A project DOI, governance and contribution guidance, roadmap and security assurance case
  ([assurance case](docs/assurance-case.md)).

### Changed

- The README is a project overview; findings, methods and operating instructions now have their own
  pages ([running](docs/running.md)).
- Dependency-floor checks use corrected lower bounds for the tested Brightway packages
  ([compatibility checks](docs/running.md#compat)).
- Release comparisons use each case’s measured spread, distinguish fixed-stack changes and keep
  hash-only experiments out of release summaries ([release comparisons](ui/README.md#what-it-shows)).

### Fixed

- Selecting a compatibility check keeps its Python version, install command and URL aligned;
  changing package manager no longer silently switches Python ([viewer](ui/README.md#what-it-shows)).
- Archived installation sets preserve their latest passing date and run after artifacts expire,
  and pylock files accept supported Python patch releases older than the CI runner’s
  ([archive](docs/running.md#the-compat-archive)).
- Sampling an import from a relative ecoinvent release folder now keeps readable links to its
  datasets and MasterData ([import benchmarks](docs/method.md)).
- Missing interpreters in old asv environments no longer fail an otherwise completed run when
  installation versions are collected ([running](docs/running.md#benchmarks)).

### Security

- Compatibility installation sets are accepted only from this repository’s main-branch compatibility
  workflow, with repository and workflow provenance checked before artifact downloads
  ([trust boundaries](docs/assurance-case.md#trust-boundaries)).
- Viewer data exports reject symlink output paths before deleting or writing files, protecting
  host files from links planted in container-writable output folders
  ([trust boundaries](docs/assurance-case.md#trust-boundaries)).

### Removed

- The asv-generated history pages. Existing links redirect to the new benchmark explorer
  ([viewer](ui/README.md#what-it-shows)).

### Viewer

#### Added

- SoftwareSourceCode JSON-LD on the homepage and About page, generated from the project’s metadata
  ([viewer](ui/README.md#what-it-shows)).
- Adaptive Brightway leaf icons and social preview cards with descriptive image metadata
  ([viewer](ui/README.md#what-it-shows)).
- A sun/moon toggle remembers the chosen theme.
- An About page explains the project and privacy, with search and sharing metadata. Check freshness
  sits beside All checks, and GitHub and build identity sit in the footer
  ([viewer](ui/README.md#what-it-shows)).
- Two pages, Setup and Benchmarks, with a benchmark search in the masthead
  ([viewer](ui/README.md#what-it-shows)).
- Setup gives an install command for uv, pip, conda or pixi, pinned to a dated set that does not
  change, with a link that copies the newest one.
- Setup lists every check by platform and Python version in a grid; select one to install its set.
- Setup and Benchmarks show curated findings, each linked to the chart behind it.
- Each page has its own shareable URL, and old benchmark links and homepage anchors still work.
- Search benchmarks by name, and filter release changes by package and direction.
- Release changes lists regressions first, with improvements grouped by benchmark.
- A chart's legend buttons bring one environment forward.
- Benchmarks opens on the findings and the latest release changes, each change with a small history
  line.
- A benchmark explains each parameter under its control, and links its values, solvers and source to
  their documentation.
- Setup says which machine timed the solvers, and notes when that is not your platform.
- Setup lists a failing check on your platform, such as an upstream test suite, before the install
  command, and the command has a copy button.
- Charts with three releases or fewer set environments a little apart, and commits that are not
  releases draw faint, with a count under the chart.
- The explorer explains each benchmark, its parameters and the values you choose, such as what
  `JacobiGMRESLCA` does.
- A JSON Schema for the data: an index (format version 1) and reports in Bencher Metric Format v0.
- `src/lib/contract.ts` loads both from a configurable URL and checks them against the schema and
  each other.
- The maintainer view: each benchmark's history over its releases, one line per environment, with
  its parameters, measure and machine picked from the data and kept in the URL. Changes the data
  lists are marked on the chart and listed below it, and a data table holds every value.
- A start page listing what moved beyond its noise in each package's latest release, worse first.
- The chart can be read with the keyboard and downloaded as SVG; the site has light and dark themes,
  fits a phone, and is checked against WCAG 2.2 AA in browser tests.
- `changes` in the index (optional, so `format_version` stays 1): where a series moved, by release
  against its noise or as a change point.
- Optional `label` on environments and `bounds` on measures in the index: the name to show for an
  environment, and what a metric's lower and upper values are.

#### Changed

- A new flat blue look, with red and teal kept for worse and better results ([design](DESIGN.md)).
- Change tables reflow into labelled rows on phones, and no text is smaller than 12px.

#### Fixed

- Desktop operating-system, Python and package-manager selects share a row, and check explanations
  use the table's labels ([viewer](ui/README.md#what-it-shows)).
- Setup shows test results and coverage before Copy, and offers optional instructions for a new uv
  project ([viewer](ui/README.md#what-it-shows)).
- Phones show checks for the selected platform and collapse longer parameter explanations. Desktop
  check grids indicate hidden columns ([viewer](ui/README.md#what-it-shows)).
- Benchmark search keeps keyboard focus while typing and shows matches on phones
  ([viewer](ui/README.md#what-it-shows)).
- Release-change history lines keep each package's commits separate, and benchmark explanations meet
  the 12px minimum text size ([viewer](ui/README.md#what-it-shows)).
- Opening a change keeps the machine that measured it, and narrow charts keep their first and last
  release labels.
- A link to an unknown benchmark says how to find it.

## [0.1.0] - 2026-10-28

The first release. It times six Brightway packages over their released versions on seeded
synthetic databases, checks each LCA score against an independent reference, and publishes
the history on GitHub Pages. The README describes what is measured and how to run it.

### Added

- **Benchmarks.** asv suites for bw2calc (2.0 to 3.1.0), bw2data (4.6 to 4.8), bw_processing,
  matrix_utils, bw_graph_tools and bw_timex (from 1.1.0), each over its released versions on
  one fixed set of dependencies (`asv/<package>.stack.txt`), so only the package changes along
  a history. `just stack` resolves the set and `just stack-check` shows which releases still
  run on it. Cells cover a first score, a second functional unit, many functional units at
  once, Monte Carlo, database writes, graph traversal, datapackage and matrix building, the
  time-explicit LCI, peak memory (`peakmem_*`) and cold import time (`timeraw_*`).
- **Checks.** Each LCA score is checked against a reference that uses no Brightway code, so
  a fast but wrong release fails. Monte Carlo draws are checked only for finite values and
  bw_timex against bw2calc's own score; the builder and traversal cases have no score to
  check. bw2data's reference uses amounts rounded to float32, as bw_processing 1.6 stores
  them ([bw_processing#112](https://github.com/brightway-lca/bw_processing/issues/112)).
  Cases a release crashes on for a reported upstream reason are skipped with the link, and
  run again in a release with the fix.
- **Solvers.** `BWBENCH_SOLVERS` picks bw2calc's and bw_graph_tools' solver environments:
  `superlu`, `pypardiso` and `umfpack`, plus the experimental `klu` and `umfpack-T`, which
  are patched into bw2calc (a case fails if bw2calc never reached the patch).
  `bw2calc-conda` runs the bw2calc suite on conda-forge's NumPy, SciPy, PyPardiso and
  scikit-umfpack (OpenBLAS and MKL BLAS) for bw2calc 2.4.0 and 3.1.0. `just solver-lci`
  times bw2calc's own `lci()` with one solver, and the `solvers-macos` workflow runs it on
  Apple Silicon. `scripts/solver_factorize.py` times the real ecoinvent matrix for anyone
  with a licence.
- **Synthetic databases.** `system(profile, seed=...)` generates an LCA system as
  bw_processing datapackages or a bw2data database. The `ecoinvent` profile copies the
  structure of ecoinvent 3.12 cut-off (loops, hub suppliers, locality, waste treatments,
  units) from published quantiles only; `smoke`, `mc100k`, `regional`, `exiobase` and
  `stress-random` cover other sizes and structures. `measure()` reports the statistics that
  calibrate the profile and drive LU fill, and `measure_stats.py` refreshes a profile.
- **Running it.** `just smoke`, `just bench`, `just noise`, `just site`, `just
  results-commit`, `just registry-vs-sqlite` and `just codspeed`. Brightway's code runs only
  in a throwaway container with the repository read-only, no capabilities, a new home folder
  and no uv or pip config each run, and limits from `BWBENCH_CPUS`, `BWBENCH_MEM` and
  `BWBENCH_THREADS`. `BWBENCH_SIZES` and its per-case
  variants pick the database size, and `BWBENCH_ROUNDS` the rounds. `just bench` skips what
  already succeeded, so a stopped backfill resumes. `@bench` writes a case once for both asv
  and pytest-codspeed; `just codspeed` runs a suite under CodSpeed's CPU simulation with
  address randomization off (`docker/seccomp-noaslr.json`).
- **Reproducible results.** Each run keeps a PEP 751 lock file per environment (a
  `versions-*.txt` with build strings for conda) and a `bwbench-run-*.txt` record of the
  commit and generator version that wrote each file. The RO-Crate over the results credits
  each file to that commit and names the profiles. `just noise` measures the run-to-run spread per case; the
  README gives the noise floor on the pinned machine and on a hosted runner
  (`noise-hosted` workflow).
- **Publishing.** `just results-commit` keeps results on a `results` branch, refusing any that
  name the host or a name in `BWBENCH_PRIVATE_NAMES`, and the `site` workflow builds the
  history pages from it, daily and after new results. The front page says how to read the graphs and, from the nightly
  `compat` runs, which Brightway set works together today, with its `requirements.txt` and
  `pylock.toml`.
- **Compatibility.** `just compat PYTHON [latest|floors|pre]` installs today's PyPI releases
  of brightway25, bw_graph_tools and bw_timex, at the newest versions, at their dependencies'
  declared floors, or with pre-releases, and runs every case once. The `compat` workflow runs
  it nightly on Linux (Python 3.12 to 3.14), macOS and Windows.
- **Project.** CONTRIBUTING.md, SECURITY.md with a 14-day answer and a security assessment,
  CITATION.cff, and workflows for checks, a weekly smoke run, CodSpeed on pull requests,
  Atheris fuzzing of the result parser, OpenSSF Scorecard, the DCO sign-off on fork pull
  requests, and releases with a signed provenance attestation.

### Changed

For readers of the history pages, which were published before this release:

- bw2data's score check moved to the float32 reference above, and its tolerance from 1e-6 to
  1e-12, so `track_score_error` drops from about 5.7e-8 at the ecoinvent size to about
  1e-15. That is a step in the published history, not a change in bw2data.
- bw2data 4.8 moved the release cutoff to 2026-10-20 and re-resolved bw2data's fixed stack
  (deepdiff 9.1.0, peewee 4.5.3, pydantic 2.14), so bw2data's timings start a new history.
- PyPI environments no longer write `versions-*.txt` beside their results: the lock file
  holds the same versions. The files already published stay.
- The published RO-Crate credits each result file to the commit that wrote it. Files written
  before the run records existed show the commit as `unknown`, where the crate used to name
  whatever commit last wrote it.

[Unreleased]: https://github.com/simonvanlierde/brightway-benchmarks/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/simonvanlierde/brightway-benchmarks/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/simonvanlierde/brightway-benchmarks/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/simonvanlierde/brightway-benchmarks/releases/tag/v0.1.0
