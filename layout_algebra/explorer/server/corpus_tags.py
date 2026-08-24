"""Seeded corpus tags for the Explorer Corpus / Groups page.

The JSON next to this package is the seed. UI overrides stay in
localStorage and never write back here, into C++, or the ISA catalog.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


EXPLORER_ROOT = Path(__file__).resolve().parents[1]
CORPUS_TAGS_PATH = EXPLORER_ROOT / "corpus_tags.json"

PATTERN_CLASSES: tuple[str, ...] = (
    "group_reduce",
    "group_bcast",
    "cvt_256",
    "pack_width",
    "nz_store",
    "dintlv",
    "hist",
    "swiglu",
    "elementwise",
    "quant_dequant",
)

RULE_IDS: tuple[str, ...] = tuple(f"R{i}" for i in range(10))

GALLERY_EXTRA_IDS: tuple[str, ...] = (
    "Q-VMI-01",
    "Q-VMI-03",
    "P-BRC-02",
    "P-ID-01",
    "P-INT-01",
    "P-GATH-01",
    "Q-CI-PT-01",
    "TK-MHC-RED-01",
)

SKIP_GALLERY_DUP_OF_31: tuple[str, ...] = ("P-RED-01", "P-PACK-02", "P-NZ-01")

# Remaining imported-31 families that still carry catalog L0 ids.
SEEDED_L0_OVERLAPS: tuple[str, ...] = (
    "AmaxPerBlockKernel",
    "RowMaxKernel",
    "B4ToB2CastKernel",
    "B4ToB1CastKernel",
    "B2ToB1CastKernel",
    "CastNd2nzKernel",
    "Fa4VsstbNzStoreKernel",
    "Fa2VsstbNzStoreKernel",
)

# Catalog overlaps allowed on the live-swap six (no pattern_class yet).
LIVE_SWAP_CATALOG_OVERLAPS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "DynamicBlockMxQuantGatherVfKernel": (("P-GATH-01",), ("R7",)),
    "QuantMaxVfKernel": (("P-QUANT-03",), ("R2", "R5", "R6")),
}


def _never(value: object) -> None:
    raise AssertionError(f"unhandled corpus tag variant: {value!r}")


def load_corpus_seed() -> dict[str, Any]:
    return json.loads(CORPUS_TAGS_PATH.read_text(encoding="utf-8"))


def group_key(pattern_class: str | None) -> str:
    if pattern_class is None:
        return "pending"
    if pattern_class in PATTERN_CLASSES:
        return pattern_class
    _never(pattern_class)
    return "pending"


def demo_rows(seed: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    data = seed if seed is not None else load_corpus_seed()
    return [row for row in data["rows"] if row.get("corpus") == "pto_vmi_demo"]


def gallery_rows(seed: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    data = seed if seed is not None else load_corpus_seed()
    return [row for row in data["rows"] if row.get("corpus") == "gallery"]


def corpus_payload() -> dict[str, Any]:
    seed = load_corpus_seed()
    demos = demo_rows(seed)
    gallery = gallery_rows(seed)
    pending = [row for row in demos if row.get("pattern_class") is None]
    return {
        **seed,
        "demo_count": len(demos),
        "gallery_count": len(gallery),
        "pending_count": len(pending),
        "pattern_classes": list(PATTERN_CLASSES),
        "picker_ids": [row["id"] for row in seed["rows"]],
    }
