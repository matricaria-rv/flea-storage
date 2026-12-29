# Upstream adapter patch

Upstream: [Flea by GM / thisisgm](https://github.com/thisisgm/flea).
Base: `v0.4.3`, commit `fd5fa19719ee54bdc5fa8e4d07d4764d7274e142`.
See `release.json` for the patch's SHA-256 checksum.

The official `place`, `rail-section`, settings, and plugin runtime protocols
provide virtual folders, sidebar integration, and navigation. They do not expose
an arbitrary page layout, dynamic place-entry illustrations, or a local-folder
redirect response. Per-folder view memory and IPC can select existing views but
cannot add the pinned overview and partition list.

The patch therefore adds only these hooks to existing files:

| File under `crates/flea-gui/src/window` | Added lines |
| --- | ---: |
| `mod.rs` | 1 module declaration |
| `pane.rs` | 2 for per-pane adapter state |
| `render.rs` | 5 for the Storage-only surface |

The separate `storage.rs`, `storage/data.rs`, `storage/view.rs`, and view tests
read the plugin's page sidecar, use Flea's live Theme and GPUI uniform list, and
route navigation through `Shell::step`. The one-time startup retry is queued
after the frame, once the official place owner is ready. No global view mode or
ordinary file delegate is changed. The adapter is limited to
`plugin://matricaria.storage/`.

v0.1.1 changes only the separate adapter modules: an optional device-name field,
equal-height cards, single-line text bounds, and regression tests across languages,
window widths, and display scales. The eight hook lines remain unchanged.

Inventory, filesystem usage, drive classification, artwork, page data, and
sorting remain in the Python plugin. QML files in upstream are not patched:
this supported release uses the GPUI frontend.

The builder clones the pinned source, checks `git apply --check`, then applies
this patch. It never edits `/usr/share/flea`, `/usr/bin`, or a supplied checkout.
The patch contains small excerpts of MIT-licensed upstream context; upstream's
copyright and complete license are retained in `licenses/Flea-MIT.txt`.
