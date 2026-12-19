#!/usr/bin/env bash
# Commit results/ to the local `results` branch, the data the site is built from. Pushes nothing.
#
# The branch grows from the local branch (fast-forwarded to origin/results when that is
# ahead), else from origin/results, else starts empty, so results from several machines or
# clones end up in one history. Files are added and updated, never deleted: another
# machine's folders stay. A result file keeps the cells an earlier run timed and this one
# did not, such as another size (scripts/merge_results.py). Result files do not record
# BWBENCH_THREADS, BWBENCH_ROUNDS, BWBENCH_CPUS or BWBENCH_MEM: don't commit runs made with
# values other than the defaults. Only asv's JSON, the lock files, pip freezes and the
# bwbench-run records are copied, and no symlinks. The RO-Crate is
# written again over the merged branch.
# It refuses a result file that is new, or changed after the merge, without an environment
# fingerprint (scripts/fingerprints.py), a run that timed no case (scripts/merge_results.py),
# energy results (track_energy_, which stay local), and
# results that name this host, because they
# become public once pushed: asv.sh's
# default (box-<slot>) never does, but a BWBENCH_MACHINE set by hand or results from before
# that default can. Other names to refuse (an ssh alias, say) go in BWBENCH_PRIVATE_NAMES,
# separated by spaces.
#
# When the local branch and origin/results have diverged (results pushed from another clone),
# it stops. A restore pushed there must win: rebuild the local branch from origin/results.
# Otherwise --replay puts the local branch's files onto origin/results, merged like a new run
# so origin's cells stay, commits this run on top, and moves the local branch there.
set -euo pipefail

replay=
case "${1-}" in
--replay) replay=1 ;;
"") ;;
*)
  echo "usage: results-commit.sh [--replay]" >&2
  exit 2
  ;;
esac

[ -d results ] || {
  echo "results-commit: no results/ to commit" >&2
  exit 1
}
command -v rsync >/dev/null || {
  echo "results-commit: needs rsync" >&2
  exit 1
}
nothing_new() {
  echo "results-commit: nothing new"
  # A replay that adds nothing: origin/results already holds every local cell.
  if [ -n "$replay" ]; then git branch -f results origin/results; fi
  exit 0
}
usage=$(git worktree add -h 2>&1 || true) # -h exits non-zero
grep -q -- --orphan <<<"$usage" || {
  echo "results-commit: needs git 2.42 or later" >&2
  exit 1
}

kept=(--include '*.json' --include '*.toml' --include '*.txt') # the files that get published

# Names of 4 characters or more, without generic ones a container may report.
names=$({
  hostname -s
  hostname -f 2>/dev/null || true
  tr ' ' '\n' <<<"${BWBENCH_PRIVATE_NAMES:-}"
} | grep -E '.{4,}' | grep -vixE 'localhost(\.localdomain)?' | sort -u || true)
if [ -n "$names" ]; then
  leaked=$(
    grep -rlaiF "${kept[@]}" -f <(echo "$names") results || true
    while read -r name; do find results -iname "*$name*"; done <<<"$names"
  )
  if [ -n "$leaked" ]; then
    echo "results-commit: these name this host; rerun with BWBENCH_MACHINE set to a neutral label:" >&2
    echo "$leaked" | sort -u >&2
    exit 1
  fi
fi

# The login name in a user folder (the ratio files' rule, ratios.USER_FOLDER, for this user).
me=$(id -un)
if [ ${#me} -ge 3 ]; then
  leaked=$(grep -rlaE "${kept[@]}" "(/home/|/Users/|[A-Za-z]:[\\/]+Users[\\/]+)$me" results || true)
  if [ -n "$leaked" ]; then
    echo "results-commit: these name a user folder of $me; replace it with ~:" >&2
    echo "$leaked" | sort -u >&2
    exit 1
  fi
fi

# Energy stays local (docs/decisions/0008-energy-stays-local.md): asv.sh writes it under
# .asv/energy/, so a track_energy_ value here was copied or written by hand.
leaked=$(grep -rlaF "${kept[@]}" track_energy_ results || true)
if [ -n "$leaked" ]; then
  echo "results-commit: these hold track_energy_ results, which stay under .asv/energy/:" >&2
  echo "$leaked" | sort -u >&2
  exit 1
fi

git worktree prune
# A run killed with SIGKILL skips the trap and leaves its worktree holding the branch. It is not
# removed here: a run still going owns one just like it.
stale=$(git worktree list --porcelain | awk '/^worktree /{p=substr($0,10)} $0=="branch refs/heads/results" && p~/\/results-branch$/{print p}')
if [ -n "$stale" ]; then
  echo "results-commit: a worktree at $stale holds the results branch. If no other results-commit is running, remove it with: git worktree remove --force $stale" >&2
  exit 1
fi

# A fresh folder outside the repo: code in the box can write to .asv/, and could plant a
# symlink there.
tree=$(mktemp -d)/results-branch
trap 'git worktree remove --force "$tree" 2>/dev/null; rm -rf "$(dirname "$tree")"' EXIT
if git rev-parse -q --verify refs/heads/results >/dev/null; then
  git worktree add -q "$tree" results
  if git rev-parse -q --verify refs/remotes/origin/results >/dev/null &&
    ! git -C "$tree" merge -q --ff-only origin/results 2>/dev/null; then
    if [ -z "$replay" ]; then
      echo "results-commit: the local results branch and origin/results have diverged. Read git log results..origin/results: rebuild the local results branch from origin/results if that is a restore, else rerun with --replay" >&2
      exit 1
    fi
    git worktree remove --force "$tree"
    git worktree add -q --detach "$tree" origin/results
    git -C "$tree" checkout -q results -- . ':!ro-crate-metadata.json'
  else
    replay=
  fi
elif git rev-parse -q --verify refs/remotes/origin/results >/dev/null; then
  git worktree add -q -b results "$tree" origin/results
else
  git worktree add -q --orphan -b results "$tree"
fi

# The RO-Crate is written again below, over every clone's results.
rsync -r -t --checksum --no-links --include '*/' --exclude /ro-crate-metadata.json "${kept[@]}" --exclude '*' results/ "$tree/"
git -C "$tree" add -A
if git -C "$tree" diff --cached --quiet; then
  nothing_new
fi
here=$(cd "$(dirname "$0")" && pwd)
uv run --quiet --frozen --project "$here/.." python "$here/merge_results.py" "$tree"
git -C "$tree" add -A
# The merge can rebuild the committed files exactly; a new crate alone is nothing new.
if git -C "$tree" diff --cached --quiet -- . ':!ro-crate-metadata.json'; then
  nothing_new
fi
# A result the merge leaves different from the branch must say what machine and environment
# timed it (scripts/fingerprints.py). After the merge, so an old local file whose cells the
# branch already holds does not block the commit.
uv run --quiet --frozen --project "$here/.." python "$here/fingerprints.py" check "$tree" || exit 1
uv run --quiet --frozen --project "$here/.." python "$here/run_crate.py" "$tree"
git -C "$tree" add -A
git -C "$tree" diff --cached --stat | tail -1
# --no-verify: the repo's hooks lint code, and this branch holds data only (no hook config).
git -C "$tree" commit -q --no-verify -m "results: $(date -u +%F) from $(git rev-parse --short HEAD)${replay:+ (replayed onto origin/results)}"
if [ -n "$replay" ]; then git branch -f results "$(git -C "$tree" rev-parse HEAD)"; fi
echo "Committed to the local results branch. To publish: git push origin results && gh workflow run site.yml"
