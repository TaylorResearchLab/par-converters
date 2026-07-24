# PAR/JKG demonstration package

Compiles source records into JKG documents and validates them against the
published JKG JSON Schema. DisMech is the worked example; a materials-testing
record is included to show the compiler is not biomedical.

    pip install pyyaml jsonschema

## Layout

    code/par_compile.py      source-agnostic compiler; all source-specific
                             decisions live in a profile
    code/corpus_report.py    compile a whole corpus, validate, report coverage
    code/fetch_corpus.py     pull the DisMech corpus from GitHub
    code/dismech_to_jkg.py   earlier DisMech-specific converter, kept for
                             comparison; models more inside pathophysiology items
    profiles/                source profiles (what is modeled vs carried)
    inputs/                  three real DisMech records + one synthetic
                             materials record
    schema/JKG_Schema.json   fetched from x-atlas-consortia/json-knowledge-graph
    outputs/                 regenerated artifacts
    RUN_LOG.txt              full run with checksums

## Reproduce

    python3 code/par_compile.py inputs/Danon_disease.yaml \
      --profile profiles/dismech.source-profile.yaml \
      --release v0.1.28 --schema schema/JKG_Schema.json \
      --out outputs/Danon_disease.jkg.json

    python3 code/fetch_corpus.py --out corpus_all
    python3 code/corpus_report.py corpus_all \
      --profile profiles/dismech.source-profile.yaml \
      --schema schema/JKG_Schema.json --release v0.1.28 \
      --out-prefix outputs/dismech_corpus

## What the compiler does and does not do

Modeled sections get typed predicates named with the source's own key names.
Everything else carries as attribute-value edges named by its path in the
source, so nothing is dropped. Ontology CURIEs, labels and evidence values are
copied verbatim.

Identifiers under `DISMECH_X:` were **assigned during transformation**, not
issued by DisMech. DisMech declares `name` as `identifier: true` for
pathophysiology, phenotype, treatment and genetic items but issues no CURIE;
the `dismech:` prefix is declared in its schema and appears zero times in the
corpus. DDKG requires CURIE-form node identity, so these were minted as
`DISMECH_X:<MONDO local id>.<slugified name>`. They are content-derived and
therefore not stable across renames. Issuing stable identifiers is the source's
decision.

## Verified

- 1000/1000 DisMech records compile and validate; 0 invalid, 0 crashed
- 5392 pathophysiology mechanisms produce exactly one modeled edge each
- 0 dangling relationship endpoints, 0 conflicting duplicate node ids
- Negative controls confirm the validator rejects malformed documents
- 15 records carry no MONDO term at `disease_term.term.id`

JSON Schema validation checks structure only. It does not check that
identifiers resolve, that endpoints exist, or that content is faithful to the
source. Graph-level checks in `RUN_LOG.txt` section 3 cover the second of those.

## Not verified

Round-tripping — reconstructing the source from the JKG and diffing — has not
been implemented. Until it is, faithfulness is argued rather than demonstrated.
