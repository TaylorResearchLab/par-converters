# PAR converters

Source-specific translators that emit **Portable Assertion Records (PARs)** as
bounded JSON Knowledge Graph (JKG) documents.

A PAR is not a second graph format or a wrapper around JKG. It is a small JKG
graph: a JSON object with `nodes` and `rels`, using the same node,
relationship, provenance, and attribute-value conventions as any other JKG
document.

## Scope and authority boundary

This repository is a **formatting and translation project**.

- Converter output must conform to the official JKG JSON Schema.
- A converter records where source content came from and how it was translated.
- Taylor Research Lab does not certify the scientific truth, evidentiary
  sufficiency, or preferred interpretation of source assertions.
- Content authority and content validation remain with the issuing source and
  any validators it designates.
- Rules for joining, collapsing, preferring, or excluding PARs belong in
  separate, versioned assembly profiles rather than in the source records.

Schema conformance therefore means **valid JKG structure**. It does not mean
that a claim has been scientifically endorsed, that an identifier resolves, or
that two resources should be reconciled in a particular way.

## Converters

| Folder | Source | Status |
|---|---|---|
| [`DisMech/`](DisMech/) | Monarch Initiative Disorder Mechanisms Knowledge Base | Working translation and reproducibility package |

Each source converter is kept in its own top-level folder so that source
profiles, examples, tests, release pins, and attribution remain explicit.
Shared code may be promoted to a common package only after multiple converters
show that the abstraction is genuinely shared.

## License

Converter code and original documentation in this repository are released
under the MIT License. Source records and vendored upstream specifications
retain their upstream licenses; see the notices within each converter folder.
