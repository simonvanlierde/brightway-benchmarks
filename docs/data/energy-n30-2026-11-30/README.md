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

## Recompute the summary

From the repository root:

```sh
python3 scripts/energy_summary.py docs/data/energy-n30-2026-11-30/rounds.jsonl \
    --idle-w "$(jq .idle_w docs/data/energy-n30-2026-11-30/idle-before.json)"
```

`uv run pytest tests/test_findings.py` checks every number in the finding against these files.
