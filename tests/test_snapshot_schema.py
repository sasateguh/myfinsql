"""Snapshot files match their recorded hashes; schema docs are complete in both languages."""
import json
import unittest

from myfinsql import paths, schema, snapshot


class SnapshotSchemaTest(unittest.TestCase):
    def test_snapshot_hashes(self):
        self.assertEqual(snapshot.verify(), [])

    def test_snapshot_size_and_terms(self):
        m = snapshot.load_manifest()
        self.assertLessEqual(m["total_bytes"], 30 * 1024 * 1024)
        self.assertEqual(m["tables"], len(m["datasets"]))
        self.assertIn("Source: Bank Negara Malaysia", m["source"])
        self.assertIn("Terms of Use for BNM Datasets", m["terms"])

    def test_malay_translations_complete(self):
        self.assertEqual(schema.missing_translations(), [])

    def test_prompt_blocks_render(self):
        for e in snapshot.load_manifest()["datasets"]:
            for lang in ("en", "ms"):
                text = schema.render(e["id"], lang)
                self.assertIn(e["id"], text)
                self.assertNotIn("<currency_code>", text)

    def test_schema_files_current(self):
        data = json.loads((paths.SCHEMA / "schema.json").read_text(encoding="utf-8"))
        for t, d in data["tables"].items():
            self.assertEqual(d["en"], json.loads(json.dumps(schema.table_doc(t, "en"))), t)


if __name__ == "__main__":
    unittest.main()
