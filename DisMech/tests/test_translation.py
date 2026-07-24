from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock

import yaml
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


translator = load_module("dismech_to_par", ROOT / "code" / "dismech_to_par.py")
fetcher = load_module("fetch_corpus", ROOT / "code" / "fetch_corpus.py")


class TranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = yaml.safe_load(
            (ROOT / "examples" / "input" / "Danon_disease.fixture.yaml").read_text(encoding="utf-8")
        )
        cls.profile = yaml.safe_load(
            (ROOT / "profiles" / "dismech.source-profile.yaml").read_text(encoding="utf-8")
        )
        cls.schema = json.loads(
            (ROOT / "schema" / "JKG_Schema.json").read_text(encoding="utf-8")
        )
        cls.document, cls.stats = translator.compile_record(
            cls.source,
            cls.profile,
            "fixture-derived-from-main-file-blob-fc6874405bf61075489730ad8fc624887b662692",
        )

    def test_output_conforms_to_official_jkg_schema_snapshot(self) -> None:
        errors = list(Draft202012Validator(self.schema).iter_errors(self.document))
        self.assertEqual([], errors)

    def test_relationship_endpoints_are_present(self) -> None:
        ids = {node["properties"]["id"] for node in self.document["nodes"]}
        for rel in self.document["rels"]:
            self.assertIn(rel["start"]["properties"]["id"], ids)
            self.assertIn(rel["end"]["properties"]["id"], ids)

    def test_all_non_code_relationship_labels_are_declared(self) -> None:
        declared = {
            node["properties"]["rel_label"]
            for node in self.document["nodes"]
            if node["labels"] == ["Rel_Label"]
        }
        used = {rel["label"] for rel in self.document["rels"] if rel["label"] != "CODE"}
        self.assertLessEqual(used, declared)

    def test_all_sabs_have_source_nodes(self) -> None:
        declared = {
            node["properties"]["sab"]
            for node in self.document["nodes"]
            if node["labels"] == ["Source"]
        }
        used = {
            node["properties"]["sab"]
            for node in self.document["nodes"]
            if "sab" in node["properties"]
        } | {
            rel["properties"]["sab"]
            for rel in self.document["rels"]
            if "sab" in rel["properties"]
        }
        self.assertLessEqual(used, declared)

    def test_mechanism_count_is_translation_mechanics_only(self) -> None:
        self.assertEqual(
            len(self.source.get("pathophysiology", [])),
            self.stats["modeled_by_section"]["pathophysiology"],
        )

    def test_translation_assigned_ids_are_separate_from_source_sab(self) -> None:
        translated = [
            node
            for node in self.document["nodes"]
            if "Concept" in node["labels"] and node["properties"]["id"].startswith("DISMECH_X:")
        ]
        self.assertTrue(translated)
        self.assertTrue(all(node["properties"]["sab"] == "DISMECH_X" for node in translated))


class FetcherTests(unittest.TestCase):
    def test_recursive_tree_rejects_truncation(self) -> None:
        with mock.patch.object(fetcher, "request_json", return_value={"truncated": True, "tree": []}):
            with self.assertRaises(fetcher.FetchError):
                fetcher.list_disorder_blobs("tree")

    def test_recursive_tree_is_not_limited_to_one_thousand_files(self) -> None:
        fake_tree = {
            "truncated": False,
            "tree": [
                {
                    "path": f"kb/disorders/Disease_{index:04d}.yaml",
                    "type": "blob",
                    "sha": f"sha{index}",
                }
                for index in range(1005)
            ],
        }
        with mock.patch.object(fetcher, "request_json", return_value=fake_tree):
            blobs = fetcher.list_disorder_blobs("tree")
        self.assertEqual(1005, len(blobs))

    def test_history_sidecars_are_excluded_by_default(self) -> None:
        fake_tree = {
            "truncated": False,
            "tree": [
                {
                    "path": "kb/disorders/Disease.yaml",
                    "type": "blob",
                    "sha": "active",
                },
                {
                    "path": "kb/disorders/Disease.history.yaml",
                    "type": "blob",
                    "sha": "history",
                },
            ],
        }
        with mock.patch.object(fetcher, "request_json", return_value=fake_tree):
            active = fetcher.list_disorder_blobs("tree")
            all_yaml = fetcher.list_disorder_blobs("tree", include_history=True)
        self.assertEqual(["kb/disorders/Disease.yaml"], [item["path"] for item in active])
        self.assertEqual(2, len(all_yaml))


if __name__ == "__main__":
    unittest.main()
