"""pto-vmi demo kernel families for the Explorer picker.

Source of truth: the live ``docs/demo_kernels.md`` 31 on 2026-08-24
(not the earlier imported list, not ``L0_locked_ids``).

DSL is resolved at runtime from ``PTO_VMI_ROOT`` (default
``/home/happybot/projects/pto-vmi``) → ``dsl/<Family>/<picked>.py``.
Optional override: ``templates_dsl/<Family>.py`` in this repo.
Do not invent families or drop any of the 31.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

EXPLORER_ROOT = Path(__file__).resolve().parents[1]
DSL_TEMPLATES_DIR = EXPLORER_ROOT / "templates_dsl"
TEMPLATES_DIR = EXPLORER_ROOT / "templates"

DEFAULT_PTO_VMI_ROOT = Path("/home/happybot/projects/pto-vmi")

# Live demo_kernels.md 31 (2026-08-24) — exact picker / seed order.
# Do not invent, do not drop.
DEMO_FAMILIES: tuple[str, ...] = (
    "AmaxPerBlockKernel",
    "AntiQuantComputeNKMxNz",
    "AntiQuantPerChannelKernel",
    "AntiMxQuantDequantKernel",
    "AntiquantVFImplW8D64Kernel",
    "B4ToB2CastKernel",
    "B4ToB1CastKernel",
    "B2ToB1CastKernel",
    "CrossEntropyLossFullLoadKernel",
    "CastNd2nzKernel",
    "clippedSwigluKernel",
    "DintlvCmpHistVfKernel",
    "ComputeGeluTanhKernel",
    "confusionSoftmaxGradArKernel",
    "DynamicBlockMxQuantGatherVfKernel",
    "ExpertTokenHistVfKernel",
    "FakeQuantMinMaxArgsKernel",
    "SiluGradKernel",
    "MergeModeKernel",
    "GeluDynamicQuantWorkspaceKernel",
    "SigmoidGradKernel",
    "VFProcessSwigluVfKernel",
    "QuantMaxVfKernel",
    "RowMaxKernel",
    "SoftmaxGradKernel",
    "VFSwiGluKernel",
    "SigmoidHalfKernel",
    "SwishHalfKernel",
    "GroupNormSwishGradUnalignVfKernel",
    "Fa4VsstbNzStoreKernel",
    "Fa2VsstbNzStoreKernel",
)

# Dropped from the earlier imported 31. Do not put these back in the picker.
DROPPED_IMPORTED_FAMILIES: tuple[str, ...] = (
    "ActMinMaxClamp",
    "DynamicMxQuantVfKernel",
    "ScaleVfKernel",
    "ScalarAxpyKernel",
    "VFProcessSwigluVfQuantKernel",
    "FlatQuantExpMaxDintlvB16VfKernel",
)

# Live-swap families: picker ids only. Do not invent pick files or tags.
LIVE_SWAP_FAMILIES: tuple[str, ...] = (
    "confusionSoftmaxGradArKernel",
    "DynamicBlockMxQuantGatherVfKernel",
    "MergeModeKernel",
    "GeluDynamicQuantWorkspaceKernel",
    "VFProcessSwigluVfKernel",
    "QuantMaxVfKernel",
)

# Verified representative files on pto-b10 (prefer *_real_*, else case1, else case0).
VERIFIED_PICKS: dict[str, str] = {
    "AmaxPerBlockKernel": "AmaxPerBlockKernel_case0_bf16_fp32_32_128.py",
    "AntiQuantComputeNKMxNz": "AntiQuantComputeNKMxNz_case0_u8_u8_32_512.py",
    "AntiQuantPerChannelKernel": "AntiQuantPerChannelKernel_case0_fp32_fp16_32_64.py",
    "AntiMxQuantDequantKernel": "AntiMxQuantDequantKernel_case0_fp8_fp32_32_256.py",
    "AntiquantVFImplW8D64Kernel": "AntiquantVFImplW8D64Kernel_case0_fp32_fp32_256.py",
    "B4ToB2CastKernel": "B4ToB2CastKernel_case0_fp32_fp16_32_128.py",
    "B4ToB1CastKernel": "B4ToB1CastKernel_case1_fp32_i8_32_128.py",
    "B2ToB1CastKernel": "B2ToB1CastKernel_case1_fp16_i8_32_128.py",
    "CrossEntropyLossFullLoadKernel": "CrossEntropyLossFullLoadKernel_case0_fp32_fp32_32_64.py",
    "CastNd2nzKernel": "CastNd2nzKernel_case1_fp32_fp16_32_128.py",
    "clippedSwigluKernel": "clippedSwigluKernel_case0_fp16_fp16_32_128.py",
    "DintlvCmpHistVfKernel": "DintlvCmpHistVfKernel_case0_u8_u16_256.py",
    "ComputeGeluTanhKernel": "ComputeGeluTanhKernel_case1_fp32_fp32_32_64.py",
    "confusionSoftmaxGradArKernel": "confusionSoftmaxGradArKernel_case0_fp32_fp32_64_128.py",
    "DynamicBlockMxQuantGatherVfKernel": "DynamicBlockMxQuantGatherVfKernel_case0_fp16_u8_2.py",
    "ExpertTokenHistVfKernel": "ExpertTokenHistVfKernel_case1_u8_u32_256.py",
    "FakeQuantMinMaxArgsKernel": "FakeQuantMinMaxArgsKernel_case0_fp32_fp32_32_64.py",
    "SiluGradKernel": "SiluGradKernel_case0_fp16_fp16_128_64.py",
    "MergeModeKernel": "MergeModeKernel_case0_fp32_fp32_32_1020.py",
    "GeluDynamicQuantWorkspaceKernel": "GeluDynamicQuantWorkspaceKernel_case0_fp32_fp32_32_64.py",
    "SigmoidGradKernel": "SigmoidGradKernel_case0_fp16_fp16_128_64.py",
    "VFProcessSwigluVfKernel": "VFProcessSwigluVfKernel_case0_fp16_fp16_128_64.py",
    "QuantMaxVfKernel": "QuantMaxVfKernel_case0_fp32_fp8_2048.py",
    "RowMaxKernel": "RowMaxKernel_case0_fp32_fp32_128_64.py",
    "SoftmaxGradKernel": "SoftmaxGradKernel_case1_fp32_fp32_128_64.py",
    "VFSwiGluKernel": "VFSwiGluKernel_case1_fp16_fp16_128_128.py",
    "SigmoidHalfKernel": "SigmoidHalfKernel_case0_fp16_fp16_128_128.py",
    "SwishHalfKernel": "SwishHalfKernel_case0_fp16_fp16_128_128.py",
    "GroupNormSwishGradUnalignVfKernel": "GroupNormSwishGradUnalignVfKernel_case0_fp32_fp32_128.py",
    "Fa4VsstbNzStoreKernel": "Fa4VsstbNzStoreKernel_case0_fp32_fp16_128_64.py",
    "Fa2VsstbNzStoreKernel": "Fa2VsstbNzStoreKernel_case0_fp32_fp16_128_64.py",
}

DEMO_FAMILY_SET = frozenset(DEMO_FAMILIES)
if len(DEMO_FAMILIES) != 31:
    raise AssertionError(f"expected 31 pto-vmi demo families, got {len(DEMO_FAMILIES)}")
if set(DEMO_FAMILIES) & set(DROPPED_IMPORTED_FAMILIES):
    raise AssertionError("live 31 still contains a dropped imported family")
if set(LIVE_SWAP_FAMILIES) - DEMO_FAMILY_SET:
    raise AssertionError("live-swap families missing from DEMO_FAMILIES")
if set(DEMO_FAMILIES) != set(VERIFIED_PICKS):
    raise AssertionError("DEMO_FAMILIES and VERIFIED_PICKS are out of sync")


def _never(value: object) -> None:
    raise AssertionError(f"unhandled pto-vmi demo variant: {value!r}")


def pto_vmi_root() -> Path:
    raw = os.environ.get("PTO_VMI_ROOT", "")
    if raw.strip():
        return Path(raw)
    return DEFAULT_PTO_VMI_ROOT


def is_demo_family(pattern_id: str) -> bool:
    return pattern_id in DEMO_FAMILY_SET


def pick_dsl_file(family_dir: Path, family: str) -> Path | None:
    """Prefer verified pick, else *_real_*, else *case1*, else *case0*, else first .py."""
    if not family_dir.is_dir():
        return None
    verified = VERIFIED_PICKS.get(family)
    if verified:
        chosen = family_dir / verified
        if chosen.is_file():
            return chosen
    pys = sorted(
        p
        for p in family_dir.glob("*.py")
        if p.is_file() and not p.name.startswith("_")
    )
    if not pys:
        return None
    for key in ("_real_", "case1", "case0", ""):
        hits = [p for p in pys if (key in p.name if key else True)]
        if hits:
            return hits[0]
    _never(family)
    return None


def resolve_dsl_path(family: str, *, root: Path | None = None) -> Path | None:
    """Local ``templates_dsl/<Family>.py`` override, else pto-vmi picked file."""
    override = DSL_TEMPLATES_DIR / f"{family}.py"
    if override.is_file():
        return override
    if not is_demo_family(family):
        return None
    return pick_dsl_file((root or pto_vmi_root()) / "dsl" / family, family)


def load_dsl_source(family: str, *, root: Path | None = None) -> str:
    path = resolve_dsl_path(family, root=root)
    if path is None:
        return ""
    return path.read_text()


def demo_pattern(family: str, *, root: Path | None = None) -> dict[str, Any] | None:
    if not is_demo_family(family):
        return None
    dsl = load_dsl_source(family, root=root)
    path = resolve_dsl_path(family, root=root)
    vmi_path = TEMPLATES_DIR / f"{family}.pto"
    return {
        "id": family,
        "title": f"pto-vmi demo · {family}",
        "rules": [],
        "family": "pto_vmi_demo",
        "dtype": "f32",
        "G": 8,
        "logical_ir": "",
        "layout_space": "pto-vmi demo",
        "paths": [],
        "dsl_source": dsl,
        "source_kind": "pto_dsl_python" if dsl.strip() else "pto_vmi_demo",
        "corpus": "pto_vmi_demo",
        "fixture_missing": False,
        "dsl_path": str(path) if path else None,
        "has_vmi_fixture": vmi_path.is_file(),
    }


def demo_picker_row(family: str, *, root: Path | None = None) -> dict[str, Any]:
    path = resolve_dsl_path(family, root=root)
    dsl = path.read_text() if path and path.is_file() else ""
    vmi_path = TEMPLATES_DIR / f"{family}.pto"
    return {
        "id": family,
        "title": f"pto-vmi demo · {family}",
        "family": "pto_vmi_demo",
        "rules": [],
        "dtype": "f32",
        "G": 8,
        "layout_space": "pto-vmi demo",
        "n_paths": 0,
        "n_legal": 0,
        "cost_model_best_id": None,
        "default_slots": [],
        "has_dsl": bool(dsl.strip()),
        "has_vmi_fixture": vmi_path.is_file(),
        "source_kind": "pto_dsl_python" if dsl.strip() else "pto_vmi_demo",
        "corpus": "pto_vmi_demo",
        "l0_locked": False,
        "fixture_missing": False,
        "dsl_path": str(path) if path else None,
    }
