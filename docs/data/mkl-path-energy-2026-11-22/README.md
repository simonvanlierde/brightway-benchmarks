# MKL library path and energy, 22 November 2026

The run behind the seven-pair paragraph of
[Every new LCA object under PyPardiso searches for MKL again](../../findings.md#every-new-lca-object-under-pypardiso-searches-for-mkl-again).
All values are measured: elapsed time and the CPU package's energy from the Intel RAPL counter. The
data is synthetic (generator v5, ecoinvent size), not licensed inventory data.

## Files

`default-N.jsonl` and `direct-N.jsonl` hold one sample each, for pair N of 7: `default` lets
PyPardiso search for MKL, `direct` sets `PYPARDISO_MKL_RT` to the environment's `libmkl_rt.so.3`.
Their fields are those of the [energy run's round log](../energy-n30-2026-11-30/README.md#files),
without `temp_c` and `child_cpu`.

`idle.json` holds the five-minute idle baseline taken before the pairs, in the energy run's format,
plus `busy_cpus`: the CPU time other work used during the baseline, in CPUs.

## How it ran

From repository commit `d1b8dba` (generator version 5), with bw2calc 3.1.0 and only the PyPardiso
environment, in the benchmark container pinned to CPUs 16 to 23, with BLAS and OpenMP on one
thread:

```sh
export BWBENCH_ENERGY=1 BWBENCH_CPUSET=16-23 BWBENCH_CPUS=8 BWBENCH_MEM=16g
export BWBENCH_MACHINE=noise BWBENCH_SIZES=ecoinvent BWBENCH_MC_SIZES=ecoinvent BWBENCH_WRITE_SIZES=ecoinvent
export BWBENCH_SOLVERS=pypardiso BWBENCH_ROUNDS=1
scripts/box.sh scripts/asv.sh bw2calc run --bench just-discover '3.1.0^!'
sleep 60
python3 scripts/idle_energy.py idle.json
```

Then, inside one container (`scripts/box.sh bash inside.sh WORK ecoinvent 7`), each pair ran both
arms, `default` first in odd pairs and `direct` first in even ones:

```sh
lib=/src/.asv/env/bw2calc/a0dca4d2ad667da7826ee3fdf251c240/lib/libmkl_rt.so.3
bench="MultiScores.time_scores\('$size', 10, 'forward'\)"
run=(sh scripts/asv.sh bw2calc run --quick --show-stderr --bench "$bench" '3.1.0^!')
for ((rep=1; rep<=pairs; rep++)); do
    if ((rep % 2)); then arms=(default direct); else arms=(direct default); fi
    for arm in "${arms[@]}"; do
        unset PYPARDISO_MKL_RT
        if [[ $arm == direct ]]; then export PYPARDISO_MKL_RT="$lib"; fi
        export BWBENCH_ROUNDLOG="$work/$arm-$rep.jsonl"
        "${run[@]}"
    done
done
```

Each sample's energy above idle is its package energy minus the idle power times its elapsed time.
A pair's saving is the `default` sample's energy above idle minus the `direct` sample's.
`uv run pytest tests/test_findings.py` recomputes the paragraph's numbers from these files.
