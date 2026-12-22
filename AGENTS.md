# Repository Guidelines

## Project Structure

This repository packages game and VST3 releases and publishes signed catalogs for MG Launcher.

- The root `action.yml` runs `product.py` for games. `package.py` provides packaging and signing helpers. `publish.py` verifies releases and updates the game catalog.
- `vst3/action.yml` runs `plugins.py`, which also handles plugin catalog publication.
- Edit the root `games.json` and `plugins.json` registries to register products. Keep each PEM public key beside them as `<product-id>.pub`. The signed plugin catalog in `docs/plugins.json` is a separate publication output.
- `.github/workflows/catalog.yml` refreshes the catalogs and deploys `docs/` to GitHub Pages.

## Local Development and Testing

Run these commands from the repository root with Python 3. No build step or signing credentials are needed for local tests.

- `python3 -m unittest discover -v` runs the full suite.
- `python3 -m unittest -v test_plugins.Packaging` runs plugin packaging checks.
- `python3 -m json.tool games.json > /dev/null` checks JSON syntax. Substitute any changed registry or review file.

Follow `test_plugins.py` when adding tests. Use `test_*.py` modules and `test_*` methods on `unittest.TestCase`. Build synthetic archives in temporary directories. Cover both valid packages and rejection cases such as altered bytes or paths escaping the archive root.

## Style and Naming

Use four spaces for Python indentation, `snake_case` for functions and variables, and uppercase constants. Preserve existing JSON field names such as `classId` and `archiveSha256`. Use lowercase product IDs with hyphens between words, as in `heavy-ordnance.pub`.

## Commits and Pull Requests

Use short imperative subjects. Recent commits use `feat:` and `fix:` prefixes, while catalog refreshes use plain summaries. In pull requests, identify affected products, tags and platforms, report test results, and link relevant issues or review evidence.

## Release Safety

Keep private keys in workflow secrets. Publish fixes under new tags. Never overwrite published packages. For host reviews, use the exact signed archive digest in `host-results.json` and omit raw logs and local paths. Record reproducible blockers in `holds.json` under the affected archive digest with a public explanation.
