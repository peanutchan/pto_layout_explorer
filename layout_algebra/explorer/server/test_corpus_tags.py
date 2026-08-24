"""Lock the Corpus / Groups seed JSON (live demo_kernels.md 31 + gallery extras)."""

from __future__ import annotations

import unittest

from .corpus_tags import (
    GALLERY_EXTRA_IDS,
    LIVE_SWAP_CATALOG_OVERLAPS,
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
from .pto_vmi_demos import DEMO_FAMILIES, DROPPED_IMPORTED_FAMILIES, LIVE_SWAP_FAMILIES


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
        self.assertEqual({row["id"] for row in self.demos}, set(DEMO_FAMILIES))
        self.assertEqual([row["id"] for row in self.gallery], list(GALLERY_EXTRA_IDS))

    def test_no_q_ci_pt_02_and_no_dropped_imported_families(self) -> None:
        ids = {row["id"] for row in self.rows}
        self.assertNotIn("Q-CI-PT-02", ids)
        for dropped in DROPPED_IMPORTED_FAMILIES:
            self.assertNotIn(dropped, ids)
        for extra in SKIP_GALLERY_DUP_OF_31:
            self.assertNotIn(extra, ids)

    def test_group_bcast_and_dintlv_empty_on_the_31(self) -> None:
        demo_classes = {row["pattern_class"] for row in self.demos}
        self.assertNotIn("group_bcast", demo_classes)
        self.assertNotIn("dintlv", demo_classes)
        self.assertEqual(
            [row["id"] for row in self.demos if row["pattern_class"] == "group_bcast"],
            [],
        )
        self.assertEqual(
            [row["id"] for row in self.demos if row["pattern_class"] == "dintlv"],
            [],
        )

    def test_gallery_fills_group_bcast_and_dintlv(self) -> None:
        bcast = [row["id"] for row in self.gallery if row["pattern_class"] == "group_bcast"]
        dintlv = [row["id"] for row in self.gallery if row["pattern_class"] == "dintlv"]
        self.assertEqual(bcast, ["Q-VMI-01", "Q-VMI-03", "P-BRC-02"])
        self.assertEqual(dintlv, ["P-INT-01"])

    def test_live_swap_six_stay_untagged(self) -> None:
        for fam in LIVE_SWAP_FAMILIES:
            row = self.by_id[fam]
            self.assertIsNone(row["pattern_class"], fam)
            self.assertEqual(row["legal_site"], "pending", fam)
            self.assertIsNone(row["pick_file"], fam)
            self.assertEqual(row["secondary_tags"], [], fam)
            self.assertEqual(row["corpus"], "pto_vmi_demo", fam)

    def test_live_swap_do_not_invent_rules_except_known_catalog(self) -> None:
        for fam in LIVE_SWAP_FAMILIES:
            row = self.by_id[fam]
            allowed = LIVE_SWAP_CATALOG_OVERLAPS.get(fam)
            if allowed is None:
                self.assertEqual(row["algebra_rules"], [], fam)
                self.assertEqual(row["l0_ids"], [], fam)
                continue
            l0, rules = allowed
            self.assertEqual(tuple(row["l0_ids"]), l0, fam)
            self.assertEqual(tuple(row["algebra_rules"]), rules, fam)

    def test_remaining_seeded_l0_overlaps(self) -> None:
        """8 leftover mapped families from the imported 31; FlatQuant/P-QUANT-01 dropped."""
        self.assertEqual(len(SEEDED_L0_OVERLAPS), 8)
        for fam in SEEDED_L0_OVERLAPS:
            row = self.by_id[fam]
            self.assertTrue(row["l0_ids"], fam)
            self.assertIsNotNone(row["pattern_class"], fam)
            self.assertNotEqual(row["legal_site"], "pending", fam)

    def test_payload_and_pattern_class_switch_are_exhaustive(self) -> None:
        payload = corpus_payload()
        self.assertEqual(payload["demo_count"], 31)
        self.assertEqual(payload["gallery_count"], 8)
        self.assertEqual(payload["pending_count"], 6)
        self.assertEqual(payload["pattern_classes"], list(PATTERN_CLASSES))
        self.assertEqual(payload["rules"][0]["id"], "R0")
        self.assertEqual([r["id"] for r in payload["rules"]], list(RULE_IDS))
        self.assertNotIn("Q-CI-PT-02", payload["picker_ids"])
        seen: set[str] = set()
        for row in self.rows:
            key = group_key(row["pattern_class"])
            if row["pattern_class"] is None:
                self.assertEqual(key, "pending")
            else:
                self.assertEqual(key, row["pattern_class"])
            seen.add(key)
        self.assertIn("pending", seen)
        self.assertIn("group_reduce", seen)
        self.assertIn("group_bcast", seen)

    def test_picker_id_is_the_family_name(self) -> None:
        for row in self.rows:
            self.assertEqual(row["id"], row["family"])


if __name__ == "__main__":
    unittest.main()
