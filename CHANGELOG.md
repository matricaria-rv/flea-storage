# Changelog

## 0.1.1

- Recognize removable USB flash drives even when their driver reports rotational media.
- Keep enclosed USB HDDs/SSDs separate using physical-device and model evidence;
  use optional, read-only udev properties without retaining serial numbers.
- Dedicated USB flash artwork with a connector and vertical usage fill.
- Short type/capacity titles, separate smaller device names, and equal-height cards
  with bounded text in the Storage-only adapter.
- Classification, artwork, language, and scaled card-layout regression tests.

## 0.1.0

First public source release, preserving the working experimental Storage UI.

- Large interactive drive artwork in all ordinary view modes.
- Pinned drive details, scrolling partitions, and same-pane mounted-folder navigation.
- Mounted-first capacity sorting and used/available GB and percentages.
- Omarchy colors, standard XDG Places, and plugin settings.
- Pinned Flea 0.4.3 adapter patch with eight hook lines in existing files.
- Per-user install, preference-preserving update, reversible uninstall, and opt-in defaults.
- Synthetic screenshots, license notices, and checks for publication privacy.
