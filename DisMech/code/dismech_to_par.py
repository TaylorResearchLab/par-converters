#!/usr/bin/env python3
"""Translate one structured source record into a JKG PAR.

For the bundled profile, one DisMech disorder YAML file becomes one bounded
JKG graph. The translator checks JKG schema conformance but does not evaluate
scientific correctness, evidentiary sufficiency, or owner endorsement.

Source-specific choices live in a YAML profile: source abbreviations, subject
identity, modeled sections, node labels, and relationship definitions. Source
paths not claimed by a modeled section are carried as attributed relationships
rather than silently discarded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

try:
    import yaml
except ImportError as exc:  # pragma: no cover - exercised by CLI environments
    raise SystemExit("Install dependencies with: pip install -r requirements.txt") from exc


CURIE = re.compile(r"^[A-Za-z0-9._-]+:[A-Za-z0-9._-]+(?: CUI)?$")
REL_LABEL = re.compile(r"^[a-z][a-z0-9_]*$")
RESERVED_NODE_TYPES = {"Source", "Node_Label", "Rel_Label", "Term", "Concept"}


class TranslationError(ValueError):
    """Raised when a source record cannot be represented deterministically."""


class JKGBuilder:
    """Small deterministic builder for a schema-conformant JKG document."""

    def __init__(self) -> None:
        self.nodes: list[dict[str, Any]] = []
        self.rels: list[dict[str, Any]] = []
        self._nodes_by_id: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _base_type(labels: Iterable[str]) -> str:
        found = [label for label in labels if label in RESERVED_NODE_TYPES]
        if len(found) != 1:
            raise TranslationError(
                f"node labels must contain exactly one JKG base type: {list(labels)!r}"
            )
        return found[0]

    def node(self, labels: list[str], properties: dict[str, Any]) -> str:
        node_id = properties.get("id")
        if not isinstance(node_id, str) or not node_id:
            raise TranslationError("every node requires a non-empty string id")

        new_type = self._base_type(labels)
        existing = self._nodes_by_id.get(node_id)
        if existing is None:
            node = {"labels": list(dict.fromkeys(labels)), "properties": dict(properties)}
            self._nodes_by_id[node_id] = node
            self.nodes.append(node)
            return node_id

        old_type = self._base_type(existing["labels"])
        if old_type != new_type:
            raise TranslationError(
                f"node id {node_id!r} reused across JKG base types: {old_type} vs {new_type}"
            )

        if new_type == "Concept":
            for label in labels:
                if label not in existing["labels"]:
                    existing["labels"].append(label)

        old_props = existing["properties"]
        for key, value in properties.items():
            if key not in old_props:
                old_props[key] = value
                continue
            if old_props[key] == value:
                continue
            # A concept can occur with more than one lexical label. The first
            # encountered label remains pref_term; each label still receives a
            # CODE edge, so no source string is discarded.
            if new_type == "Concept" and key == "pref_term":
                continue
            # Replace a generated namespace placeholder with richer source data,
            # or ignore a later generic placeholder when richer data already exists.
            if new_type == "Source" and key == "name":
                if old_props[key] == old_props.get("sab"):
                    old_props[key] = value
                    continue
                if value == properties.get("sab"):
                    continue
            raise TranslationError(
                f"conflicting properties for node id {node_id!r}, key {key!r}: "
                f"{old_props[key]!r} vs {value!r}"
            )
        return node_id

    def source(
        self,
        sab: str,
        name: str | None = None,
        *,
        source_version: str | None = None,
        source_url: str | None = None,
        description: str | None = None,
    ) -> str:
        props: dict[str, Any] = {"id": f"{sab}:{sab}", "name": name or sab, "sab": sab}
        if source_version:
            props["source_version"] = source_version
        if source_url:
            props["source"] = source_url
        if description:
            props["description"] = description
        return self.node(["Source"], props)

    def node_label(self, sab: str, label: str, definition: str) -> str:
        if not label or not label[0].isupper():
            raise TranslationError(f"invalid JKG node label: {label!r}")
        return self.node(
            ["Node_Label"],
            {"id": f"{sab}:{label}", "node_label": label, "sab": sab, "def": definition},
        )

    def rel_label(self, sab: str, label: str, definition: str) -> str:
        if not REL_LABEL.fullmatch(label):
            raise TranslationError(f"invalid JKG relationship label: {label!r}")
        return self.node(
            ["Rel_Label"],
            {"id": f"{sab}:{label}", "rel_label": label, "sab": sab, "def": definition},
        )

    def concept(
        self,
        concept_id: str,
        pref_term: str | None,
        sab: str,
        *,
        extra_labels: Iterable[str] = (),
    ) -> str:
        if not CURIE.fullmatch(concept_id):
            raise TranslationError(f"Concept id must be JKG CURIE-like: {concept_id!r}")
        self.source(sab)
        return self.node(
            ["Concept", *extra_labels],
            {"id": concept_id, "pref_term": pref_term or concept_id, "sab": sab},
        )

    def term(self, text: Any) -> str:
        lexical = str(text)
        # The current JKG schema requires Term ids not to match its CURIE regex.
        # Preserve the exact lexical form in term_text when a harmless trailing
        # space is needed for the node id.
        term_id = lexical if not CURIE.fullmatch(lexical) else lexical + " "
        props: dict[str, Any] = {"id": term_id}
        if term_id != lexical:
            props["term_text"] = lexical
        return self.node(["Term"], props)

    def rel(self, label: str, start: str, end: str, properties: dict[str, Any]) -> None:
        self.rels.append(
            {
                "label": label,
                "start": {"properties": {"id": start}},
                "end": {"properties": {"id": end}},
                "properties": dict(properties),
            }
        )

    def code_edge(self, concept_id: str, text: Any, sab: str, codeid: str, tty: str = "PT") -> None:
        self.source(sab)
        self.rel(
            "CODE",
            concept_id,
            self.term(text),
            {"sab": sab, "codeid": codeid, "tty": tty},
        )

    def document(self) -> dict[str, list[dict[str, Any]]]:
        return {"nodes": self.nodes, "rels": self.rels}


def mint(transform_sab: str, kind: str, name: Any, anchor: str) -> str:
    """Create a deterministic, explicitly translator-assigned technical id."""
    local = re.sub(r"[^A-Za-z0-9]+", "_", str(name)).strip("_")
    local = re.sub(r"_+", "_", local)
    if len(local) > 64:
        local = local[:64].rstrip("_") + "-" + hashlib.sha1(str(name).encode()).hexdigest()[:8]
    kind_local = re.sub(r"[^A-Za-z0-9]+", "_", str(kind)).strip("_") or "item"
    scope = re.sub(r"[^A-Za-z0-9]+", "_", str(anchor).split(":", 1)[-1]) or "record"
    return f"{transform_sab}:{scope}.{kind_local}.{local or 'unnamed'}"


def dig(data: dict[str, Any], path: str | None) -> Any:
    """Follow a dotted mapping path, returning None if a step is unavailable."""
    if not path:
        return None
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def term_id(block: Any) -> tuple[str, str] | None:
    """Return a CURIE and label from a source term-bearing mapping."""
    if not isinstance(block, dict):
        return None
    for probe in (("term", "id"), ("id",)):
        current: Any = block
        for key in probe:
            current = current.get(key) if isinstance(current, dict) else None
        if isinstance(current, str) and CURIE.fullmatch(current):
            nested_term = block.get("term") if isinstance(block.get("term"), dict) else {}
            label = (
                nested_term.get("label")
                or block.get("label")
                or block.get("preferred_term")
                or block.get("name")
                or current
            )
            return current, str(label)
    return None


def emit_scalar(
    graph: JKGBuilder,
    sab: str,
    subject: str,
    attribute: str,
    value: Any,
    predicate: str,
) -> None:
    props: dict[str, Any] = {"sab": sab, "attribute": attribute}
    if isinstance(value, bool):
        # JKG's current attribute schema has string and numeric values, not a
        # boolean primitive. Preserve boolean lexical form and type explicitly.
        props["valuestr"] = "true" if value else "false"
        props["source_datatype"] = "boolean"
    elif isinstance(value, (int, float)):
        props["value"] = value
        props["source_datatype"] = "integer" if isinstance(value, int) else "number"
    else:
        props["valuestr"] = str(value)
        props["source_datatype"] = "string"
    graph.rel(predicate, subject, subject, props)


def carry_value(
    graph: JKGBuilder,
    sab: str,
    subject: str,
    path: str,
    value: Any,
    predicate: str,
    stats: dict[str, Any],
) -> None:
    """Carry a non-empty source value while retaining its source path."""
    if value is None or value == [] or value == {} or value == "":
        stats["omitted_empty_values"] += 1
        return

    if isinstance(value, dict):
        bound = term_id(value)
        if bound:
            concept_id, label = bound
            term_sab = concept_id.split(":", 1)[0]
            graph.concept(concept_id, label, term_sab)
            graph.code_edge(concept_id, label, term_sab, concept_id, "PT")
            graph.rel(
                predicate,
                subject,
                concept_id,
                {"sab": sab, "attribute": "source_path", "valuestr": path},
            )
            stats["bound_concepts"] += 1
        for key, nested in value.items():
            carry_value(graph, sab, subject, f"{path}.{key}", nested, predicate, stats)
        return

    if isinstance(value, list):
        for index, nested in enumerate(value, start=1):
            carry_value(graph, sab, subject, f"{path}[{index}]", nested, predicate, stats)
        return

    emit_scalar(graph, sab, subject, f"{sab}.{path}", value, predicate)
    stats["carried_scalars"] += 1


def compile_record(
    data: dict[str, Any],
    profile: dict[str, Any],
    release: str,
    *,
    record_key: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compile a parsed source record into a JKG document and mechanical stats."""
    if not isinstance(data, dict):
        raise TranslationError("source record must be a mapping")

    sab = str(profile["sab"])
    transform_sab = str(profile.get("transform_sab", f"{sab}_X"))
    source_name = str(profile.get("name", sab))
    source_url = profile.get("source_url")

    graph = JKGBuilder()
    graph.source(sab, source_name, source_version=release, source_url=source_url)
    graph.source(
        transform_sab,
        f"{source_name} translation-assigned identifiers",
        source_version=release,
        description="Technical identifiers assigned by the translator; not source-issued identifiers.",
    )

    carry_predicate = str(profile.get("carry_predicate", "carries"))
    graph.rel_label(
        sab,
        carry_predicate,
        "Source content carried without a normalized semantic mapping; source path is recorded as an attribute.",
    )

    for label, definition in (profile.get("node_labels") or {}).items():
        graph.node_label(sab, str(label), str(definition))
    for label, definition in (profile.get("rel_labels") or {}).items():
        graph.rel_label(sab, str(label), str(definition))

    subject_profile = profile.get("subject") or {}
    subject_id = dig(data, subject_profile.get("id_path"))
    subject_label = dig(data, subject_profile.get("label_path"))
    record_name = str(subject_label or data.get("name") or "record")
    subject_labels = tuple(subject_profile.get("labels") or ())

    if not (isinstance(subject_id, str) and CURIE.fullmatch(subject_id)):
        mint_config = ((profile.get("identity") or {}).get("mint") or {})
        if mint_config.get("enabled") is False:
            raise TranslationError("source subject has no JKG-compatible id and minting is disabled")
        subject_id = mint(transform_sab, "record", record_name, record_key or record_name)
        graph.concept(subject_id, record_name, transform_sab, extra_labels=subject_labels)
        graph.code_edge(subject_id, record_name, transform_sab, subject_id, "PT")
        subject_was_minted = True
    else:
        subject_sab = subject_id.split(":", 1)[0]
        graph.concept(subject_id, record_name, subject_sab, extra_labels=subject_labels)
        graph.code_edge(subject_id, record_name, subject_sab, subject_id, "PT")
        subject_was_minted = False

    stats: dict[str, Any] = {
        "modeled_assertions": 0,
        "modeled_by_section": {},
        "carried_scalars": 0,
        "bound_concepts": 0,
        "minted_nodes": 1 if subject_was_minted else 0,
        "omitted_empty_values": 0,
    }
    modeled_paths: set[str] = set()

    for section in profile.get("sections", []) or []:
        source_path = str(section["path"])
        predicate = str(section.get("predicate", source_path))
        modeled_paths.add(source_path)
        section_count = 0

        values = data.get(source_path, []) or []
        if not isinstance(values, list):
            raise TranslationError(f"modeled source path {source_path!r} must be a list")

        for index, item in enumerate(values, start=1):
            if not isinstance(item, dict):
                raise TranslationError(
                    f"{source_path}[{index}] must be a mapping, got {type(item).__name__}"
                )

            bound = term_id(item.get(section.get("term_field"))) if section.get("term_field") else None
            if bound:
                object_id, object_label = bound
                object_sab = object_id.split(":", 1)[0]
                graph.concept(
                    object_id,
                    object_label,
                    object_sab,
                    extra_labels=tuple(section.get("labels") or ()),
                )
                graph.code_edge(object_id, object_label, object_sab, object_id, "PT")
            else:
                object_label = str(item.get("name") or f"{source_path}_{index}")
                object_id = mint(
                    transform_sab, f"{source_path}_{index}", object_label, subject_id
                )
                graph.concept(
                    object_id,
                    object_label,
                    transform_sab,
                    extra_labels=tuple(section.get("labels") or ()),
                )
                graph.code_edge(object_id, object_label, transform_sab, object_id, "PT")
                stats["minted_nodes"] += 1

            graph.rel(
                predicate,
                subject_id,
                object_id,
                {"sab": sab, "source_path": f"{source_path}[{index}]"},
            )
            stats["modeled_assertions"] += 1
            section_count += 1

            for key, nested in item.items():
                if key == section.get("term_field"):
                    # The term block has already been represented by Concept,
                    # Term, and CODE objects. Its remaining source fields are
                    # still carried below through the surrounding item paths.
                    carry_value(
                        graph,
                        sab,
                        object_id,
                        f"{source_path}[{index}].{key}",
                        nested,
                        carry_predicate,
                        stats,
                    )
                else:
                    carry_value(
                        graph,
                        sab,
                        object_id,
                        f"{source_path}[{index}].{key}",
                        nested,
                        carry_predicate,
                        stats,
                    )

        stats["modeled_by_section"][source_path] = section_count

    for key, value in data.items():
        if key in modeled_paths or key == "name":
            continue
        carry_value(graph, sab, subject_id, key, value, carry_predicate, stats)

    return graph.document(), stats


def schema_errors(document: dict[str, Any], schema_path: Path) -> list[str]:
    """Return human-readable JKG JSON Schema conformance errors."""
    from jsonschema import Draft202012Validator

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(document), key=lambda err: list(err.absolute_path))
    return [f"{list(err.absolute_path)}: {err.message}" for err in errors]


def default_schema_path() -> Path:
    return Path(__file__).resolve().parents[1] / "schema" / "JKG_Schema.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="DisMech YAML record")
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--release", required=True, help="exact source ref, commit, or file snapshot")
    parser.add_argument("--schema", type=Path, default=default_schema_path())
    parser.add_argument("--out", type=Path)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    data = yaml.safe_load(args.record.read_text(encoding="utf-8"))
    profile = yaml.safe_load(args.profile.read_text(encoding="utf-8"))
    document, stats = compile_record(
        data, profile, args.release, record_key=args.record.name
    )

    errors = schema_errors(document, args.schema)
    if errors:
        for error in errors[:20]:
            print(f"SCHEMA-NONCONFORMANT {error}", file=sys.stderr)
        raise SystemExit(f"{len(errors)} JKG schema conformance error(s)")

    if not args.quiet:
        print("JKG schema conformance: pass", file=sys.stderr)
        print(
            f"{len(document['nodes'])} nodes, {len(document['rels'])} rels; "
            f"modeled {stats['modeled_assertions']}, "
            f"carried scalars {stats['carried_scalars']}, "
            f"bound concepts {stats['bound_concepts']}, "
            f"translator-assigned nodes {stats['minted_nodes']}",
            file=sys.stderr,
        )

    rendered = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
