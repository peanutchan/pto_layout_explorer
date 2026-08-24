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

# Catalog-mapped families on the live 31 (lost P-QUANT-01; gained P-GATH-01, P-QUANT-03).
SEEDED_L0_OVERLAPS: tuple[str, ...] = (
    "AmaxPerBlockKernel",
    "RowMaxKernel",
    "B4ToB2CastKernel",
    "B4ToB1CastKernel",
    "B2ToB1CastKernel",
    "CastNd2nzKernel",
    "Fa4VsstbNzStoreKernel",
    "Fa2VsstbNzStoreKernel",
    "DynamicBlockMxQuantGatherVfKernel",
    "QuantMaxVfKernel",
)

LIVE_SWAP_SEED: dict[str, dict[str, object]] = {
    "confusionSoftmaxGradArKernel": {
        "pattern_class": "group_reduce",
        "pick_file": "confusionSoftmaxGradArKernel_case0_fp32_fp32_64_128.py",
        "algebra_rules": [],
        "l0_ids": [],
        "legal_site": "row vcadd then vbrc subtract",
    },
    "DynamicBlockMxQuantGatherVfKernel": {
        "pattern_class": "group_reduce",
        "pick_file": "DynamicBlockMxQuantGatherVfKernel_case0_fp16_u8_2.py",
        "algebra_rules": ["R7"],
        "l0_ids": ["P-GATH-01"],
        "legal_site": "vselr vs vgather* vs materialize under index reuse",
    },
    "MergeModeKernel": {
        "pattern_class": "elementwise",
        "pick_file": "MergeModeKernel_case0_fp32_fp32_32_1020.py",
        "algebra_rules": [],
        "l0_ids": [],
        "legal_site": "tail vsel keeps inactive lanes (MODE_MERGING)",
    },
    "GeluDynamicQuantWorkspaceKernel": {
        "pattern_class": "group_reduce",
        "pick_file": "GeluDynamicQuantWorkspaceKernel_case0_fp32_fp32_32_64.py",
        "algebra_rules": [],
        "l0_ids": [],
        "legal_site": "vcmax of abs(x*scale) then vbrc + vmax(prevMax)",
    },
    "VFProcessSwigluVfKernel": {
        "pattern_class": "swiglu",
        "pick_file": "VFProcessSwigluVfKernel_case0_fp16_fp16_128_64.py",
        "algebra_rules": [],
        "l0_ids": [],
        "legal_site": "contiguous silu(x0)*x1 keep-live",
    },
    "QuantMaxVfKernel": {
        "pattern_class": "quant_dequant",
        "pick_file": "QuantMaxVfKernel_case0_fp32_fp8_2048.py",
        "algebra_rules": ["R2", "R5", "R6"],
        "l0_ids": ["P-QUANT-03"],
        "legal_site": "quant max/reduce/convert path; separate reduction and width-morph costs",
    },
}

DEMO_PATTERN_COUNTS: dict[str, int] = {
    "group_reduce": 6,
    "group_bcast": 0,
    "cvt_256": 1,
    "pack_width": 2,
    "nz_store": 4,
    "dintlv": 0,
    "hist": 2,
    "swiglu": 3,
    "elementwise": 8,
    "quant_dequant": 5,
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
