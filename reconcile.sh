#!/usr/bin/env bash
# Run in the disposable publisher checkout. Each attempt scans both feeds.
set -euo pipefail
for attempt in 1 2 3; do
  git fetch --no-tags origin main
  git switch --detach FETCH_HEAD
  base=$(git rev-parse HEAD)
  failed=false
  if ! python3 publish.py; then
    git restore docs/preview.json
    failed=true
  fi
  if ! MG_PUBLISH_PLUGINS=1 python3 plugins.py; then
    git restore docs/plugins.json
    failed=true
  fi
  git add docs/preview.json docs/plugins.json
  if ! git diff --cached --quiet; then
    git -c user.name=github-actions -c user.email=41898282+github-actions[bot]@users.noreply.github.com \
      commit -m "Refresh verified releases"
    if [[ "${REVIEW_FEEDS:-}" == 1 ]]; then
      # Keep one immutable proposed update per reviewed base. Never deploy the
      # generated working tree until it has passed review and landed on main.
      branch="feeds/verified-$base"
      if [[ -z "$(git ls-remote origin "refs/heads/$branch")" ]]; then
        git push origin "HEAD:refs/heads/$branch"
      fi
      echo "proposal=$branch" >> "$GITHUB_OUTPUT"
      git switch --detach "$base"
    elif ! git push origin HEAD:main; then
      remote=$(git ls-remote origin refs/heads/main | cut -f1)
      if [[ "$remote" == "$base" || "$attempt" == 3 ]]; then
        exit 1
      fi
      echo 'main changed during reconciliation. Retrying from its latest snapshot.'
      continue
    fi
  fi
  echo "failed=$failed" >> "$GITHUB_OUTPUT"
  exit 0
done
