#!/usr/bin/env python3
"""Compile + ACL-launch a wave-1 expand cell under ``msprof op simulator``.

Pattern mirrors ``examples/ascend/vmi/topk_gate/run_topk_gate_msprof.py``:
compile TileLang→.so (torch_npu stubbed), then ACL ctypes launch (no device).

Usage:
  # compile only
  python3 scripts/run_wave1_sim.py --cell per_block__compact_st_brc_e2b_ld__G8 --compile-only

  # under opsim (via sim_dsl.sh):
  bash $PTOAS_ROOT/scripts/sim_dsl.sh --output heatmaps/opsim/<cell> \\
    scripts/run_wave1_sim.py -- --cell <cell> --so heatmaps/opsim/<cell>.so

  # or wrapper:
  bash scripts/run_wave1_ca.sh --cell per_block__compact_st_brc_e2b_ld__G8
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

from variants.expand_paths import (  # noqa: E402
    MX,
    VL,
    build_expand_kernel,
    describe_cell,
    parse_cell_id,
)

ACL_MEM_MALLOC_HUGE_FIRST = 0
ACL_MEMCPY_HOST_TO_DEVICE = 1
ACL_MEMCPY_DEVICE_TO_HOST = 2


def stub_torch_npu() -> None:
    os.environ.setdefault("TORCH_DEVICE_BACKEND_AUTOLOAD", "0")
    import torch

    try:
        import torch_npu  # noqa: F401
        return
    except Exception:
        pass
    torch.utils.rename_privateuse1_backend("npu")
    if "torch_npu" not in sys.modules:
        sys.modules["torch_npu"] = types.ModuleType("torch_npu")
    try:
        from tilelang.ascend import torch_exchange as te

        te.install_torch_npu_stream_exchange = lambda: False
    except Exception:
        pass


def load_acl():
    lib = ctypes.CDLL("libascendcl.so")
    lib.aclInit.argtypes = [ctypes.c_char_p]
    lib.aclInit.restype = ctypes.c_int
    lib.aclFinalize.argtypes = []
    lib.aclFinalize.restype = ctypes.c_int
    lib.aclrtSetDevice.argtypes = [ctypes.c_int]
    lib.aclrtSetDevice.restype = ctypes.c_int
    lib.aclrtResetDevice.argtypes = [ctypes.c_int]
    lib.aclrtResetDevice.restype = ctypes.c_int
    lib.aclrtCreateStream.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.aclrtCreateStream.restype = ctypes.c_int
    lib.aclrtDestroyStream.argtypes = [ctypes.c_void_p]
    lib.aclrtDestroyStream.restype = ctypes.c_int
    lib.aclrtMalloc.argtypes = [
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_size_t,
        ctypes.c_int,
    ]
    lib.aclrtMalloc.restype = ctypes.c_int
    lib.aclrtFree.argtypes = [ctypes.c_void_p]
    lib.aclrtFree.restype = ctypes.c_int
    lib.aclrtMemcpy.argtypes = [
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_int,
    ]
    lib.aclrtMemcpy.restype = ctypes.c_int
    lib.aclrtSynchronizeStream.argtypes = [ctypes.c_void_p]
    lib.aclrtSynchronizeStream.restype = ctypes.c_int
    return lib


def check_acl(rc: int, what: str) -> None:
    if rc != 0:
        raise RuntimeError(f"{what} failed with acl error code {rc}")


def _install_pto_compile_patch() -> None:
    """Reuse topk_gate vecscope patch + rewrite wave1 ``pid``/``tile`` for-loops."""
    # scripts/ → layout_algebra → ascend → docs → tilelang-deepseek
    topk = (
        Path(__file__).resolve().parents[4]
        / "examples"
        / "ascend"
        / "vmi"
        / "topk_gate"
    )
    if str(topk) not in sys.path:
        sys.path.insert(0, str(topk))
    from pto_compile_patch import (  # type: ignore
        _range_for_to_pto_for,
        install_pto_compile_patch,
    )
    from tilelang.jit.adapter import libgen

    install_pto_compile_patch()

    # Extend patch: wave-1 kernels use `for pid` / `for tile` serial loops.
    if getattr(libgen.LibraryGenerator, "_wave1_pid_tile_patched", False):
        return
    _orig = libgen.LibraryGenerator._compile_ptodsl_source_to_pto

    def _patched(ptodsl_source, kernel_name, src_path, out_path):
        fixed = ptodsl_source
        for var in ("pid", "tile"):
            fixed = _range_for_to_pto_for(fixed, var)
            for ssa in sorted(
                set(__import__("re").findall(rf"\bfor ({var}_\d+) in range\(", fixed)),
                key=lambda s: int(s.split("_")[1]),
            ):
                fixed = _range_for_to_pto_for(fixed, ssa)
        return _orig(fixed, kernel_name, src_path, out_path)

    libgen.LibraryGenerator._compile_ptodsl_source_to_pto = staticmethod(_patched)
    libgen.LibraryGenerator._wave1_pid_tile_patched = True


def compile_and_export(cell_id: str, so_out: Path, *, m: int, n: int):
    stub_torch_npu()
    os.environ.setdefault("TILELANG_DISABLE_CACHE", "1")
    try:
        ctypes.CDLL("libruntime.so", mode=ctypes.RTLD_GLOBAL)
    except OSError:
        pass

    _install_pto_compile_patch()

    from tilelang.jit.adapter import libgen

    _load = libgen.LibraryGenerator.load_lib

    def _load_optional(self, *args, **kwargs):
        try:
            return _load(self, *args, **kwargs)
        except OSError as e:
            if "rtFunctionRegister" not in str(e):
                raise
            return None

    libgen.LibraryGenerator.load_lib = _load_optional

    mode, path, G = parse_cell_id(cell_id)
    factory = build_expand_kernel(mode, path, G, m=m, n=n)
    compiled = factory()
    so_out.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(compiled, "adapter") and getattr(compiled.adapter, "libpath", None):
        shutil.copy2(compiled.adapter.libpath, so_out)
    elif hasattr(compiled, "export_library"):
        compiled.export_library(str(so_out))
    else:
        raise RuntimeError(f"cannot export compiled kernel: {type(compiled)}")
    meta = dict(getattr(factory, "_wave1_meta", {}) or {})
    meta["kind"] = getattr(factory, "_wave1_kind", "?")
    meta["shape"] = getattr(factory, "_wave1_shape", {})
    meta_path = so_out.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    return compiled, meta


def _bf16_bytes(arr_f32: np.ndarray) -> np.ndarray:
    # pack float32 → bfloat16 (truncate mantissa): high 16 bits of f32
    f32 = np.asarray(arr_f32, dtype=np.float32)
    u32 = f32.view(np.uint32)
    return (u32 >> 16).astype(np.uint16)


def run_acl(cell_id: str, so_path: Path, *, m: int, n: int) -> dict:
    mode, path, G = parse_cell_id(cell_id)
    desc = describe_cell(mode, path, G)
    n_sf = n // MX
    rng = np.random.RandomState(0)

    ctypes.CDLL("libruntime.so", mode=ctypes.RTLD_GLOBAL)
    lib = ctypes.CDLL(str(so_path.resolve()))
    if hasattr(lib, "init"):
        lib.init.restype = ctypes.c_int
        check_acl(lib.init(), "kernel init")
    call = lib.call
    call.restype = ctypes.c_int

    acl = load_acl()
    check_acl(acl.aclInit(None), "aclInit")
    check_acl(acl.aclrtSetDevice(0), "aclrtSetDevice")
    stream = ctypes.c_void_p()
    devs: list[ctypes.c_void_p] = []
    try:
        check_acl(acl.aclrtCreateStream(ctypes.byref(stream)), "aclrtCreateStream")

        if mode == "cast_back":
            x_q = rng.randint(0, 255, size=(m, n), dtype=np.uint8)
            x_sf = rng.randint(0, 255, size=(m, n_sf), dtype=np.uint8)
            out = np.zeros((m, n), dtype=np.uint16)
            host = [x_q, x_sf, out]
        else:
            x_f = rng.randn(m, n).astype(np.float32) * 0.1
            x = _bf16_bytes(x_f)
            x_q = np.zeros((m, n), dtype=np.uint8)
            x_sf = np.zeros((m, n_sf), dtype=np.uint8)
            host = [x, x_q, x_sf]

        for h in host:
            d = ctypes.c_void_p()
            check_acl(
                acl.aclrtMalloc(ctypes.byref(d), h.nbytes, ACL_MEM_MALLOC_HUGE_FIRST),
                "aclrtMalloc",
            )
            check_acl(
                acl.aclrtMemcpy(
                    d,
                    h.nbytes,
                    h.ctypes.data_as(ctypes.c_void_p),
                    h.nbytes,
                    ACL_MEMCPY_HOST_TO_DEVICE,
                ),
                "H2D",
            )
            devs.append(d)

        start = time.perf_counter()
        rc = call(devs[0], devs[1], devs[2], stream)
        if rc != 0:
            raise RuntimeError(f"kernel call returned {rc}")
        check_acl(acl.aclrtSynchronizeStream(stream), "sync")
        launch_s = time.perf_counter() - start

        # D2H last buffer (outputs)
        out_host = host[-1] if mode == "cast_back" else host[1]
        check_acl(
            acl.aclrtMemcpy(
                out_host.ctypes.data_as(ctypes.c_void_p),
                out_host.nbytes,
                devs[-1] if mode == "cast_back" else devs[1],
                out_host.nbytes,
                ACL_MEMCPY_DEVICE_TO_HOST,
            ),
            "D2H",
        )
    finally:
        for d in devs:
            if d.value:
                acl.aclrtFree(d)
        if stream.value:
            acl.aclrtDestroyStream(stream)
        acl.aclrtResetDevice(0)
        acl.aclFinalize()

    elems = m * n
    print(
        f"PASS cell={cell_id} m={m} n={n} G={G} path={path} "
        f"elems={elems} launch={launch_s:.3f}s so={so_path}"
    )
    return {
        "cell_id": cell_id,
        "elems": elems,
        "launch_s": launch_s,
        "desc": desc,
        "m": m,
        "n": n,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cell", required=True)
    p.add_argument("--so", type=Path, default=None)
    p.add_argument("--m", type=int, default=8, help="rows (keep small for A5 opsim)")
    p.add_argument("--n", type=int, default=256, help="cols; must be multiple of VL=256")
    p.add_argument("--compile-only", action="store_true")
    args = p.parse_args()

    if args.n % VL != 0:
        raise SystemExit(f"--n must be multiple of VL={VL}")
    so = args.so or (ROOT / "heatmaps" / "opsim" / f"{args.cell}.so")

    if args.compile_only or not so.is_file():
        print(f"compiling {args.cell} -> {so}")
        compile_and_export(args.cell, so, m=args.m, n=args.n)
        print(f"compiled {so}")
        if args.compile_only:
            return 0

    run_acl(args.cell, so, m=args.m, n=args.n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
