#!/usr/bin/env python3
"""Translate a pinned DisMech corpus and report JKG schema conformance.

The report tests the converter and its output mechanics. It does not assess the
scientific correctness, evidence quality, or preferred interpretation of any
DisMech assertion.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import importlib.util
import json
import statistics
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
    from jsonschema import Draft202012Validator
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Install dependencies with: pip install -r requirements.txt") from exc


def load_translator(path: Path):
    spec = importlib.util.spec_from_file_location("dismech_to_par", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import translator from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def modeled_and_identity_keys(profile: dict[str, Any]) -> tuple[set[str], set[str]]:
    modeled = {str(section["path"]) for section in profile.get("sections", []) or []}
    identity = {"name"}
    subject_path = (profile.get("subject") or {}).get("id_path")
    if subject_path:
        identity.add(str(subject_path).split(".", 1)[0])
    return modeled, identity


def graph_integrity_problems(
    document: dict[str, Any],
    source_record: dict[str, Any],
    stats: dict[str, Any],
) -> list[str]:
    """Return mechanical graph problems, not scientific-content judgments."""
    problems: list[str] = []
    nodes = document.get("nodes", [])
    rels = document.get("rels", [])

    node_ids: list[str] = [str(node.get("properties", {}).get("id")) for node in nodes]
    id_counts = collections.Counter(node_ids)
    duplicate_ids = sorted(node_id for node_id, count in id_counts.items() if count > 1)
    if duplicate_ids:
        problems.append(f"duplicate node ids: {duplicate_ids[:5]}")

    id_set = set(node_ids)
    dangling: list[str] = []
    for index, rel in enumerate(rels):
        start = rel.get("start", {}).get("properties", {}).get("id")
        end = rel.get("end", {}).get("properties", {}).get("id")
        if start not in id_set:
            dangling.append(f"rel[{index}].start={start!r}")
        if end not in id_set:
            dangling.append(f"rel[{index}].end={end!r}")
    if dangling:
        problems.append(f"dangling relationship endpoints: {dangling[:5]}")

    declared_rel_labels = {
        node.get("properties", {}).get("rel_label")
        for node in nodes
        if node.get("labels") == ["Rel_Label"]
    }
    undeclared = sorted(
        {
            rel.get("label")
            for rel in rels
            if rel.get("label") != "CODE" and rel.get("label") not in declared_rel_labels
        }
    )
    if undeclared:
        problems.append(f"relationship labels without Rel_Label nodes: {undeclared}")

    declared_sabs = {
        node.get("properties", {}).get("sab")
        for node in nodes
        if node.get("labels") == ["Source"]
    }
    used_sabs = {
        node.get("properties", {}).get("sab")
        for node in nodes
        if "sab" in node.get("properties", {})
    } | {
        rel.get("properties", {}).get("sab")
        for rel in rels
        if "sab" in rel.get("properties", {})
    }
    missing_sources = sorted(sab for sab in used_sabs if sab and sab not in declared_sabs)
    if missing_sources:
        problems.append(f"SABs without Source nodes: {missing_sources}")

    expected_mechanisms = len(source_record.get("pathophysiology", []) or [])
    emitted_mechanisms = int((stats.get("modeled_by_section") or {}).get("pathophysiology", 0))
    if expected_mechanisms != emitted_mechanisms:
        problems.append(
            "pathophysiology modeled-edge count mismatch: "
            f"source={expected_mechanisms}, emitted={emitted_mechanisms}"
        )

    return problems


def load_manifest(path: Path | None, corpus_dir: Path) -> dict[str, Any] | None:
    if path is None:
        candidate = corpus_dir / "corpus_manifest.json"
        path = candidate if candidate.exists() else None
    if path is None:
        return None
    manifest = json.loads(path.read_text(encoding="utf-8"))
    expected = int(manifest.get("selected_file_count", -1))
    files = sorted(corpus_dir.glob("*.yaml"))
    if expected != len(files):
        raise SystemExit(
            f"manifest expects {expected} YAML files but {corpus_dir} contains {len(files)}"
        )

    by_name = {str(item["file"]): item for item in manifest.get("files", [])}
    if set(by_name) != {file.name for file in files}:
        raise SystemExit("manifest file list does not match corpus directory")
    mismatches = [
        file.name
        for file in files
        if sha256_file(file) != str(by_name[file.name].get("sha256"))
    ]
    if mismatches:
        raise SystemExit(f"manifest SHA-256 mismatch for {mismatches[:10]}")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus_dir", type=Path)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--release", help="source version; defaults to manifest commit SHA")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument(
        "--translator",
        type=Path,
        default=Path(__file__).resolve().parent / "dismech_to_par.py",
    )
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--nested-under", default="pathophysiology")
    args = parser.parse_args()

    translator = load_translator(args.translator)
    profile = yaml.safe_load(args.profile.read_text(encoding="utf-8"))
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    manifest = load_manifest(args.manifest, args.corpus_dir)

    release = args.release
    if not release and manifest:
        release = str(manifest["resolved_commit_sha"])
    if not release:
        raise SystemExit("provide --release or a corpus manifest with resolved_commit_sha")

    files = sorted(args.corpus_dir.glob("*.yaml"))
    if not files:
        raise SystemExit(f"no YAML files in {args.corpus_dir}")

    modeled_keys, identity_keys = modeled_and_identity_keys(profile)
    top_keys: collections.Counter[str] = collections.Counter()
    nested_keys: collections.Counter[str] = collections.Counter()
    namespaces: collections.Counter[str] = collections.Counter()

    per_file: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    missing_subject: list[str] = []
    schema_conformant = 0
    schema_nonconformant = 0
    translation_failures = 0
    graph_integrity_failures = 0
    total_mechanisms = 0

    subject_path = str((profile.get("subject") or {}).get("id_path") or "")

    for index, file in enumerate(files, start=1):
        try:
            source_record = yaml.safe_load(file.read_text(encoding="utf-8"))
            if not isinstance(source_record, dict):
                raise TypeError("source record is not a mapping")

            present = {key for key, value in source_record.items() if value not in (None, [], {}, "")}
            top_keys.update(present)
            nested_values = source_record.get(args.nested_under, []) or []
            for item in nested_values:
                if isinstance(item, dict):
                    nested_keys.update(
                        key for key, value in item.items() if value not in (None, [], {}, "")
                    )

            if subject_path and not translator.dig(source_record, subject_path):
                missing_subject.append(file.name)

            document, stats = translator.compile_record(
                source_record, profile, release, record_key=file.name
            )
            schema_errors = sorted(
                validator.iter_errors(document), key=lambda error: list(error.absolute_path)
            )
            if schema_errors:
                schema_nonconformant += 1
                problems.append(
                    {
                        "file": file.name,
                        "kind": "jkg_schema_conformance",
                        "detail": f"{list(schema_errors[0].absolute_path)}: {schema_errors[0].message}",
                    }
                )
            else:
                schema_conformant += 1

            integrity = graph_integrity_problems(document, source_record, stats)
            if integrity:
                graph_integrity_failures += 1
                for detail in integrity:
                    problems.append(
                        {"file": file.name, "kind": "translator_integrity", "detail": detail}
                    )

            for node in document["nodes"]:
                if "Concept" in node.get("labels", []):
                    node_id = str(node.get("properties", {}).get("id", ""))
                    if ":" in node_id:
                        namespaces[node_id.split(":", 1)[0]] += 1

            mechanisms = len(source_record.get("pathophysiology", []) or [])
            total_mechanisms += mechanisms
            per_file.append(
                {
                    "file": file.name,
                    "nodes": len(document["nodes"]),
                    "rels": len(document["rels"]),
                    "modeled_assertions": stats["modeled_assertions"],
                    "pathophysiology_items": mechanisms,
                    "bound_concepts": stats["bound_concepts"],
                    "carried_scalars": stats["carried_scalars"],
                    "translator_assigned_nodes": stats["minted_nodes"],
                    "omitted_empty_values": stats["omitted_empty_values"],
                    "schema_conformant": not schema_errors,
                    "translator_integrity_pass": not integrity,
                }
            )
        except Exception as exc:
            translation_failures += 1
            problems.append(
                {
                    "file": file.name,
                    "kind": "translation_failure",
                    "detail": f"{type(exc).__name__}: {str(exc)[:500]}",
                }
            )

        if index % 100 == 0 or index == len(files):
            print(f"processed {index}/{len(files)}", file=sys.stderr)

    args.out_dir.mkdir(parents=True, exist_ok=True)

    coverage_path = args.out_dir / "coverage.csv"
    with coverage_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["scope", "key", "files_present", "pct_of_corpus", "translation_status"])
        for key, count in top_keys.most_common():
            status = (
                "modeled"
                if key in modeled_keys
                else "identity"
                if key in identity_keys
                else "carried"
            )
            writer.writerow(["top_level", key, count, f"{100 * count / len(files):.1f}", status])
        for key, count in nested_keys.most_common():
            writer.writerow([f"{args.nested_under}_item", key, count, "", "carried_or_bound"])

    per_file_path = args.out_dir / "per_file.csv"
    with per_file_path.open("w", newline="", encoding="utf-8") as handle:
        fieldnames = list(per_file[0].keys()) if per_file else ["file"]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(sorted(per_file, key=lambda row: row["file"]))

    problems_path = args.out_dir / "problems.csv"
    with problems_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["file", "kind", "detail"])
        writer.writeheader()
        writer.writerows(problems)

    nodes = [row["nodes"] for row in per_file]
    rels = [row["rels"] for row in per_file]
    summary: dict[str, Any] = {
        "scope_note": (
            "JKG schema conformance and translator mechanics only; no scientific-content "
            "validation or source-owner endorsement is asserted."
        ),
        "source": {
            "requested_ref": manifest.get("requested_ref") if manifest else args.release,
            "resolved_commit_sha": manifest.get("resolved_commit_sha") if manifest else release,
            "resolved_tree_sha": manifest.get("resolved_tree_sha") if manifest else None,
            "tree_truncated": manifest.get("tree_truncated") if manifest else None,
            "manifest_verified": manifest is not None,
        },
        "files": {
            "total": len(files),
            "schema_conformant": schema_conformant,
            "schema_nonconformant": schema_nonconformant,
            "translation_failures": translation_failures,
            "translator_integrity_failures": graph_integrity_failures,
            "missing_subject_identifier": len(missing_subject),
            "missing_subject_examples": missing_subject[:10],
        },
        "graph_sizes": {
            "nodes_median": statistics.median(nodes) if nodes else None,
            "nodes_min": min(nodes) if nodes else None,
            "nodes_max": max(nodes) if nodes else None,
            "rels_median": statistics.median(rels) if rels else None,
            "rels_min": min(rels) if rels else None,
            "rels_max": max(rels) if rels else None,
        },
        "translation": {
            "modeled_top_level_paths": sorted(modeled_keys),
            "top_level_key_count": len(top_keys),
            "nested_key_count": len(nested_keys),
            "pathophysiology_items": total_mechanisms,
            "concept_namespaces": dict(namespaces.most_common()),
        },
        "artifacts": {
            "coverage": coverage_path.name,
            "per_file": per_file_path.name,
            "problems": problems_path.name,
        },
    }
    summary_path = args.out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(summary, indent=2))

    if schema_nonconformant or translation_failures or graph_integrity_failures:
        raise SystemExit(
            "corpus translation did not pass all schema-conformance and mechanical-integrity checks"
        )


if __name__ == "__main__":
    main()
