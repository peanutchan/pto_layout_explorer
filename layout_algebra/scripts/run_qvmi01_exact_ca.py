#!/usr/bin/env python3
"""Exact-path CA for Q-VMI-01: same VMI → legacy/auto/override fatobjs → opsim.

Requires ASCEND_HOME_PATH (source CANN setenv) and bisheng on PATH.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EXPLORER = ROOT / "explorer"
MANIFEST = EXPLORER / "manifests" / "Q-VMI-01.json"
LAUNCH_CPP = EXPLORER / "manifests" / "Q-VMI-01_launch.cpp"

ACL_MEM_MALLOC_HUGE_FIRST = 0
ACL_MEMCPY_HOST_TO_DEVICE = 1
ACL_MEMCPY_DEVICE_TO_HOST = 2


def find_ptoas() -> Path:
    env = os.environ.get("PTOAS_BIN")
    if env and Path(env).exists():
        return Path(env)
    candidates = [
        Path("/home/happybot/projects/PTOAS-vmi/build-llvm21/bin/ptoas"),
        Path("/home/happybot/projects/PTOAS-vmi/build-llvm21/tools/ptoas/ptoas"),
    ]
    for c in candidates:
        if c.exists():
            return c
    raise SystemExit("ptoas not found; set PTOAS_BIN")


def find_bisheng() -> str:
    env = os.environ.get("BISHENG_HOME")
    if env:
        cand = Path(env) / "bin" / "bisheng"
        if cand.exists():
            return str(cand)
    which = shutil.which("bisheng")
    if which:
        return which
    raise SystemExit("bisheng not found; set BISHENG_HOME or PATH")


def bf16_bytes(arr_f32: np.ndarray) -> np.ndarray:
    f32 = np.asarray(arr_f32, dtype=np.float32)
    u32 = f32.view(np.uint32)
    return (u32 >> 16).astype(np.uint16)


def bf16_to_f32(u16: np.ndarray) -> np.ndarray:
    u32 = u16.astype(np.uint32) << 16
    return u32.view(np.float32)


def reference_quant(x_bf16: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """CPU reference matching explorer Q-VMI-01 template semantics."""
    x = bf16_to_f32(x_bf16).astype(np.float32)
    g = 8
    elems = x.size
    assert elems % g == 0
    groups = elems // g
    # Template uses vcmax with group=8 over VL=256 → 8 scales over 32 elems each.
    chunk = elems // g
    scales = np.empty(g, dtype=np.float32)
    out = np.empty(elems, dtype=np.uint8)
    for i in range(g):
        block = x[i * chunk : (i + 1) * chunk]
        amax = float(np.max(np.abs(block)))
        scale = amax / 127.0 if amax != 0.0 else 1.0 / 127.0
        scales[i] = scale
        q = np.clip(np.rint(block / scale), -128, 127).astype(np.int32)
        wrapped = np.where(q < 0, q + 256, q)
        out[i * chunk : (i + 1) * chunk] = wrapped.astype(np.uint8)
    return scales, out


def compile_lane(
    *,
    ptoas: Path,
    bisheng: str,
    vmi: Path,
    out_dir: Path,
    lane: dict[str, Any],
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    fatobj = out_dir / f"{lane['id']}.fatobj.o"
    so = out_dir / f"{lane['id']}.so"
    plan_dump = out_dir / f"{lane['id']}.layout_plan.txt"
    assigned = out_dir / f"{lane['id']}.assigned.mlir"
    vpto = out_dir / f"{lane['id']}.vpto"
    launch_obj = out_dir / f"{lane['id']}.launch.o"

    cmd = [
        str(ptoas),
        "--pto-arch=a5",
        "--pto-backend=vpto",
        f"--vmi-layout-mode={lane['layout_mode']}",
    ]
    if lane["layout_mode"] in ("auto", "override"):
        cmd.extend(
            [
                f"--dump-vmi-layout-plan={plan_dump}",
                f"--dump-assigned-vmi={assigned}",
            ]
        )
    if lane["layout_mode"] == "override":
        plan_path = Path(lane["layout_plan"])
        if not plan_path.is_file():
            plan_path = ROOT / lane["layout_plan"]
        if not plan_path.is_file():
            plan_path = EXPLORER / "manifests" / Path(lane["layout_plan"]).name
        cmd.append(f"--vmi-layout-plan-file={plan_path}")
    cmd.extend(["-o", str(fatobj), str(vmi)])

    started = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    compile_ms = int((time.monotonic() - started) * 1000)
    (out_dir / f"{lane['id']}.ptoas.log").write_text(
        (proc.stdout or "") + (proc.stderr or "")
    )
    if proc.returncode != 0 or not fatobj.exists():
        return {
            "ok": False,
            "lane": lane["id"],
            "compile_ok": False,
            "diagnostics": (proc.stderr or proc.stdout or "")[-2000:],
            "compile_ms": compile_ms,
            "command": cmd,
        }

    # Also dump VPTO for path fingerprinting (cheap second pass).
    vpto_cmd = [
        str(ptoas),
        "--pto-arch=a5",
        "--pto-backend=vpto",
        "--emit-vpto",
        f"--vmi-layout-mode={lane['layout_mode']}",
    ]
    if lane["layout_mode"] == "override":
        plan_path = Path(lane["layout_plan"])
        if not plan_path.is_file():
            plan_path = ROOT / lane["layout_plan"]
        if not plan_path.is_file():
            plan_path = EXPLORER / "manifests" / Path(lane["layout_plan"]).name
        vpto_cmd.append(f"--vmi-layout-plan-file={plan_path}")
    vpto_cmd.extend(["-o", str(vpto), str(vmi)])
    subprocess.run(vpto_cmd, capture_output=True, text=True, timeout=180)

    aicore_arch = os.environ.get("PTO_AICORE_ARCH", "dav-c310")
    compile_host = [
        bisheng,
        "-c",
        "-fPIC",
        "-O2",
        "-xcce",
        "-Xhost-start",
        "-Xhost-end",
        "-mllvm",
        "-cce-aicore-stack-size=0x8000",
        "-mllvm",
        "-cce-aicore-function-stack-size=0x8000",
        "-mllvm",
        "-cce-aicore-record-overflow=true",
        "-mllvm",
        "-cce-aicore-addr-transform",
        "-mllvm",
        "-cce-aicore-dcci-insert-for-scalar=false",
        f"--cce-aicore-arch={aicore_arch}",
        "-std=c++17",
        "-Wno-macro-redefined",
        "-Wno-ignored-attributes",
        str(LAUNCH_CPP),
        "-o",
        str(launch_obj),
    ]
    link = [
        bisheng,
        "-fPIC",
        "-shared",
        "--cce-fatobj-link",
        "-o",
        str(so),
        str(fatobj),
        str(launch_obj),
    ]
    for step in (compile_host, link):
        r = subprocess.run(step, capture_output=True, text=True, timeout=180)
        (out_dir / f"{lane['id']}.link.log").write_text(
            ((out_dir / f"{lane['id']}.link.log").read_text() if (out_dir / f"{lane['id']}.link.log").exists() else "")
            + "\n$ "
            + " ".join(step)
            + "\n"
            + (r.stdout or "")
            + (r.stderr or "")
        )
        if r.returncode != 0:
            return {
                "ok": False,
                "lane": lane["id"],
                "compile_ok": False,
                "diagnostics": (r.stderr or r.stdout or "")[-2000:],
                "compile_ms": compile_ms,
                "command": step,
            }

    vpto_text = vpto.read_text() if vpto.exists() else ""
    return {
        "ok": True,
        "lane": lane["id"],
        "layout_mode": lane["layout_mode"],
        "compile_ok": True,
        "compile_ms": compile_ms,
        "fatobj": str(fatobj),
        "so": str(so),
        "vpto": str(vpto) if vpto.exists() else None,
        "layout_plan": plan_dump.read_text() if plan_dump.exists() else None,
        "assigned_vmi": str(assigned) if assigned.exists() else None,
        "has_e2b": "E2B" in vpto_text,
        "has_vselr": "vselr" in vpto_text,
        "command": cmd,
    }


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


def run_correctness(so_path: Path, *, seed: int) -> dict[str, Any]:
    rng = np.random.RandomState(seed)
    x_f = rng.randn(256).astype(np.float32) * 0.1
    x = bf16_bytes(x_f)
    ref_scale, ref_out = reference_quant(x)
    scale = np.zeros(8, dtype=np.float32)
    out = np.zeros(256, dtype=np.uint8)

    ctypes.CDLL("libruntime.so", mode=ctypes.RTLD_GLOBAL)
    lib = ctypes.CDLL(str(so_path.resolve()))
    if hasattr(lib, "init"):
        lib.init.restype = ctypes.c_int
        check_acl(lib.init(), "init")
    call = lib.call
    call.restype = ctypes.c_int

    acl = load_acl()
    check_acl(acl.aclInit(None), "aclInit")
    check_acl(acl.aclrtSetDevice(0), "aclrtSetDevice")
    stream = ctypes.c_void_p()
    devs: list[ctypes.c_void_p] = []
    try:
        check_acl(acl.aclrtCreateStream(ctypes.byref(stream)), "stream")
        host = [x, scale, out]
        for h in host:
            d = ctypes.c_void_p()
            check_acl(
                acl.aclrtMalloc(ctypes.byref(d), h.nbytes, ACL_MEM_MALLOC_HUGE_FIRST),
                "malloc",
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
        rc = call(devs[0], devs[1], devs[2], stream)
        if rc != 0:
            raise RuntimeError(f"kernel call returned {rc}")
        check_acl(acl.aclrtSynchronizeStream(stream), "sync")
        for i, h in enumerate((scale, out)):
            check_acl(
                acl.aclrtMemcpy(
                    h.ctypes.data_as(ctypes.c_void_p),
                    h.nbytes,
                    devs[i + 1],
                    h.nbytes,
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

    # Template DMA copies only 16 bytes of scale (4 f32). Compare first 4.
    scale_ok = bool(np.allclose(scale[:4], ref_scale[:4], atol=1e-2, rtol=1e-2))
    # Output DMA is 128 bytes in template; compare first 128 elems.
    out_ok = bool(np.array_equal(out[:128], ref_out[:128]))
    return {
        "correctness_ok": scale_ok and out_ok,
        "scale_ok": scale_ok,
        "out_ok": out_ok,
        "scale_max_abs_err": float(np.max(np.abs(scale[:4] - ref_scale[:4]))),
        "out_mismatch": int(np.sum(out[:128] != ref_out[:128])),
    }


def run_opsim(so_path: Path, out_dir: Path) -> dict[str, Any]:
    ptoas_root = Path(
        os.environ.get("PTOAS_ROOT", "/home/happybot/projects/PTOAS-vmi")
    )
    sim = Path(os.environ.get("SIM_DSL", str(ptoas_root / "scripts" / "sim_dsl.sh")))
    if not sim.exists():
        return {"ok": False, "reason": f"sim_dsl missing: {sim}"}
    opsim_dir = out_dir / "opsim"
    if opsim_dir.exists():
        shutil.rmtree(opsim_dir)
    opsim_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "bash",
            str(sim),
            "--output",
            str(opsim_dir),
            "--soc-version",
            os.environ.get("SOC_VERSION", "Ascend950PR_9599"),
            str(Path(__file__).resolve()),
            "--",
            "--run-so",
            str(so_path),
            "--seed",
            "0",
        ],
        capture_output=True,
        text=True,
        timeout=600,
        env={**os.environ, "PYTHON_BIN": sys.executable},
    )
    (out_dir / "opsim_stdout.txt").write_text(proc.stdout or "")
    (out_dir / "opsim_stderr.txt").write_text(proc.stderr or "")
    metrics: dict[str, Any] = {}
    parse = ROOT / "scripts" / "parse_opsim_metrics.py"
    if parse.exists():
        mjson = out_dir / "metrics.json"
        subprocess.run(
            [
                sys.executable,
                str(parse),
                str(opsim_dir),
                "--elems",
                "256",
                "--json-out",
                str(mjson),
            ],
            capture_output=True,
            text=True,
        )
        if mjson.exists():
            metrics = json.loads(mjson.read_text())
    corr_ok = '"correctness_ok": true' in (proc.stdout or "")
    return {
        "ok": proc.returncode == 0 and corr_ok,
        "returncode": proc.returncode,
        "correctness_ok": corr_ok,
        "metrics": metrics,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, default=MANIFEST)
    ap.add_argument("--out", type=Path, default=ROOT / "heatmaps" / "exact_ca" / "Q-VMI-01")
    ap.add_argument("--lanes", nargs="*", default=None)
    ap.add_argument("--skip-opsim", action="store_true")
    ap.add_argument("--skip-compile", action="store_true")
    ap.add_argument("--run-so", type=Path, default=None)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    if args.run_so:
        result = run_correctness(args.run_so, seed=args.seed)
        print(json.dumps(result, indent=2))
        return 0 if result["correctness_ok"] else 1

    if not os.environ.get("ASCEND_HOME_PATH"):
        raise SystemExit("ASCEND_HOME_PATH unset; source CANN setenv first")

    manifest = json.loads(args.manifest.read_text())
    vmi = ROOT / manifest["vmi_template"]
    if not vmi.is_file():
        vmi = EXPLORER / "templates" / "Q-VMI-01.pto"
    ptoas = find_ptoas()
    bisheng = find_bisheng()
    args.out.mkdir(parents=True, exist_ok=True)

    lanes = manifest["lanes"]
    if args.lanes:
        lanes = [x for x in lanes if x["id"] in args.lanes]

    report: dict[str, Any] = {
        "pattern_id": manifest["pattern_id"],
        "vmi": str(vmi),
        "lanes": {},
        "ok": True,
    }
    for lane in lanes:
        lane_dir = args.out / lane["id"]
        print(f"[exact_ca] compile {lane['id']} ({lane['layout_mode']})")
        compiled = compile_lane(
            ptoas=ptoas, bisheng=bisheng, vmi=vmi, out_dir=lane_dir, lane=lane
        )
        if not compiled.get("compile_ok"):
            report["lanes"][lane["id"]] = compiled
            report["ok"] = False
            continue
        if args.skip_opsim:
            compiled["correctness_ok"] = None
            compiled["note"] = "compile+VPTO fingerprint only (--skip-opsim)"
        else:
            print(f"[exact_ca] opsim+correctness {lane['id']}")
            opsim = run_opsim(Path(compiled["so"]), lane_dir)
            compiled["opsim"] = opsim
            compiled["correctness_ok"] = bool(opsim.get("correctness_ok"))
            metrics = opsim.get("metrics") or {}
            compiled["cycles"] = metrics.get("cycles")
            compiled["elem_per_cyc"] = metrics.get("elem_per_cyc")
            compiled["ex_ipc"] = metrics.get("ex_ipc")
            if not compiled["correctness_ok"]:
                report["ok"] = False
        report["lanes"][lane["id"]] = compiled

    out_json = args.out / "report.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"ok": report["ok"], "report": str(out_json)}, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
