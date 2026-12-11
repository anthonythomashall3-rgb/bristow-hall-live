#!/usr/bin/env bash
# 1287 (10 Dec 2026; Anthony: "ensure that an issue like this never happens again"). THE LIVE TOOLS' COMMIT ALWAYS REACHES MAIN.
# On 10 December a run of update.yml committed the stress map's page while the live tools were building the new State claims; the
# live tools' "git pull --rebase" met a conflict in that page, was left half done, and every later try failed on it ("unmerged
# files"). The step then read the half-done rebase as pushed, the new claims never reached main, and the State chronology, the
# stress map and the data page were held for 42 minutes (4:21 to 5:03 PM ET) until a second live-tools run.
# Now: the run's commits are put on top of main; where main changed the same lines, this run's lines win (it has just rebuilt those
# files whole from the newest data). If that still cannot be done (a file deleted on one side, say), main is taken as it stands and
# every file this run changed is laid over it whole. A rebase is never left half done, and "pushed" is said only after a push.
#     bash ops/push_own_files.sh [branch]        exit 0 = this run's commits are on the branch; prints sha=<commit>
# No AI.
set -u
BR="${1:-main}"; TRIES="${PUSH_TRIES:-6}"; WAIT="${PUSH_WAIT:-20}"
PREV=$(git rev-parse "origin/$BR") || exit 1
for i in $(seq 1 "$TRIES"); do
  OURS=$(git rev-parse HEAD)
  if ! git fetch -q origin "$BR"; then sleep "$WAIT"; continue; fi
  if ! git rebase -q -X theirs "origin/$BR" >/dev/null 2>&1; then
    git rebase --abort >/dev/null 2>&1 || true
    echo "try $i: the rebase on $BR met a conflict it could not settle: $BR taken as it stands, this run's files laid over it"
    MSG=$(git log -1 --format=%B "$OURS")
    git reset -q --hard "origin/$BR"
    git diff --name-only -z --diff-filter=d "$PREV" "$OURS" | xargs -0 -r git checkout -q "$OURS" --
    git diff --name-only -z --diff-filter=D "$PREV" "$OURS" | xargs -0 -r git rm -q --ignore-unmatch --
    git diff --cached --quiet || git commit -q -m "$MSG"
  fi
  if [ -d "$(git rev-parse --git-path rebase-merge)" ] || [ -d "$(git rev-parse --git-path rebase-apply)" ]; then git rebase --abort >/dev/null 2>&1 || true; fi
  PREV=$(git rev-parse "origin/$BR")
  if [ "$(git rev-parse HEAD)" = "$PREV" ]; then echo "nothing of this run's is left to push ($BR already has it)"; echo "sha=$PREV"; exit 0; fi
  if git push -q origin "HEAD:$BR"; then echo "pushed on try $i"; echo "sha=$(git rev-parse HEAD)"; exit 0; fi
  sleep "$WAIT"
done
echo "not pushed after $TRIES tries"; exit 1
