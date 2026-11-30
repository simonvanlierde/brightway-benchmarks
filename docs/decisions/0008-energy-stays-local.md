# 0008. Energy results stay local

- Status: accepted
- Date: 2026-11-28

## Context

Under `BWBENCH_ENERGY=1` each case gets a `track_energy_NAME` value: the CPU package's joules over
one call, read from the Intel RAPL counter, idle draw included. asv.sh writes these results under
`.asv/energy/`, and the site exports only `time` and `peakmemory` cases. The question is whether
they should go into the published `results` history and on the site.

What the measurement can carry:

- RAPL counts in units of 61 µJ on Haswell and later and updates about once a millisecond, with
  jitter and no timestamp. Against a wall meter it tracks well over seconds (correlation 0.99,
  Khan et al. 2018), but a call of a few milliseconds reads one tick or none.
- The counter covers the whole package: every core, every process and the idle draw. A
  `track_energy_` value is one call, gross, with no spread. asv keeps one number per case and
  computes no interval for a `track_` value.
- Package power depends on temperature, and since the 2020 microcode for CVE-2020-8695 Intel CPUs
  may filter the reported energy. A value only compares with another taken under the same quiet
  gate in one session, on the same CPU and microcode.
- Energy-experiment practice (Cruz 2021) asks for a warm-up, about 30 repetitions in random
  order, rest between runs, a logged temperature, and a test on the difference. One call per
  case meets none of it.

We weighed three options:

- Publish every `track_energy_` value beside time. The site's history and its change detection
  compare commits across months of sessions, which is exactly what these values do not support:
  noise would show as regressions.
- Publish a filtered subset: cases of a second or longer, from a pinned benchmark machine under
  the quiet gate, idle-subtracted, with the CPU model, microcode and method recorded. This needs
  repeated samples first, a new measure in the data contract, and a way to show that points from
  different sessions do not compare. That is a project, not a filter.
- Keep energy local, and publish an energy finding only as a dated story or finding with its own
  method, when a question needs one.

Privacy does not decide it. PLATYPUS (Lipp et al. 2021) needed sub-millisecond readings and
hours of aligned traces over secret data; one aggregate per benchmark of public code on seeded
synthetic data leaks nothing. The risk is on the machine instead: the counter is root-only since
the CVE-2020-8694 kernel fix, and an energy run needs it readable.

## Decision

Energy results stay local, under `.asv/energy/`. They never go into the `results` branch or on
the site. `scripts/results-commit.sh` refuses any published file that holds a `track_energy_`
value. An energy claim on the site comes from repeated round-log samples (`energy_summary.py`,
idle-subtracted) in a story or finding that states the machine's CPU, the method and the spread.

## Consequences

The published history keeps one meaning: time and peak memory, comparable across sessions on a
fingerprinted machine. Energy work stays possible locally with `asv show` and `asv compare`.
Publishing energy later needs a new record that settles repetition, idle subtraction, the CPU
and microcode in the fingerprint, and how the site keeps sessions apart. Grant read access to
`energy_uj` to the benchmark user only, not to every user, since that undoes the kernel fix.

## Sources

- Intel, [RAPL Energy Reporting advisory (INTEL-SA-00389)](https://www.intel.com/content/www/us/en/security-center/advisory/intel-sa-00389.html)
- Khan et al., [RAPL in Action](https://doi.org/10.1145/3177754), ACM TOMPECS 3(2), 2018
- Hackenberg et al., [An Energy Efficiency Feature Survey of the Intel Haswell Processor](https://doi.org/10.1109/IPDPSW.2015.70), IPDPSW 2015
- Lipp et al., [PLATYPUS: Software-based Power Side-Channel Attacks on x86](https://misc0110.net/web/files/platypus.pdf), IEEE S&P 2021
- Cruz, [Green Software Engineering Done Right](https://luiscruz.github.io/2021/10/10/scientific-guide.html), 2021
