# Installation and maintenance

## Supported base

Flea Storage v0.1.1 retains the working experimental Storage implementation,
including mounted-first sorting, capacity/usage figures, theme following, and
the standard XDG directory shortcuts. The release number starts a new public
version series; it does not imply a downgrade of these features.

The only supported adapter base is upstream Flea v0.4.3 at commit
`fd5fa19719ee54bdc5fa8e4d07d4764d7274e142`. The installer checks the upstream
commit, patch checksum, binary checksums, architecture, and Flea CLI version.
Do not force the patch onto another Flea version. Review the composition hooks
and update the compatibility metadata before supporting a new upstream base.

## Dependencies

Use the upstream Flea runtime package for its helpers, translations, icons, and
preview resources. Build dependencies are those of that exact upstream release.
On Omarchy/Arch, install Flea 0.4.3, `base-devel`, `rust`, `git`, `pkgconf`,
`python`, `python-pillow`, and util-linux. Rust must meet upstream's 1.99 floor.
The installer does not use sudo or install system packages on your behalf.
`udevadm` (from systemd on Arch) improves USB device classification. It is optional;
when unavailable, transport, removable-media flags and model hints remain usable.
On other Linux distributions, install equivalent upstream runtime and development
packages first. The project does not claim Windows or macOS support.

## Layout

Defaults follow the invoking user's environment, not the developer's filesystem:

| Content | Default location |
| --- | --- |
| App, patched binaries, private profile, backups | `$XDG_DATA_HOME/flea-storage` or `~/.local/share/flea-storage` |
| Executable launcher | `~/.local/bin/flea-storage` |
| Desktop entry | `$XDG_DATA_HOME/applications/flea-storage.desktop` |
| Generated drive data and build cache | `$XDG_CACHE_HOME/flea-storage` or `~/.cache/flea-storage` |

The private profile copies the initial Flea UI preferences, then maintains them
independently. Real `user-dirs.dirs` and `user-dirs.locale` files are refreshed on
launch, so Documents, Downloads, Music, Pictures, Videos, and custom XDG Places
remain available. Only the Storage plugin is installed in this private profile.
Theme data is read from the user's active Omarchy theme; no theme or monitor
configuration is copied into this repository.

Do not run the installer from an already isolated Storage environment. Run it
from a normal terminal. Paths containing spaces are supported. Advanced users
can supply `--prefix PATH` and `--bin-dir PATH`; pass the same prefix when updating
or removing that installation.

## Build and install

`./install.sh` first builds the upstream code in a new cache directory. This can
take time and several gigabytes. It verifies and applies the pinned patch, runs
`cargo build --locked --release --workspace`, then stages the application and
plugin profile. Plugin preparation uses Flea's official CLI. A failed plugin
preparation leaves the previous installation and its preferences intact.

For a local upstream checkout, `--source-dir PATH` clones from that checkout;
it never edits the source checkout in place. To reuse binaries produced by this
repository's builder:

```bash
python3 scripts/build-flea.py --output .build/bin
./install.sh --binaries-dir .build/bin
```

`build-info.json` and both binary checksums must match the release metadata.
Unmarked system binaries cannot substitute for the patched GUI.

## Optional defaults

`./install.sh --set-default` also installs a per-user override for Flea's desktop
entry and the `inode/directory` handler. On Omarchy's Lua configuration it adds
managed Super+Shift+F and Super+Alt+Shift+F bindings, plus a Bash `flea` function
and the packaged FileManager1 helper's supported binary override when present.
New Bash terminals pick up the function; an existing terminal can run
`source ~/.bashrc`. System files under `/usr` are never changed.

Initial files are backed up inside the installation. Updates remember whether
default integration was enabled. If an integrated file was subsequently edited
outside this installer, the installer refuses to overwrite it and the uninstaller
retains the application for manual review. The backup paths and owned file hashes
are recorded in `integration.json`. Resolve such edits deliberately rather than
forcing a restore over unrelated settings.

## Update and removal

Keep or re-download the source checkout, select the desired tagged release, then
run `./update.sh`. It reuses checksummed installed binaries if the upstream and
patch are unchanged; otherwise it builds the matching adapter. `--rebuild` forces
a fresh build, and `--binaries-dir` selects an already verified builder output.
Storage preferences are preserved. Existing windows must be closed first.

`./uninstall.sh` restores launchers/defaults and retains the private profile and
backups. Add `--purge` to remove that profile and the Storage cache as well.
If the source checkout is gone, use `flea-storage --uninstall [--purge]`.
Personal files, mounted devices, and the upstream Flea package are never removed.

## Usage and refresh

Open Storage > Overview. One click or Enter opens a drive; mounted partitions
open their real folders in the same pane. Arrow keys, Home/End, Enter,
Alt+Left/Right/Up, and Backspace navigate. Unmounted partitions are visible but
inactive. Their usage remains unknown. Reserved filesystem blocks are excluded
from available bytes, so used and available percentages need not sum to 100%.
The physical drive caption is not the same as the sum of mounted filesystem sizes.

Inventory and illustrations refresh approximately every 30 seconds; the adapter
reads the atomic page file every two seconds. Temporary changes may take a cycle
to appear. The plugin reads lsblk/findmnt/statvfs and never mounts or writes devices.
