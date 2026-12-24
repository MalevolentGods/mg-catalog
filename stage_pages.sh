#!/usr/bin/env bash
# Invoked from a fresh checkout of main. Use Git objects, never the working tree.
set -euo pipefail
site=${1:?expected an unused staging directory}
sha=$(git rev-parse --verify HEAD)
mkdir "$site"
git archive --format=tar "$sha:docs" | tar -xf - -C "$site"
# The Pages upload action follows symlinks. Do not let one escape the snapshot.
if [[ -n "$(find "$site" -type l -print -quit)" ]]; then
  echo '::error::Unexpected symlink in the committed Pages site'
  exit 1
fi
echo "sha=$sha" >> "$GITHUB_OUTPUT"
