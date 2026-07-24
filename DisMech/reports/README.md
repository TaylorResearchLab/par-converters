# Reports

`generated/` is intentionally ignored. A pinned run writes:

- `corpus_manifest.json` — requested ref, resolved commit/tree, upstream blob
  SHAs, and local SHA-256 hashes.
- `summary.json` — JKG schema-conformance and translator-mechanics totals.
- `coverage.csv` — modeled, identity, and carried source keys.
- `per_file.csv` — graph sizes and mechanical outcomes per source record.
- `problems.csv` — any schema-conformance, translation, or graph-integrity
  failures.
- `RUN_LOG.txt` — commands, tool versions, checksums, and command output.

The two `original-prototype-*` files are retained as an audit trail. Their
release-wide claims are superseded because the prototype fetcher used the
GitHub directory Contents API (1,000-entry cap) and downloaded from `main`
while the run was labeled `v0.1.28`. They are historical inputs, not current
validation evidence.

No report in this folder constitutes scientific-content validation or DisMech
owner endorsement.
