# License review for v0.1.0

Flea Storage is an independent, unofficial extension, not an upstream Flea release.

| Material | License / handling |
| --- | --- |
| Original Storage plugin, installer, new adapter code and synthetic screenshots | MIT; root `LICENSE` |
| Flea source context in the patch | MIT, Copyright (c) 2026 GM; full text in `licenses/Flea-MIT.txt` |
| Upstream Flea executable dependencies | Upstream's complete notices retained in `licenses/Flea-THIRD-PARTY-NOTICES.txt` |
| Python and Pillow | Installed separately, not bundled |
| Fonts and upstream runtime assets | Supplied by the host system, not bundled in the source release |

The pinned upstream source declares MIT. Its permission to use, modify, and
redistribute is compatible with the MIT license selected for Storage, provided
the copyright and permission notices are preserved. The upstream notice remains
verbatim; it is not replaced with Storage's authorship.

Flea's generated dependency notice lists Apache-2.0, BSD-2-Clause, BSD-3-Clause,
CC0-1.0, ISC, MIT, MPL-2.0, Unicode-3.0, and Zlib terms. This does not make the
whole compiled dependency bundle exclusively MIT. The v0.1.0 GitHub release
distributes source and patches only. It does not distribute the locally built
Flea binaries or their linked libraries.

For local builds, the builder uses the upstream locked dependency graph and
copies Flea's LICENSE and THIRD-PARTY-LICENSES.txt beside the built binaries.
Installed copies retain the notices as well. Anyone later publishing binaries
must also preserve the applicable notices and fulfill source-availability
requirements for MPL-covered components. Upstream's notice identifies crate
versions, Git revisions, source URLs, and license texts; the exact Flea base
commit and our complete modification are public in `release.json` and `patches/`.

No upstream logo, recording, third-party texture pack, or personal screenshot is
claimed as Storage's original work. README screenshots use synthetic inventory
data with no developer device labels, home paths, serials, or personal files.
