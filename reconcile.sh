#!/usr/bin/env bash
# Only run in a disposable publisher checkout. Each retry starts a new scan.
set -euo pipefail

# Leave evidence even when a fatal Git error exits before the feed checks finish.
# Output values are Git SHAs, fixed status strings and the bounded attempt number.
finish() {
  local status=$?
  if (( status != 0 )); then failed=true; fi
  {
    echo "failed=$failed"
    echo "stage=$stage"
    echo "attempt=$attempt"
    echo "base=$base"
    echo "candidate=$candidate"
    echo "pushed=$pushed"
    echo "games=$games"
    echo "plugins=$plugins"
  } >> "$GITHUB_OUTPUT"
}
trap finish EXIT

for attempt in 1 2 3; do
  stage=fetch
  base='' candidate='' pushed=''
  games=unscanned plugins=unscanned failed=false
  git fetch --no-tags origin main
  git switch --detach FETCH_HEAD
  base=$(git rev-parse HEAD)
  stage=scan
  if python3 publish.py; then
    games=verified
  else
    games=retained
    git restore docs/preview.json
    failed=true
  fi
  if MG_PUBLISH_PLUGINS=1 python3 plugins.py; then
    plugins=verified
  else
    plugins=retained
    git restore docs/plugins.json
    failed=true
  fi
  stage=commit
  git add docs/preview.json docs/plugins.json
  if ! git diff --cached --quiet; then
    git -c user.name=github-actions -c user.email=41898282+github-actions[bot]@users.noreply.github.com \
      commit -m "Refresh verified releases"
    candidate=$(git rev-parse HEAD)
    stage=push
    if ! git push origin HEAD:main; then
      remote=$(git ls-remote origin refs/heads/main | cut -f1)
      if [[ -z "$remote" || "$remote" == "$base" || "$attempt" == 3 ]]; then
        exit 1
      fi
      echo 'main changed during reconciliation. Retrying from its latest snapshot.'
      continue
    fi
    pushed=$candidate
  fi
  stage=complete
  exit 0
done
