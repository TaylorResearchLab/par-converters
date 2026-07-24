# DisMech → JKG PAR translator

This folder translates one DisMech disorder YAML record into one bounded JKG
document suitable for use as a Portable Assertion Record (PAR).

**This is a translation, not a crosswalk.** A crosswalk usually implies a
field-to-field equivalence table. Here, source assertions, ontology bindings,
evidence blocks, prose, and source-specific structure are represented inside a
small property graph while retaining source attribution.

## What a PAR means here

A PAR is simply a mini-JKG graph. The output has the ordinary JKG top-level
shape:

```json
{
  "nodes": [],
  "rels": []
}
```

There is no separate Taylor Lab assertion envelope and no Taylor Lab content
approval layer. The official JKG JSON Schema determines format conformance.
DisMech remains the authority for the DisMech content from which the graph was
translated.

The current translation unit is one DisMech disorder file. That choice keeps
the source record, its assertions, and their evidence together. Whether future
PAD implementations split a disorder record into smaller claim-level PARs is a
versioned profile decision, not something silently imposed by this converter.

## Authority and validation boundary

This repository checks only what is necessary to test the translation:

1. The emitted JSON conforms to the official JKG JSON Schema.
2. Translator mechanics are internally coherent, such as relationship
   endpoints referring to emitted nodes and a modeled source item producing the
   expected modeled edge.

Those checks do **not** validate scientific content. They do not decide whether
an assertion is correct, whether evidence is sufficient, which conflicting
resource should win, or whether a consumer may combine two PARs. Those are the
responsibility of the issuing content owner/validator and of external assembly
profiles.

Until DisMech itself adopts, signs, or publishes translated PARs, files emitted
here should be described as **translated from DisMech**, not as official
DisMech-issued PAR releases.

## Translation behavior

- The disease record is the graph anchor.
- The profile models four source sections with explicit relationship labels:
  `pathophysiology`, `phenotypes`, `treatments`, and `genetic`.
- Ontology identifiers and labels are represented as JKG `Concept` and `Term`
  nodes connected by `CODE` relationships.
- Non-modeled source paths are carried as attributed relationship values rather
  than discarded.
- Relationships translated from the source use `sab: DISMECH`.
- `DISMECH_X:` identifiers are translator-assigned technical identifiers for
  source items that have no source-issued CURIE. They are provisional and are
  not represented as DisMech-issued identifiers.

## Reproduce one record

From this folder:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

python code/dismech_to_par.py \
  examples/input/Danon_disease.fixture.yaml \
  --profile profiles/dismech.source-profile.yaml \
  --release fixture-derived-from-main-file-blob-fc6874405bf61075489730ad8fc624887b662692 \
  --schema schema/JKG_Schema.json \
  --out .work/Danon_disease.par.jkg.json
```

The checked-in Danon file is a compact test fixture derived from DisMech's
Danon disease record at Git blob
`fc6874405bf61075489730ad8fc624887b662692`. It exercises representative source
structures but is not a complete source record and is not itself a
scientifically validated assertion. Full-corpus runs fetch complete files from
the exact resolved source commit.

## Reproduce a pinned corpus run

```bash
python code/run_release.py \
  --ref v0.1.28 \
  --work-dir .work/v0.1.28 \
  --report-dir reports/generated/v0.1.28
```

The fetcher resolves the requested ref to a commit, lists files from the
recursive Git tree, fails if GitHub reports a truncated tree, excludes
`*.history.yaml` audit sidecars by default, downloads active disorder records
from that exact ref, and writes a manifest with both upstream blob SHAs and
local SHA-256 hashes. Pass `--include-history` directly to `fetch_corpus.py`
only when those audit sidecars are the intended translation inputs.

This matters because GitHub's directory Contents API returns at most 1,000
entries and because downloading from `main` while labeling output with a tag is
not release pinning. The first prototype did both; its “all 1,000 records at
v0.1.28” result must therefore be treated as superseded rather than repeated as
a release-wide claim.

## Layout

```text
code/       translator, pinned fetcher, corpus report, run driver
profiles/   source-specific translation decisions
schema/     vendored snapshot of the official JKG schema and upstream notice
examples/   compact source-derived fixtures for tests and demonstrations
reports/    reproducibility notes and generated corpus artifacts
third_party/ upstream licenses
tests/      translator and schema-conformance tests
```

## Not established by this package

- Scientific correctness or preferred interpretation of DisMech content.
- DisMech endorsement of Taylor-generated PAR files.
- Identifier resolution or ontology-version compatibility.
- Lossless source round-tripping. Source paths are carried, but reconstruction
  and diffing have not yet been implemented.
- A universal conflict-resolution policy. Assembly rules remain external.
