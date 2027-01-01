# MG Launcher developer catalog

MG Catalog turns published GitHub releases into installable game and VST3 packages for MG Launcher. A GitHub Action in each product repository detects and packages the available platforms and signs a release descriptor. This repository verifies those releases and publishes separate signed [game](https://malevolentgods.github.io/mg-catalog/preview.json) and [plugin](https://malevolentgods.github.io/mg-catalog/plugins.json) catalogs.

## Verifying preview downloads

Get [MG Launcher releases](https://github.com/MalevolentGods/mg-launcher/releases) from the launcher repository. Download the Mac ZIP or Windows installer, `SHA256SUMS` and `SHA256SUMS.sig` from the same release. Verify the list with OpenSSL 3 and a trusted copy of [launcher.pub](launcher.pub), then compare the installer or ZIP digest with the signed list.

```sh
openssl pkeyutl -verify -pubin -inkey launcher.pub -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
shasum -a 256 MG-Launcher-macOS-arm64.zip
```

On Windows use `Get-FileHash .\MG-Launcher-Windows-x64-Setup.exe -Algorithm SHA256` for the file digest. The previews lack Apple notarization and a Windows publisher certificate.

MG Catalog hosts the signed update notices. Starting with Preview 5 the launcher reads `docs/launcher-v2.json` and downloads updates from mg-launcher. Previews 2 through 4 still read `docs/launcher.json` and accept downloads only from mg-catalog. Keep the two compatibility payloads for Previews 4 and 5 here so those installations can upgrade. Leave earlier releases intact.

## Register a product

1. Choose a lowercase product ID such as `heavy-ordnance` or `lattice`. Get the numeric repository ID with `gh api repos/OWNER/REPO --jq .id`.
2. Add an entry under that product ID in the appropriate registry. Both registries use `number` for the repository ID and include `name`, `genre` and `description`.
   - **Games** — In [games.json](games.json), also set `repo` to `OWNER/REPO` and, when shipping Windows builds, set `exe` to the Windows executable filename.
   - **VST3 plugins** — In [plugins.json](plugins.json), set `classId` to the processor class ID as 32 uppercase hexadecimal digits. The publisher expects the repository at `MalevolentGods/<id>-vst`.
3. Commit the product’s Ed25519 public key in PEM format as `<id>.pub` at the catalog root. Store the private PEM only in the product repository’s release workflow secrets. The examples use `MG_GAME_SIGNING_KEY` and `MG_VST3_SIGNING_KEY`.
4. Merge the registration. Replace `REVIEWED_SHA` below with the full commit SHA of a reviewed catalog revision that includes the product.
5. [Configure the notifier](#configure-the-notifier) in the product repository before its first release. Games and VST3 plugins use the same GitHub App.

## Release on one or both platforms

Use the packaging action at a reviewed revision that supports automatic detection. Upload Windows, macOS or both before packaging. For example, attach only `Example-Windows-x64.zip` for a Windows game or only `Example-mac-arm64.zip` for a Mac plugin. No platform setting is required. Reserve `mg-` for generated files and exclude `source` from original binary archive names.

Check the detected platforms in the job log. A missing file counts as an omitted platform, even if an upload failed. Ambiguous archives, invalid packages and releases with no matching files fail packaging. If a build arrives after the descriptor is signed, publish it under a new tag.

The launcher offers the latest compatible version independently on each OS. Registered products with no matching version stay visible in gray. The signed catalogs keep builds for both systems in `versions`, with other releases in `platformVersions`. Plugin registrations without any release for both systems go in `additionalPlugins`. Preview 5 and earlier ignore these new fields. Update the catalog publisher and launcher before adopting the new actions in product workflows.

## Publish a prerelease

MG Launcher supports prereleases for both games and VST3 plugins. Follow the same packaging steps below as for a stable release. Publish a public, non-draft GitHub release and either mark it as a prerelease or use a tag with a prerelease suffix such as `v1.2.0-beta.1`. Either signal marks the build as a prerelease in the catalog.

Users opt in separately for each game or plugin. Select **Include prereleases** in MG Launcher, or **Enable prereleases** if only prereleases are available, then choose a version to install. Automatic plugin updates only select stable builds, so users must choose VST3 prereleases manually even after a full host review.

## Publish a game

Create a public GitHub release for a tag such as `v1.2.0` or `v1.2.0-beta.1`. Attach exactly one original asset per platform you are shipping. Use the registered `name` for `<Name>` and avoid symlinks in the game files.

| Platform | Asset pattern | Required layout |
| --- | --- | --- |
| Apple Silicon | `*macOS*.dmg` or `*macOS*.zip` | `<Name>.app/Contents/MacOS/<Name>` at the image or archive root |
| Windows x64 | `*Windows*x64*.zip` | Portable game with the registered `exe` at the archive root |

In the product’s tag workflow, grant the packaging job `contents: write` and run this step on macOS after all intended uploads finish.

```yaml
- name: Package game for MG Launcher
  uses: MalevolentGods/mg-catalog@REVIEWED_SHA
  with:
    signing-key: ${{ secrets.MG_GAME_SIGNING_KEY }}
    token: ${{ github.token }}
```

For games that sign before publication, set `draft-only: "true"` under `with` and run the action on the release tag after uploading all intended archives. This mode requires a draft and leaves it unpublished. By default the action skips drafts. The catalog only lists the release after publication.

Confirm the release now includes one inventory ZIP per detected platform and the signed `mg-release.json` descriptor.

## Publish a VST3 plugin

Include a root `LICENSE` in the tagged source. Publish a public release such as `v1.2.0` and attach one binary archive per platform you are shipping. Use filenames such as `Lattice-mac-arm64.zip` and `Lattice-windows-x64.zip`. The Mac archive can also end in `arm64.tar.gz`. Reserve the `mg-` prefix for generated assets and keep `source` out of binary archive names.

Place the bundle at the archive root, using the registered name exactly.

- **Apple Silicon** — `<Name>.vst3/Contents/MacOS/<Name>`
- **Windows x64** — `<Name>.vst3/Contents/x86_64-win/<Name>.vst3`

In the product’s tag workflow, grant the packaging job `contents: write` and run this step after all intended uploads finish.

```yaml
- name: Package VST3 for MG Launcher
  uses: MalevolentGods/mg-catalog/vst3@REVIEWED_SHA
  with:
    signing-key: ${{ secrets.MG_VST3_SIGNING_KEY }}
    token: ${{ github.token }}
```

Confirm the release includes one package ZIP per detected platform, `mg-vst3-notices.zip` and the signed `mg-plugin.json` descriptor. Keep the original binaries, source releases and notices available.

### Review host compatibility

For full VST3 reviews, choose OpenStudio, Ableton Live or both independently on each platform. For example, one maintainer uses OpenStudio on macOS (`darwin-aarch64`) and Ableton Live on Windows (`windows-x86_64`).

For each exact package, have a maintainer review discovery, insertion, audio, editor behavior, presets and project recall. Submit one current record per host and package to [host-results.json](host-results.json) through a reviewed change. Copy `archiveSha256` from the signed descriptor. Keep raw logs, local paths and projects private.

```json
{
  "id": "lattice",
  "tag": "v1.2.0",
  "target": "darwin-aarch64",
  "archiveSha256": "<64 hex characters>",
  "host": "OpenStudio",
  "hostVersion": "<version>",
  "os": "<version>",
  "scope": "full",
  "outcome": "pass",
  "reference": "<review ID>",
  "reviewer": "<maintainer>"
}
```

Record REAPER checks as `smoke`. Missing results, failures and smoke checks cannot enable automatic updates.

For a reproducible blocker, add the affected archive SHA-256 and a public explanation to [holds.json](holds.json). This blocks adoption, installation and restore for that package only.

## Notify the catalog after a release

Add a separate job after packaging or recovery. Grant it `contents: read` and `actions: write` in the product repository. Call `MalevolentGods/mg-catalog/notify@REVIEWED_SHA` with the release `tag`. For releases published by hand, use the published event, after packaging if needed. GitHub can suppress release events created with the workflow token, so automated publishers call the action directly too.

The action skips drafts and checks the signed descriptor and uploaded assets. It dispatches the product’s `notify-catalog.yml` on main. That workflow checks the release again and runs the pinned action in `publish` mode. A short-lived app token requests reconciliation on catalog main. The catalog independently scans every registered release. Overlapping requests can share a scan.

### Configure the notifier

Reuse the existing **MG Catalog Notifier** GitHub App. Keep it installed only on `MalevolentGods/mg-catalog` with Actions write access. Adding a product requires no new installation, webhook or Contents write permission.

1. Get the **Client ID** from the [app settings](https://github.com/organizations/MalevolentGods/settings/apps/mg-catalog-notifier). The numeric App ID and installation ID are different values. Obtain the shared private key PEM from secure storage or ask the app administrator to configure the secret.
2. In the **product repository**, open **Settings → Environments** and create or select `catalog-notify`. Under **Deployment branches and tags**, choose **Selected branches and tags**. Allow only the branch `main` and no tags. Save this restriction before adding credentials.
3. Use the GitHub CLI to configure the product’s `catalog-notify` environment. Sign in with `gh auth login` if needed. Replace `OWNER/REPO` with the **product repository** and `YOUR_CLIENT_ID` with the Client ID from step 1. Adjust the path if you saved the shared PEM elsewhere.

   ```sh
   repo='OWNER/REPO'
   client_id='YOUR_CLIENT_ID'
   pem="$HOME/.mg-signing/mg-catalog-notifier.pem"

   gh variable set MG_CATALOG_CLIENT_ID --repo "$repo" --env catalog-notify --body "$client_id"
   gh secret set MG_CATALOG_PRIVATE_KEY --repo "$repo" --env catalog-notify < "$pem"
   gh secret list --repo "$repo" --env catalog-notify
   ```

   The `< "$pem"` redirect reads the complete file, preserving the BEGIN and END lines and the line breaks between them. Use the original shared app PEM without Base64 encoding or replacing newlines with literal `\n`. Keep it outside the repository. The game, plugin and catalog signing keys are separate.

   Confirm that `MG_CATALOG_PRIVATE_KEY` appears in the list. This checks that the secret exists. Step 5 tests authentication. If the workflow reports `Invalid key type`, check that the file is the shared **MG Catalog Notifier** private key, repeat the `gh secret set` command and rerun **Notify catalog**.

4. Protect workflow changes on `main`. In `.github/workflows/notify-catalog.yml`, use `environment: catalog-notify` only on the job dispatched on `main`. Pass `client-id: ${{ vars.MG_CATALOG_CLIENT_ID }}` and `private-key: ${{ secrets.MG_CATALOG_PRIVATE_KEY }}` to the pinned [notification action](notify/action.yml) with `mode: publish`. This job must never check out product code or run release artifacts.
5. Once the workflow is on `main` and a signed release is public, open **Actions → Notify catalog → Run workflow** in the product repository. Select `main` and enter the exact published tag. Confirm the job succeeds and `mg-catalog-notifier[bot]` starts a [catalog run](https://github.com/MalevolentGods/mg-catalog/actions/workflows/catalog.yml). [Verify publication](#verify-publication) in the live feed. This test reuses the existing release.

Rotate the shared app key by replacing it in every environment, testing both owners and revoking the previous key. Revoke a compromised key immediately. To pause delivery, disable the local notification workflows and reconcile manually until service resumes.

## Verify publication

The [Reconcile preview releases workflow](.github/workflows/catalog.yml) also runs on a schedule at 17 minutes past the hour. GitHub can delay scheduled runs. If dispatch fails, rerun only the failed notification job or run Notify catalog on main with the existing tag. A successful dispatch means GitHub accepted the request. Check the reconciliation and Pages deployment, then verify the live signed feed contains the release and expected platforms. If needed, run reconciliation manually from GitHub Actions in this repository. One catalog can publish even if the other fails.

If a release is missing, check that it is public, out of draft and has the expected signed descriptor. Publish fixes under a new tag. Never overwrite a published package.

### Read the Actions results

Publication and Pages deployment run as separate jobs in the same serialized workflow. Only the publisher can push or sign. It reports the final attempt's base, any confirmed push, and the signed sequences and changes for each catalog. A discovered change on a rejected commit has **not** reached main. An unchanged scan creates no commit and keeps both sequences.

After publication succeeds or fails on main, the deployment job checks out main again. It stages only committed files under `docs/` from the recorded SHA, including launcher notices. The event SHA, the bot's push and the deployed SHA can differ. Cancelled runs and other refs skip deployment. A reporting error produces a warning and cannot turn a failed publication or deployment into a success.

| Observation | Next step |
| --- | --- |
| The game feed is retained while a new VST3 build publishes. | The run fails, but Pages can serve the new plugin and the previous game feed. Inspect game verification and signing. The next successful scan picks up the missed changes automatically. |
| Both scans fail or a push is rejected. | A committed launcher notice can still deploy. Check the scan logs or main rules. A competing update causes a rescan from main, with three attempts total. After exhaustion, rerun on main. Never force push. |
| A push succeeds but the Pages upload, visibility check or deployment fails. | Keep the verified commit. Check the failed step and Pages permissions. Retry the deployment from current main. Each attempt uses its own artifact name. |
| The summary is missing. | Inspect the publisher push and Pages step results before announcing a release. Check the live files against the deployed SHA. Do not republish assets just to regenerate a summary. |

For an authorized rollout, record the run URL, confirmed push or no change, deployed SHA, both signed sequences and public URLs. Compare each response byte for byte with `git show <deployed-sha>:docs/<filename>` after fetching the commit. Verify the feed signatures with `catalog.pub` and the launcher notices with `launcher.pub`. Recheck mismatches after Pages propagation and check for a newer deployment before claiming success.

| File | Signed kind |
| --- | --- |
| [preview.json](https://malevolentgods.github.io/mg-catalog/preview.json) | `mg.preview.catalog.v1` |
| [plugins.json](https://malevolentgods.github.io/mg-catalog/plugins.json) | `mg.preview.plugins.v1` |
| [launcher.json](https://malevolentgods.github.io/mg-catalog/launcher.json) | `mg.launcher.preview.v1` |
| [launcher-v2.json](https://malevolentgods.github.io/mg-catalog/launcher-v2.json) | `mg.launcher.preview.v1` |

**Rollback.** Revert the faulty source or registry change, keeping the newest verified feeds as the starting point. Let the publisher sign changed content at higher sequences. Never copy an older signed sequence over a newer one. Keep compatibility holds and host reviews tied to the exact archive digest.

## Optional services and registration review

Review registration changes with a maintainer. Confirm the repository owner and numeric ID, verify the product signing key with its owner, and record the review reference. Review external origins separately before enabling or changing them. Routine verified releases stay automatic.

Only `games.json` can select a game's optional `connect` origin. Use a canonical lowercase DNS origin such as `wss://connect.example.org`. Credentials, IP addresses, explicit ports, paths (including a trailing slash), query strings and fragments are invalid. The publisher warns and omits an invalid field while retaining the game. It still checks repository identity, signatures and packages. Packaging, publication and deployment never probe the service.

### Dan's Grove review

The current registration stays in place during review. The [launcher contract](https://github.com/MalevolentGods/mg-launcher/blob/eb159e4b2a247b89305ed560b788fbb22c4ccfb7/docs/connect.md) requires a compatible launcher and an installed Dan's Grove build at least `v0.6.0-alpha.3`. Preserve prerelease opt-in. Confirm the published launcher version and record the remaining evidence before announcing availability.

| Review item | Evidence or outstanding check |
| --- | --- |
| Origin and operator | [Registration PR #4](https://github.com/MalevolentGods/mg-catalog/pull/4) records `wss://mg.distributed-authoring-nexus.com`. Confirm the accountable operator and domain control. |
| Account data | The reviewed service design stores email addresses and salted password hashes. The launcher keeps its session in memory. Confirm the deployed configuration and email provider handling with the operator. |
| Retention and deletion | Account and backup retention periods and the deletion contact are unconfirmed. Record them with the review. |
| TLS and email | Obtain dated evidence of a trusted certificate, the expected host without redirects, registration email delivery and password reset with a test mailbox. Live checks remain unconfirmed. |
| Account flow | Record sign-in, sign-out, revocation, expiry and a game-scoped host grant. Keep credentials, grants, personal data and raw logs out of the review. Live checks remain unconfirmed. |

Coordinate the following checks with the launcher maintainer on macOS and Windows. Record OS, launcher and game versions, reachability and results. Mark untested cases explicitly.

- Check that an older game build hides online controls. On a compatible build, Play clears both Connect variables, Join passes only the origin, and Host requires sign-in and a scoped grant.
- Block Connect while leaving distribution available. Without an account, discover, download, install, update, repair, play and remove a game. With the network off, start an installed game with the launcher closed.
- To withdraw a service, remove only its registry field and publish a higher-sequence signed feed. Rehearse this with a controlled feed. After refresh, confirm that online controls disappear and Play still works. Offline clients can keep the older metadata until they refresh.

## Local publisher checks

Run `python3 -m unittest discover -v`, `bash -n reconcile.sh`, `bash -n stage_pages.sh`, `git diff --check` and, when available, `actionlint .github/workflows/catalog.yml`. Check each registry with `python3 -m json.tool games.json > /dev/null` and the equivalent command for `plugins.json`.

The tests use synthetic packages, disposable signing keys and a local bare Git remote. Never run `reconcile.sh` directly in a development checkout. It switches revisions and can push to main.
