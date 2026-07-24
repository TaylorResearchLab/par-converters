# DisMech translation design

## 1. Translation rather than crosswalk

The converter does not claim that each DisMech field is semantically identical
to a pre-existing JKG or Biolink field. It creates a JKG representation of the
source record, declares the relationship vocabulary it uses, and records
unmodeled source paths without forcing them into a shared biomedical model.

## 2. PAR is a bounded JKG graph

The output contract is JKG itself: `nodes` plus `rels`. “PAR” describes the
scope and portability of the graph, not a second serialization layer.

## 3. Source authority is separate from representation authorship

DisMech is the authority for copied DisMech assertions. The converter is the
author of the representation activity. These roles must not be collapsed.
Translator-assigned identifiers use `DISMECH_X`, not `DISMECH`, to avoid
presenting technical identities as source-issued codes.

## 4. Format conformance is not content validation

The official JKG JSON Schema checks the exchange structure. Mechanical tests in
this repository test the translator, not the truth of claims. Scientific
review, evidence thresholds, conflict resolution, and owner endorsement remain
outside this project.

## 5. Assembly policy is external

Two PARs sharing a node are not automatically licensed to compose. Selection,
join, collapse, precedence, and conflict rules should be declared in versioned
assembly profiles owned by the consumer or PAD operator.

## 6. Current granularity

One DisMech disorder record currently becomes one mini-JKG graph. This is a
practical source-record boundary. A future jointly governed profile may emit
smaller claim-level PARs, but doing so requires explicit rules for which
context, evidence, and provenance must travel with each split claim.

## 7. Open decisions

- Whether DisMech will issue stable identifiers for named mechanisms and other
  source items that currently lack CURIEs.
- Whether evidence should remain carried as edge attributes or become
  first-class evidence concepts in a later profile.
- Whether a canonical source-to-PAR round-trip representation is required.
- How DisMech releases, translator releases, JKG schema versions, and assembly
  profile versions should be jointly pinned.
- What act constitutes owner issuance: adoption of the converter, publication
  of signed artifacts, hosting in the source repository, or another mechanism.
