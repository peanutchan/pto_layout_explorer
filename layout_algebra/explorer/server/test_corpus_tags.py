"""Lock the Corpus / Groups seed JSON (live demo_kernels.md 31 + gallery extras)."""

from __future__ import annotations

import unittest

from .corpus_tags import (
    DEMO_PATTERN_COUNTS,
    DEMO_PATTERN_MEMBERS,
    GALLERY_EXTRA_IDS,
    LIVE_SWAP_SEED,
    PATTERN_CLASSES,
    RULE_IDS,
    SEEDED_L0_OVERLAPS,
    SKIP_GALLERY_DUP_OF_31,
    corpus_payload,
    demo_rows,
    gallery_rows,
    group_key,
    load_corpus_seed,
)
from .pto_vmi_demos import (
    DEMO_FAMILIES,
    DROPPED_IMPORTED_FAMILIES,
    LIVE_SWAP_FAMILIES,
    VERIFIED_PICKS,
)


class CorpusSeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.seed = load_corpus_seed()
        cls.rows = list(cls.seed["rows"])
        cls.demos = demo_rows(cls.seed)
        cls.gallery = gallery_rows(cls.seed)
        cls.by_id = {row["id"]: row for row in cls.rows}

    def test_seed_has_31_live_demos_and_8_gallery_extras(self) -> None:
        self.assertEqual(len(self.demos), 31)
        self.assertEqual(len(self.gallery), 8)
        self.assertEqual(len(self.rows), 39)
        self.assertEqual([row["id"] for row in self.demos], list(DEMO_FAMILIES))
        self.assertEqual([row["id"] for row in self.gallery], list(GALLERY_EXTRA_IDS))

    def test_no_q_ci_pt_02_and_no_dropped_imported_families(self) -> None:
        ids = {row["id"] for row in self.rows}
        self.assertNotIn("Q-CI-PT-02", ids)
        for dropped in DROPPED_IMPORTED_FAMILIES:
            self.assertNotIn(dropped, ids)
        for extra in SKIP_GALLERY_DUP_OF_31:
            self.assertNotIn(extra, ids)

    def test_group_bcast_and_dintlv_empty_on_the_31(self) -> None:
        counts = {
            cls: sum(1 for row in self.demos if row["pattern_class"] == cls)
            for cls in PATTERN_CLASSES
        }
        self.assertEqual(counts, DEMO_PATTERN_COUNTS)
        self.assertEqual(counts["group_bcast"], 0)
        self.assertEqual(counts["dintlv"], 0)
        self.assertEqual(sum(counts.values()), 31)
        for cls, expected in DEMO_PATTERN_MEMBERS.items():
            got = tuple(
                row["id"] for row in self.demos if row["pattern_class"] == cls
            )
            self.assertEqual(set(got), set(expected), cls)

    def test_gallery_fills_group_bcast_and_dintlv(self) -> None:
        bcast = [row["id"] for row in self.gallery if row["pattern_class"] == "group_bcast"]
        dintlv = [row["id"] for row in self.gallery if row["pattern_class"] == "dintlv"]
        self.assertEqual(bcast, ["Q-VMI-01", "Q-VMI-03", "P-BRC-02"])
        self.assertEqual(dintlv, ["P-INT-01"])

    def test_live_swap_six_tags_from_pick_dsls(self) -> None:
        for fam, expected in LIVE_SWAP_SEED.items():
            row = self.by_id[fam]
            self.assertEqual(row["pattern_class"], expected["pattern_class"], fam)
            self.assertEqual(row["pick_file"], expected["pick_file"], fam)
            self.assertEqual(row["pick_file"], VERIFIED_PICKS[fam], fam)
            self.assertEqual(row["algebra_rules"], expected["algebra_rules"], fam)
            self.assertEqual(row["l0_ids"], expected["l0_ids"], fam)
            self.assertEqual(row["legal_site"], expected["legal_site"], fam)
            self.assertEqual(row["secondary_tags"], expected["secondary_tags"], fam)
            self.assertEqual(row["shape_note"], expected["shape_note"], fam)
            self.assertEqual(row["corpus"], "pto_vmi_demo", fam)
            self.assertNotEqual(row["legal_site"], "pending", fam)
            if "note" in expected:
                self.assertEqual(row.get("note"), expected["note"], fam)

    def test_catalog_mapped_families_are_10(self) -> None:
        """Lost P-QUANT-01 with FlatQuant; gained P-GATH-01 and P-QUANT-03."""
        self.assertEqual(len(SEEDED_L0_OVERLAPS), 10)
        mapped = [row["id"] for row in self.demos if row["l0_ids"]]
        self.assertEqual(set(mapped), set(SEEDED_L0_OVERLAPS))
        for fam in SEEDED_L0_OVERLAPS:
            row = self.by_id[fam]
            self.assertTrue(row["l0_ids"], fam)
            self.assertTrue(row["algebra_rules"], fam)

    def test_payload_and_pattern_class_switch_are_exhaustive(self) -> None:
        payload = corpus_payload()
        self.assertEqual(payload["demo_count"], 31)
        self.assertEqual(payload["gallery_count"], 8)
        self.assertEqual(payload["pending_count"], 0)
        self.assertEqual(payload["pattern_classes"], list(PATTERN_CLASSES))
        self.assertEqual([r["id"] for r in payload["rules"]], list(RULE_IDS))
        self.assertNotIn("Q-CI-PT-02", payload["picker_ids"])
        for row in self.rows:
            key = group_key(row["pattern_class"])
            if row["corpus"] == "pto_vmi_demo":
                self.assertIn(key, DEMO_PATTERN_COUNTS)
                self.assertNotEqual(key, "pending")
            elif row["pattern_class"] is None:
                self.assertEqual(key, "pending")
            else:
                self.assertEqual(key, row["pattern_class"])

    def test_picker_id_is_the_family_name(self) -> None:
        for row in self.rows:
            self.assertEqual(row["id"], row["family"])
        self.assertEqual(set(LIVE_SWAP_FAMILIES), set(LIVE_SWAP_SEED))


if __name__ == "__main__":
    unittest.main()
