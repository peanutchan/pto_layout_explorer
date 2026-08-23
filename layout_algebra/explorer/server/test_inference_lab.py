"""Q-VMI-01 inference-lab unit tests (no PTOAS binary required)."""

from __future__ import annotations

import unittest
from pathlib import Path

from .inference_lab import build_inference_lab, load_fixture_pick
from .pipeline import analyze

EXPLORER = Path(__file__).resolve().parents[1]
QVMI = EXPLORER / "templates" / "Q-VMI-01.pto"


class InferenceLabQVMI01Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.vmi = QVMI.read_text()
        cls.lab = build_inference_lab(cls.vmi, pattern_id="Q-VMI-01", G=8, dtype="bf16")

    def test_lab_is_supported_for_qvmi01(self) -> None:
        self.assertTrue(self.lab["ok"])
        self.assertTrue(self.lab["supported"])
        self.assertEqual(self.lab["pattern_id"], "Q-VMI-01")

    def test_other_fixture_is_generic_not_qvmi01_only(self) -> None:
        other = build_inference_lab(self.vmi, pattern_id="P-BRC-02")
        self.assertTrue(other["ok"])
        self.assertTrue(other["supported"])
        self.assertEqual(other["slice"], "generic")
        self.assertNotIn("First slice is Q-VMI-01 only", other.get("note") or "")
        leaf_ids = [lf["id"] for lf in other["leaves"]]
        self.assertNotEqual(leaf_ids, ["vselr", "vdup", "e2b", "splat_vdup"])

    def test_expand_needed_and_compact_group_source(self) -> None:
        facts = self.lab["facts"]
        self.assertTrue(facts["expand_needed"])
        self.assertEqual(facts["source_kind"], "compact_group")
        self.assertTrue(facts["producer_is_grouped_reduce"])
        self.assertFalse(facts["consumer_is_vcgmax"])
        self.assertEqual(facts["residency"], "keeplive")
        self.assertEqual(facts["compact_vl"], 8)
        self.assertEqual(facts["expanded_vl"], 256)

    def test_expand_site_pinned_to_grouped_vbrc(self) -> None:
        site = self.lab["site"]["expand"]
        self.assertIsNotNone(site)
        self.assertEqual(site["op"], "pto.vmi.vbrc")
        self.assertEqual(site["ssa"], "%scale_vec")
        self.assertGreaterEqual(site["line"], 60)
        consumers = self.lab["site"]["consumers"]
        self.assertTrue(any(c["op"] == "pto.vmi.vdiv" for c in consumers))

    def test_legal_leaves_are_vselr_and_vdup_only(self) -> None:
        by_id = {lf["id"]: lf for lf in self.lab["leaves"]}
        self.assertTrue(by_id["vselr"]["legal"])
        self.assertTrue(by_id["vdup"]["legal"])
        self.assertFalse(by_id["e2b"]["legal"])
        self.assertIn("another rule", by_id["e2b"]["why"])
        self.assertFalse(by_id["splat_vdup"]["legal"])
        self.assertIn("not a splat", by_id["splat_vdup"]["why"])

    def test_does_not_enumerate_schedule_dump(self) -> None:
        ids = [lf["id"] for lf in self.lab["leaves"]]
        self.assertEqual(ids, ["vselr", "vdup", "e2b", "splat_vdup"])
        blob = self.lab["argument"] + str(self.lab["pick"])
        self.assertNotIn("masked_recompute", blob)
        self.assertNotIn("Compact(8) -> Expand", blob)
        self.assertNotIn("auto_stagesplit", ids)

    def test_ptoas_pick_is_vselr_from_override(self) -> None:
        pick = load_fixture_pick("Q-VMI-01")
        self.assertIsNotNone(pick)
        self.assertEqual(pick["preferred_expand"], "vselr")
        self.assertFalse(pick["materialize_boundary"])
        self.assertEqual(self.lab["pick"]["leaf_id"], "vselr")
        picked = [lf for lf in self.lab["leaves"] if lf["ptoas_pick"]]
        self.assertEqual([lf["id"] for lf in picked], ["vselr"])

    def test_rooftop_and_residual_are_labeled_stub(self) -> None:
        for lf in self.lab["leaves"]:
            if lf["legal"]:
                self.assertTrue(lf["rooftop"]["stub"])
                self.assertIsNotNone(lf["rooftop"]["total"])
                self.assertGreater(len(lf["rooftop"]["terms"]), 0)
                self.assertTrue(all(t["stub"] for t in lf["rooftop"]["terms"]))
        self.assertTrue(self.lab["residual"]["stub"])
        self.assertIsNone(self.lab["residual"]["exact_ca"])
        self.assertIn("STUB", self.lab["stub_banner"])

    def test_three_layers_are_named(self) -> None:
        layers = self.lab["layers"]
        self.assertIn("Legal", layers["A"])
        self.assertIn("rooftop", layers["B"].lower())
        self.assertIn("residual", layers["C"].lower())

    def test_analyze_attaches_lab(self) -> None:
        data = analyze(pattern_id="Q-VMI-01", infer_paths=True)
        lab = data["inference_lab"]
        self.assertTrue(lab["ok"])
        self.assertEqual(lab["pick"]["leaf_id"], "vselr")
        self.assertIn("inference_lab", data["note"])


if __name__ == "__main__":
    unittest.main()
