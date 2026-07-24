#!/usr/bin/env python3
"""Confirm that representative malformed JKG documents fail the official schema.

These are format negative controls. They do not test or judge scientific
content.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator


def load_translator(path: Path):
    spec = importlib.util.spec_from_file_location("dismech_to_par", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import translator from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def first_node(document: dict, label: str) -> dict:
    return next(node for node in document["nodes"] if label in node["labels"])


def first_rel(document: dict, *, code: bool) -> dict:
    return next(rel for rel in document["rels"] if (rel["label"] == "CODE") is code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument(
        "--translator",
        type=Path,
        default=Path(__file__).resolve().parent / "dismech_to_par.py",
    )
    args = parser.parse_args()

    translator = load_translator(args.translator)
    source = yaml.safe_load(args.record.read_text(encoding="utf-8"))
    profile = yaml.safe_load(args.profile.read_text(encoding="utf-8"))
    baseline, _ = translator.compile_record(source, profile, args.release)
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    controls: list[tuple[str, callable]] = []

    def no_concept_sab(doc: dict) -> None:
        first_node(doc, "Concept")["properties"].pop("sab", None)

    controls.append(("Concept node missing sab", no_concept_sab))

    def value_without_attribute(doc: dict) -> None:
        rel = first_rel(doc, code=False)
        rel["properties"]["valuestr"] = "x"
        rel["properties"].pop("attribute", None)

    controls.append(("valuestr without attribute", value_without_attribute))

    def uppercase_rel_label(doc: dict) -> None:
        first_node(doc, "Rel_Label")["properties"]["rel_label"] = "NOT_ALLOWED"

    controls.append(("uppercase Rel_Label value", uppercase_rel_label))

    def curie_term_id(doc: dict) -> None:
        first_node(doc, "Term")["properties"]["id"] = "BAD:TERM"

    controls.append(("Term id matching CURIE pattern", curie_term_id))

    def code_without_tty(doc: dict) -> None:
        first_rel(doc, code=True)["properties"].pop("tty", None)

    controls.append(("CODE relationship missing tty", code_without_tty))

    baseline_errors = list(validator.iter_errors(baseline))
    if baseline_errors:
        raise SystemExit(f"baseline is schema-nonconformant: {baseline_errors[0].message}")

    failures: list[str] = []
    print("baseline: schema conformant")
    for name, mutate in controls:
        candidate = copy.deepcopy(baseline)
        mutate(candidate)
        errors = list(validator.iter_errors(candidate))
        print(f"{name}: {len(errors)} schema error(s)")
        if not errors:
            failures.append(name)

    if failures:
        raise SystemExit(f"negative controls unexpectedly passed: {failures}")


if __name__ == "__main__":
    main()
