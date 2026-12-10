# Repository maintenance

## Minis round 7 cloud build

- `.github/workflows/cloud-round7.yml` assembles 31 source parts from
  `cloud-round7-parts/manifest.json`, verifies each part and the full ZIP, and
  builds Minis 1.15.6 on `macos-26-intel` with minimum iOS 15.0.
- Upload source in 10 MiB parts, three parts per commit and push. Push the
  manifest and workflow only with the final part to trigger the build.
- The submitted archive already calls `tools/rebuild-vad-ios15.py` exactly once
  after the app build. Do not insert a duplicate VAD hook.
- Local validation covers hashes, ZIP CRC, source assertions and script syntax.
  Xcode app/engine compilation and package audits require the cloud runner;
  installation, launch and voice behavior require separate device checks.
- Root-level extracted source and unrelated historical deletions may be present
  locally; stage only round7 inputs, never all workspace changes for an upload.


This workspace is an APT source, not the SplitView tweak source. Do not compile,
install, rebuild or replace its debs as part of depiction work.

## Build and publish the website

- `bash scripts/update-repository.sh` requires `apt-ftparchive` and `xz`.
  GitHub Actions supplies these on Ubuntu and deploys `_site/` to Pages.
- The current device lacks `apt-ftparchive`; do not install tools or claim that
  a complete local APT index build passed when it has not.
- Generated indexes and `_site/` are ignored. Never commit them.
- Publishing is a normal push to `main`, only with user authorization.
  No forced push, package publication or deb rebuild is needed for depictions.

## Checks

- `bash -n scripts/update-repository.sh scripts/test-repository-metadata.sh`
- `bash scripts/test-repository-metadata.sh` tests the exact metadata transform
  used by publishing, synthetic cases and controls read from existing debs.
  It proves only the transform, not the complete apt-ftparchive/Pages pipeline.
- CI also parses the native depiction with `python3 -m json.tool`.
  Python is not installed on the current device. Its bootstrap `plutil` can
  parse JSON via a temporary plist key with `-type json -value`; direct
  `plutil -show` on a JSON file is not a supported JSON lint here.
- Record SHA-256 hashes before edits and compare all existing debs afterwards.
- The HTML page renders the same two tabs from `depiction.json`, using textContent
  rather than HTML injection. Keep native paragraph content plain text.
- Actual browser tab switching, appearance and native package-manager rendering
  require screen testing with user consent. File and JSON checks do not prove UI.

## SplitView assets and version claims

- Assets live under `depictions/com.zengniu.splitview/`: `icon.png`, `index.html`,
  `depiction.json`. The 87×87 icon was copied from the existing alpha64 package;
  the package itself was not altered.
- `scripts/update-repository.sh` replaces only Icon, Depiction, SileoDepiction and the repository-only Chinese Description on exact Package matches for com.zengniu.splitview, before index compression and Release hashing. Other fields must remain unchanged. For exact Package com.zengniu.splitview.compat, replace only Depiction and SileoDepiction with its own depictions/com.zengniu.splitview.compat/ URLs; never point it at the main package page. All other packages remain unchanged.
- The alpha58+ source changes supplied in this conversation have no associated
  build/install/device-validation records and cannot be assumed to match the
  source repository's same-version debs. Do not say existing alpha61/64 packages
  were never published: they are present in the live APT index.
  Alpha57 has build/install records but no confirmed load. Alpha65 in this round
  covers the Icon URL/version metadata and companion pages only; no new deb was
  built or published. Website publication is separate from package publication.
- Do not invent missing iterations or dates. The alpha42 upward-fullscreen
  experiment was disabled in favor of rebound; alpha46 SBS diagnostics were
  withdrawn after SIGTRAP. Do not describe either as a verified working feature.

## Minis round 6 cloud build

- `.github/workflows/cloud-round6.yml` assembles the 31 hash-checked source parts,
  applies the iOS 15 compatibility patches and builds on `macos-26-intel`.
- Source identity prechecks require real ripgrep. When it is absent, the workflow
  downloads the pinned official Intel macOS 14.1.1 archive, verifies its SHA-256
  and exports it through `GITHUB_PATH`; do not silently skip the runtime audit.
- Keep `CLOUD_MINIMUM_IOS=15.0`. The VAD v1.0.3 device binary actually requires
  iOS 15.6; `scripts/rebuild-round6-vad.py` rebuilds its arm64 slice from pinned
  C++ source after the app build and before thinning, staging or signing. Xcode
  dependency resolution alone does not materialize its binary artifact. Do not
  lower an existing binary's load-command minimum as a substitute for rebuilding it.
- The helper pins and verifies source, WebRTC and ONNX archives, audits every
  arm64 static object, public C exports, install name, rpaths and output minimum.
  Its JSON evidence and compiler log are included in the cloud logs artifact.
  Xcode strips Headers from embedded frameworks; compare the pinned source header
  with the unique resolver `ios-arm64` header, then audit and replace the embedded
  app binary. Do not require Headers in the embedded app or skip ABI checks.
- The device supports isolated cross-compilation with `--local-compiler` and a
  prepared resolved-artifact tree, but that does not prove Xcode or app runtime.
  Inspect actual cloud app/engine results and package audits before reporting
  success; installation, launch and voice behavior still need device checks.
- Diagnostics and extracted source stay under ignored `diagnostics/`; do not
  commit generated packages or modify the six existing repository debs.
- `scripts/configure-round6-cache.py` patches the assembled coordinator to keep
  SwiftPM and DerivedData in `.cloud-cache/`, outside the fresh isolated work.
  Never cache `cloud-output/work` or skip native verification, VAD rebuild or
  package audits. VAD/thinning/signing operate on product copies, not DerivedData.
- Actions restores Go/download caches and SwiftPM/DerivedData caches, keyed by
  Xcode/SDK/architecture/iOS minimum/dependency identity. Only successful builds
  save caches. The first run populates them; a later matching run measures reuse.
  Byte-identical prepared inputs restore mtimes from a content-hashed ledger.
  Native C/FFmpeg builds still run; their build workspace is not cached.
