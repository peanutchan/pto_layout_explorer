"""Gallery demo corpus + no-DSL inference-lab tests (no PTOAS binary required)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from .inference_lab import build_inference_lab
from .l0_corpus import expand_l0_ids
from .pipeline import TEMPLATES_DIR, analyze, list_templates, load_patterns

EXPLORER = Path(__file__).resolve().parents[1]


class GalleryDemoCorpusTest(unittest.TestCase):
    def test_picker_lists_gallery_fixture_corpus_not_invented_31(self) -> None:
        catalog = load_patterns()["patterns"]
        catalog_ids = [p["id"] for p in catalog]
        fixture_ids = sorted(
            p.stem for p in TEMPLATES_DIR.glob("*.pto") if p.is_file()
        )
        templates = list_templates()
        gallery = [t for t in templates if t.get("corpus") == "gallery"]
        picker_gallery = [t["id"] for t in gallery]
        self.assertEqual(picker_gallery, catalog_ids)
        self.assertEqual(sorted(picker_gallery), fixture_ids)
        self.assertEqual(len(picker_gallery), 11)
        self.assertTrue(all(t.get("has_vmi_fixture") for t in gallery))
        dsl_ids = [t["id"] for t in gallery if t.get("has_dsl")]
        self.assertEqual(dsl_ids, ["Q-VMI-01"])
        self.assertIn("Q-VMI-01", picker_gallery)
        self.assertIn("P-ID-01", picker_gallery)
        self.assertIn("P-BRC-02", picker_gallery)

    def test_picker_lists_l0_locked_ids_from_verification_matrix(self) -> None:
        l0 = expand_l0_ids()
        self.assertEqual(len(l0), 57)
        self.assertIn("Q-CI-CAST-00", l0)
        self.assertIn("Q-CI-CAST-15", l0)
        self.assertIn("Q-VMI-02", l0)
        self.assertIn("P-ID-03", l0)
        templates = list_templates()
        picker_ids = [t["id"] for t in templates]
        for bid in l0:
            self.assertIn(bid, picker_ids, msg=bid)
        extras = set(picker_ids) - set(l0)
        self.assertEqual(extras, {"TK-MHC-RED-01"})
        missing = [t for t in templates if t.get("fixture_missing")]
        self.assertTrue(missing)
        self.assertTrue(all(not t.get("has_vmi_fixture") for t in missing))

    def test_cli_templates_payload_shape(self) -> None:
        """cli.py templates / GET /api/templates consume this list."""
        rows = list_templates()
        self.assertGreaterEqual(len(rows), 57)
        for row in rows:
            self.assertIn("has_dsl", row)
            self.assertIn("has_vmi_fixture", row)
            if row.get("corpus") == "gallery":
                self.assertTrue(row["has_vmi_fixture"])
            if row.get("corpus") == "l0_locked":
                self.assertTrue(row.get("fixture_missing"))


class NoDslInferenceLabTest(unittest.TestCase):
    def test_blank_vmi_falls_back_to_pto_fixture(self) -> None:
        data = analyze(pattern_id="P-ID-01", vmi_source="", infer_paths=True)
        vmi = data["pattern"].get("vmi_source") or ""
        self.assertIn("func.func", vmi)
        self.assertFalse(data["has_dsl"])
        lab = data["inference_lab"]
        self.assertTrue(lab["ok"])
        self.assertTrue(lab["supported"])
        self.assertEqual(lab["slice"], "generic")
        self.assertNotIn("First slice is Q-VMI-01 only", lab.get("note") or "")

    def test_identity_fixture_has_real_tree_not_qvmi01_leaves(self) -> None:
        vmi = (TEMPLATES_DIR / "P-ID-01.pto").read_text()
        lab = build_inference_lab(vmi, pattern_id="P-ID-01")
        self.assertTrue(lab["ok"])
        self.assertTrue(lab["supported"])
        self.assertEqual(lab["slice"], "generic")
        self.assertIn("identity", lab["facts"]["obligation"])
        leaf_ids = [lf["id"] for lf in lab["leaves"]]
        self.assertTrue(leaf_ids)
        self.assertNotEqual(leaf_ids, ["vselr", "vdup", "e2b", "splat_vdup"])
        self.assertTrue(
            any("identity" in i for i in leaf_ids)
            or str(lab["facts"]["obligation"]).startswith("identity")
        )
        self.assertTrue(lab["tree"])
        self.assertEqual(lab["tree"]["id"], "obligation")
        self.assertIn("per-pattern", lab["argument"])

    def test_expand_fixture_without_dsl_is_supported(self) -> None:
        data = analyze(pattern_id="P-BRC-02", infer_paths=True)
        self.assertFalse(data["has_dsl"])
        lab = data["inference_lab"]
        self.assertTrue(lab["ok"])
        self.assertTrue(lab["supported"])
        self.assertEqual(lab["pattern_id"], "P-BRC-02")
        self.assertEqual(lab["slice"], "generic")
        self.assertTrue(lab["leaves"])
        self.assertTrue(lab["argument"])
        self.assertNotIn("First slice is Q-VMI-01 only", lab.get("note") or "")
        specialized = {"vselr", "vdup", "e2b", "splat_vdup"}
        self.assertNotEqual(set(lf["id"] for lf in lab["leaves"]), specialized)

    def test_all_no_dsl_gallery_rows_attach_lab(self) -> None:
        templates = list_templates()
        no_dsl = [
            t
            for t in templates
            if t.get("corpus") == "gallery" and not t.get("has_dsl")
        ]
        self.assertEqual(len(no_dsl), 10)
        for row in no_dsl:
            data = analyze(pattern_id=row["id"], vmi_source="", infer_paths=True)
            self.assertFalse(data["has_dsl"], row["id"])
            vmi = data["pattern"].get("vmi_source") or ""
            self.assertTrue(vmi.strip(), msg=f"{row['id']} missing .pto VMI")
            lab = data["inference_lab"]
            self.assertTrue(lab["ok"], msg=row["id"])
            self.assertTrue(lab["supported"], msg=row["id"])
            self.assertEqual(lab["slice"], "generic", msg=row["id"])
            self.assertTrue(lab.get("tree"), msg=row["id"])
            self.assertTrue(lab.get("leaves"), msg=row["id"])

    def test_switching_away_from_qvmi01_does_not_keep_specialized_slice(self) -> None:
        first = analyze(pattern_id="Q-VMI-01", infer_paths=True)
        self.assertEqual(first["inference_lab"]["slice"], "Q-VMI-01")
        second = analyze(pattern_id="Q-VMI-03", vmi_source="", infer_paths=True)
        self.assertEqual(second["inference_lab"]["slice"], "generic")
        self.assertEqual(second["inference_lab"]["pattern_id"], "Q-VMI-03")
        self.assertNotEqual(
            [lf["id"] for lf in second["inference_lab"]["leaves"]],
            ["vselr", "vdup", "e2b", "splat_vdup"],
        )


class CorpusSearchHonestyTest(unittest.TestCase):
    def test_l0_missing_fixture_analyze_does_not_break(self) -> None:
        data = analyze(pattern_id="Q-VMI-02", vmi_source="", infer_paths=True)
        lab = data["inference_lab"]
        self.assertTrue(lab["ok"])
        self.assertTrue(lab["supported"])
        self.assertEqual(lab["slice"], "l0_locked")
        self.assertTrue(lab["facts"].get("fixture_missing"))
        self.assertEqual(lab["leaves"][0]["id"], "fixture_missing")
        self.assertNotIn("First slice is Q-VMI-01 only", lab.get("note") or "")

    def test_repo_has_no_fabricated_31_demo_file(self) -> None:
        """Guard: do not invent a 31-row file. L0 comes from verification_matrix."""
        self.assertFalse((EXPLORER / "demo_31.json").exists())
        patterns = json.loads((EXPLORER / "patterns.json").read_text())
        self.assertEqual(len(patterns["patterns"]), 11)
        self.assertEqual(len(expand_l0_ids()), 57)


if __name__ == "__main__":
    unittest.main()
