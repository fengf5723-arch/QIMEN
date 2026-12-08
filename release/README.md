# QIMEN release candidates

Build from the source root with Python 3.11+: `python scripts/build_release.py --profile public`.
The default candidate contains all 13 Skills and capability assets. Legacy profile names
are aliases for this complete profile; none silently omit the publication backend.
The ZIP includes source, dependency declarations and Windows bootstrap scripts, never a
Python environment. First installation needs network access. It is relocatable before
installation; after moving it, recreate `.venv` with install.cmd.

MANIFEST.json records every packaged file hash and the detached smoke result. Building
does not certify public release readiness. CI must pass and licensing/provenance decisions
must be resolved. CI uploads review artifacts only; no automatic GitHub publication is enabled.

## GitHub Release delivery

After full regression, publication validation and licensing decisions pass, create the
`v1.0.1` GitHub Release and attach `QIMEN-1.0.1.zip` plus `SHA256SUMS.txt`.
Users download the ZIP, verify its checksum, extract it and run install.cmd. Do not
attach `.venv`, pip caches, private baselines or local replay logs. The current workflows
produce review artifacts only; they do not authorize or publish this blocked release.
