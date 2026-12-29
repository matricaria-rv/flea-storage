# Verification

## Automated checks

The initial public package passes 29 Python tests covering the existing storage
logic and the new install/update/uninstall lifecycle. Cases include mounted-first
sorting, reserved blocks, unknown usage, plugin read-only behavior, preference
preservation, paths containing spaces, invalid checksums, failed plugin updates,
default-integration rollback, nested XDG environments, and protection of externally
edited files and unowned installation prefixes.

`scripts/audit-release.py` checks the source allowlist, patch and notice checksums,
release/plugin version agreement, unwanted binary/profile files, and likely
private paths or credentials. The source release is built by `git archive`, so
untracked build products and installed profiles cannot enter the archive.

The CI workflow runs these checks on Python 3.12 and checks patch application to
the pinned upstream tag. It does not substitute a fake CLI for a native GUI test:
the lifecycle fixture and native smoke test are deliberately distinct.

## Source and notices

The public upstream v0.4.3 tag was resolved to
`fd5fa19719ee54bdc5fa8e4d07d4764d7274e142`. Flea's MIT copyright (2026 GM)
and generated dependency notices are retained verbatim and checksummed.
The clean-source preparation path was tested against that exact commit.

## Native smoke test

Installation was exercised with actual locally compiled, patched Flea 0.4.3
executables in a separate XDG profile and an installation path containing spaces.
The installed launcher started the native GPUI window. A demo-only plugin copy
supplied the synthetic inventory from `docs/demo-inventory.json`; real Home,
Trash, network, and device rows were disabled for the public screenshots.
The screenshot files contain no embedded metadata. The developer's live
installation and default application settings were not changed by these checks.

GitHub Actions passed the automated checks and pinned-source patch preparation.
The additional full optimized build was stopped at the maintainer's request;
completion of that build and a native lifecycle test with its output are not
claimed for v0.1.0. The native smoke test above used the existing development
build. The published release contains source and patches only.

## v0.1.1 local checks

- 34 Python tests passed, including USB flash/HDD/SSD classification, string-valued
  flags, misleading rotational flags, optional udev fallback, privacy filtering,
  connector artwork, vertical fill, separate device-name fields, and lifecycle checks.
- Four Rust/GPUI Storage tests passed. The layout regression draws the real adapter
  at widths of 220, 600 and 1000 logical pixels, scale factors of 1, 1.5 and 2, and
  English/Ukrainian labels: all 18 combinations keep text inside equal-height cards.
  Existing fixed-header scrolling and mounted-partition navigation tests still pass.
- The connected removable USB device that reported rotational media was correctly
  identified as USB Flash. No serial numbers or real device inventory were published.
- The final adapter patch applies to a fresh clone of the exact supported Flea
  commit. The original eight integration hook lines are unchanged.
- A native development build completed with the locked dependency graph. Its
  source files were checked against the freshly prepared patch before generating
  binary checksums. The real isolated installation upgraded from 0.1.0 to 0.1.1,
  retained plugin preferences, regenerated Storage pages, and started successfully
  through the installed launcher and native IPC. An ordinary local folder also
  opened successfully. No fake CLI was used for this upgrade check.
- The README overview was recaptured from the native 0.1.1 window on an isolated
  workspace, using only the synthetic HDD, NVMe SSD and USB flash inventory.
  The inspected PNG has no embedded metadata or personal window content.
