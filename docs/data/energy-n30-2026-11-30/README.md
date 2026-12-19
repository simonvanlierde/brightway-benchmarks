# Energy per first score, 30 November 2026

The run behind [Energy per first score](../../findings.md#energy-per-first-score). All values are
measured: the CPU package's energy from the Intel RAPL counter, which covers every core and process
on the package and nothing outside it. The data is synthetic (generator v5), not licensed inventory
data.

## Files

`rounds.jsonl` holds one JSON object per timed sample:

- `case`, `params`, `env`: the benchmark case, its parameters and the asv environment, which names
  the solver (`pypardiso`, `scikit-umfpack`, or neither for SuperLU).
- `wall` and `cpu`: elapsed and CPU time of the sample, in seconds; `child_cpu` is the CPU time of
  child processes, in seconds.
- `nivcsw` and `nvcsw`: involuntary and voluntary context switches; `minflt` and `majflt`: minor
  and major page faults.
- `energy_j`: the CPU package's energy over the sample in joules, idle draw included.
- `temp_c`: the package temperature at the end of the sample, in °C.

`idle-before.json` and `idle-after.json` hold a five-minute idle baseline each, taken before and
after the samples: `idle_w` (mean watts), `joules`, `seconds`, and `watts`, the five-second
readings in watts.

`machine.txt` holds the CPU model, its microcode and the kernel release.

## How it ran

From repository commit `e095cbf` (generator version 5), with bw2calc 3.1.0, in the benchmark
container pinned to CPUs 16-23, with BLAS and OpenMP on one thread. On this CPU under Linux the
efficiency cores are CPUs 16 to 31 (`/sys/devices/cpu_atom/cpus`). The environments were built
before the first idle baseline:

```sh
export BWBENCH_ENERGY=1 BWBENCH_CPUSET=16-23 BWBENCH_CPUS=8 BWBENCH_MEM=16g
export BWBENCH_MACHINE=noise BWBENCH_SIZES=ecoinvent BWBENCH_MC_SIZES=ecoinvent BWBENCH_WRITE_SIZES=ecoinvent
export BWBENCH_SOLVERS=superlu,pypardiso,umfpack BWBENCH_ROUNDS=1
export BWBENCH_ROUNDLOG=/src/.asv/energy-n30.jsonl
scripts/box.sh scripts/asv.sh bw2calc run --bench just-discover '3.1.0^!'
sleep 60
python3 scripts/idle_energy.py idle-before.json
: >.asv/energy-n30.jsonl
for run in $(seq 30); do
    scripts/box.sh scripts/asv.sh bw2calc run --quick --append-samples \
        --bench "SingleScore.time_first_score\('ecoinvent', 'LCA'\)" '3.1.0^!'
    sleep 10
done
cp .asv/energy-n30.jsonl rounds.jsonl
sleep 60
python3 scripts/idle_energy.py idle-after.json
```

## Recompute the summary

From the repository root:

```sh
python3 scripts/energy_summary.py docs/data/energy-n30-2026-11-30/rounds.jsonl \
    --idle-w "$(jq .idle_w docs/data/energy-n30-2026-11-30/idle-before.json)"
```

`uv run pytest tests/test_findings.py` checks every number in the finding against these files.
