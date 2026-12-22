# MG Launcher developer catalog

[Download the latest preview](https://github.com/MalevolentGods/mg-catalog/releases) · [Signed catalog](https://malevolentgods.github.io/mg-catalog/preview.json)

The launcher and playtest games are unsigned previews. Check SHA256SUMS before opening a download. macOS or Windows may warn or block launch. Respect your device policies. Back up saves before switching versions.

## Publishing games

Register the numeric GitHub repository ID, display information and Windows executable in games.json. Add the product public key in PEM format as GAME-ID.pub. The corresponding Ed25519 key belongs only in the approved game packaging workflow. Pin this action to a reviewed commit. The macOS runner needs a published version tag, one macOS DMG or ZIP containing the named app, and one portable Windows x64 ZIP. This action never runs the games.

The action adds two inventory ZIPs and a signed mg-release.json. The catalog publisher validates both platforms before publishing. Drafts and releases without descriptors are skipped. Publish fixes with a new tag. The public catalog never needs a GitHub token on end users' devices.

## Verifying preview downloads

Download the Mac ZIP or the Windows setup executable, SHA256SUMS and SHA256SUMS.sig from the same release. Keep a trusted copy of [launcher.pub](launcher.pub) for future updates. Verify the checksum list with OpenSSL 3 or later.

```sh
openssl pkeyutl -verify -pubin -inkey launcher.pub -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
```

Compare the full SHA-256 value in the verified list with the output of `shasum -a 256 MG-Launcher-macOS-arm64.zip` or `Get-FileHash .\MG-Launcher-Windows-x64-Setup.exe -Algorithm SHA256`. Stop if verification fails. These signatures are separate from Apple Developer ID and Windows code signing.

## Updating MG Launcher

Preview 1 needs one manual upgrade. Quit the old launcher first. On Apple Silicon Macs, extract the ZIP and replace the original MG Launcher Preview.app. Keep its original name. On Windows 11 x64, run the per-user setup executable. Use the new shortcut instead of the portable Preview 1 executable. The library and preferences stay in the same location.

Starting with Preview 2, the app checks for a newer launcher at startup and every six hours. Select **Check for launcher updates** at any time. Read the release notes, then choose **Update and restart** or **Later**. The launcher verifies a signed release notice and the version-specific package signature before installing. If checks are unavailable, retry later. You can still use your library.

## Trying game updates

Choose a version in Discover. Aegean Cities requires **Enable prereleases**. Installing an earlier version lets you test **Update**. Select an older release to roll back. Updates and rollbacks download the selected package, so keep a network connection for those steps. Use **Play** from Library to launch installed games offline.

## Publishing VST3 plugins

The [signed plugin catalog](https://malevolentgods.github.io/mg-catalog/plugins.json) refreshes independently of games. Register the repository ID, display name and processor class ID in plugins.json and commit its public key as PRODUCT.pub. Give only the corresponding plugin repository its MG_VST3_SIGNING_KEY secret. Pin the vst3 action to a reviewed commit in a tag workflow after release creation. It adds two ZIPs, a license archive and a signed mg-plugin.json. Keep the original binaries, source releases and notices available. Never overwrite a published package. Fix it with a new release.

A maintainer reviews discovery, insert, audio, editor, preset and project recall evidence for the exact build. Submit one current record per host and package in host-results.json by reviewed change. Use the package digest from the signed descriptor. Leave raw DAW logs, paths and projects out. The following is a schema example only.

```json
{"id":"lattice","tag":"v0.2.0","target":"darwin-aarch64","archiveSha256":"<64 hex characters>","host":"OpenStudio","hostVersion":"<version>","os":"<version>","scope":"full","outcome":"pass","reference":"<review ID>","reviewer":"<maintainer>"}
```

Windows uses windows-x86_64 and Ableton Live. REAPER uses scope smoke. A missing result, fail or smoke check cannot enable automatic updates. Remove or replace an invalidated result and run reconciliation. Remove the release or its descriptor to withdraw a build.

Record a reproducible platform blocker in holds.json using the exact archive SHA-256 and a public explanation. The launcher blocks adoption, installation and restore of that package while the hold is in effect. Other platforms remain independent.
