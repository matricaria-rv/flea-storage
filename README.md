# Flea Storage

An **independent, unofficial extension** for [Flea](https://github.com/thisisgm/flea),
the file manager created by **GM (`thisisgm`) and contributors**. Flea Storage is
not affiliated with or endorsed by the upstream Flea project.

## Features

- Large, interactive drive illustrations in every folder view mode.
- A pinned drive overview above a scrolling partition list.
- Used and available space in decimal GB and percentages; live usage illustrations.
- Mounted devices first, then largest to smallest; unallocated space last.
- Open mounted partitions in the same pane, with normal Flea navigation.
- Omarchy theme colors, standard XDG Places, and optional sidebar shortcuts.
- USB flash detection and distinct connector artwork; USB HDDs/SSDs stay separate.

Storage is read-only: it does not mount, format, or modify devices. Drive totals
cover known mounted filesystems; unknown usage is never reported as free space.

## Screenshots

Synthetic example data; no personal devices or files are shown.

![Drive overview](docs/screenshots/overview.png)
![Partition details](docs/screenshots/partitions.png)

## Install

Requires **Linux, official Flea 0.4.3**, Python 3.11+, Pillow 10.2+, util-linux,
Git, Rust/Cargo 1.99+, and [Flea's build dependencies](https://github.com/thisisgm/flea/tree/v0.4.3).
Tested on Omarchy/Arch Linux, x86_64. Other upstream versions are rejected.

```bash
git clone https://github.com/matricaria-rv/flea-storage.git
cd flea-storage
git checkout v0.1.1
./install.sh
~/.local/bin/flea-storage
```

The installer builds a pinned Flea source revision with a small isolated patch.
It installs per user, uses XDG paths, and leaves the system Flea binary alone.
Installation does **not** change your default file manager unless requested:

```bash
./install.sh --set-default
```

Close Flea Storage windows before updating or removing it:

```bash
git switch main
git pull --ff-only
./update.sh
./uninstall.sh           # retain the profile and backups
./uninstall.sh --purge   # also remove the private profile and cache
```

Installed launchers also support `~/.local/bin/flea-storage --uninstall`.
Updates preserve Storage preferences. Uninstall restores managed launchers and
defaults; externally edited files are preserved for manual review.

## Compatibility and licensing

The adapter targets Flea **0.4.3**, commit
`fd5fa19719ee54bdc5fa8e4d07d4764d7274e142`. It adds eight lines to three existing
Flea files; the UI adapter lives in separate modules. The patch is kept in
[`patches/`](patches/README.md). Ordinary folder rendering is unchanged.

Flea Storage is MIT-licensed. Upstream Flea's MIT copyright and dependency
notices are preserved in [`licenses/`](licenses/) and [`NOTICE`](NOTICE).
The release contains source, not precompiled Flea binaries.

USB classification combines transport, removable-media flags, model hints, and
optional `udevadm` properties. Enclosed ATA drives and explicit HDD/SSD models
take priority over removable flags. Unknown USB bridges may expose insufficient
information; no capacity cutoff or hotplug flag alone identifies a flash drive.

See [installation details](docs/installation.md), [license review](docs/licenses.md),
and [contributing](CONTRIBUTING.md). Run tests with
`python3 -m unittest discover -s tests -v`.
