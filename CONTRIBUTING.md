# Contributing

Keep inventory, artwork, sorting, and filesystem logic in `plugin/bin/`.
Use Flea's official plugin interfaces before proposing a new upstream hook.
Preserve ordinary folder behavior and keep unavoidable upstream changes in
reviewable patches against an explicit commit. Do not silently widen compatibility.

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 scripts/audit-release.py
```

Lifecycle tests use a small CLI fixture to cover rollback, preferences, spaces in
paths, and uninstall. They do not claim to render Flea. Native installation and
GUI smoke checks are recorded separately in `docs/verification.md`.

Do not commit caches, built binaries, installed profiles, machine-specific
configuration, tokens, or screenshots of personal drives. Use the documented
synthetic demo data for public illustrations. Keep license notices when moving
or adapting upstream code. Explain tests and compatibility implications in PRs.
