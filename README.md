# MG Launcher developer catalog

[Download the latest preview](https://github.com/MalevolentGods/mg-catalog/releases) · [Signed catalog](https://malevolentgods.github.io/mg-catalog/preview.json)

The launcher and playtest games are unsigned previews. Check SHA256SUMS before opening a download. macOS or Windows may warn or block launch. Respect your device policies. Back up saves before switching versions.

## Publishing games

Register the numeric GitHub repository ID, display information and Windows executable in games.json. Add the product public key in PEM format as GAME-ID.pub. The corresponding Ed25519 key belongs only in the approved game packaging workflow. Pin this action to a reviewed commit. The macOS runner needs a published version tag, one macOS DMG or ZIP containing the named app, and one portable Windows x64 ZIP. This action never runs the games.

The action adds two inventory ZIPs and a signed mg-release.json. The catalog publisher validates both platforms before publishing. Drafts and releases without descriptors are skipped. Publish fixes with a new tag. The public catalog never needs a GitHub token on end users' devices.
