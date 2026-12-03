#!/usr/bin/env bash
# Push the commit at HEAD to main, however far main has moved since this
# job checked it out.
#
#   scripts/push_latest.sh 'command that regenerates the change'
#
# Each attempt fetches the newest main and replays the commit onto it. The
# combined data is rebuilt and validated before it is pushed, so a change
# that merges cleanly as text but not as data never goes out. When the
# replay conflicts or the combined data does not validate, the job starts
# over from the newest main and runs the regenerate command, so the change
# is made again on top of everyone else's instead of being lost. A push
# that loses a race with another push is simply retried.
#
# Exits 0 once pushed (or when, on the newest main, there is nothing left
# to change), non-zero after the last attempt fails.
set -euo pipefail

REDO="${1:?usage: push_latest.sh 'command that regenerates the change'}"
ATTEMPTS="${PUSH_ATTEMPTS:-5}"
message="$(git log -1 --format=%B)"
data_paths=(data)

VALIDATE="${PUSH_VALIDATE:-python3 scripts/build.py >/dev/null && python3 scripts/validate.py}"

validate() {
  bash -c "$VALIDATE"
}

redo_on_latest() {
  echo "Regenerating the change on the newest main."
  git rebase --abort 2>/dev/null || true
  git reset --hard origin/main
  bash -c "$REDO"
  git add "${data_paths[@]}"
  if git diff --cached --quiet; then
    echo "Nothing left to change on the newest main."
    return 1
  fi
  git commit -q -m "$message"
}

for attempt in $(seq 1 "$ATTEMPTS"); do
  echo "::group::Push attempt ${attempt}/${ATTEMPTS}"
  git fetch -q origin main
  if git merge-base --is-ancestor origin/main HEAD; then
    : # already on top of the newest main
  elif ! git rebase -q origin/main; then
    echo "Replaying onto the newest main conflicted."
    if ! redo_on_latest; then echo "::endgroup::"; exit 0; fi
  fi
  if ! validate; then
    echo "The combined data does not validate."
    if ! redo_on_latest; then echo "::endgroup::"; exit 0; fi
    if ! validate; then
      echo "::endgroup::"
      echo "::error::The change does not validate even when made again on the newest main."
      exit 1
    fi
  fi
  if git push -q origin HEAD:main; then
    echo "Pushed $(git rev-parse --short HEAD) on top of the newest main."
    echo "::endgroup::"
    exit 0
  fi
  echo "main moved again while pushing; retrying."
  echo "::endgroup::"
  sleep $((attempt * 5))
done

echo "::error::Could not push after ${ATTEMPTS} attempts."
exit 1
