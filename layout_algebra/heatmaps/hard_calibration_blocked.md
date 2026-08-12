# Hard calibration — opsim CA path (updated)

**Date:** 2026-08-08 (re-probed + opsim wired)  
**Host:** `edgexpert-59a6` (NVIDIA GB10) — no Ascend device, **CA via `msprof op simulator`**

## What unblocked the path

Hardware msprof is **not** required for A2 ordinal calibration. Following
pto-vmi / topk_gate design context:

```bash
export ASCEND_HOME_PATH=/mnt/fluxdata/Ascend/cann_91b3/cann-9.1.0-beta.3
source "$ASCEND_HOME_PATH/bin/setenv.bash"
export ASCEND_HOME_PATH=/mnt/fluxdata/Ascend/cann_91b3/cann-9.1.0-beta.3  # pin
export PATH=/home/happybot/projects/venv-ptoas-vmi-0.1.3/bin:$PATH
export PYTHON_BIN=.../venv-ptoas-vmi-0.1.3/bin/python
export PTOAS_BIN=.../venv-ptoas-vmi-0.1.3/bin/ptoas
export PTOAS_ROOT=/home/happybot/projects/pto-vmi
export LD_LIBRARY_PATH=$ASCEND_HOME_PATH/tools/simulator/Ascend950PR_9599/lib:$LD_LIBRARY_PATH

cd docs/ascend/layout_algebra
bash scripts/run_wave1_ca.sh --critical   # or --cell / --all-wave1
python3 scripts/fit_opsim.py
```

Pattern: TileLang compile → `.so` + ACL ctypes launch under
`pto-vmi/scripts/sim_dsl.sh` (`msprof op simulator --soc-version=Ascend950PR_9599`).

## Critical opsim CA results (m=8, n=256, G=8)

| Cell | elem/cyc ↑ | cycles | Claim |
|------|-----------:|-------:|-------|
| `cast_back__compact_st_brc_e2b_ld` | **3.37** | 608 | **P0-SW**: E2B/BRC beats vbrc |
| `cast_back__keeplive_vbrc` | 2.78 | 736 | |
| `per_*__keeplive_vbrc` | **1.91** | 1071 | KeepLive wins when legal |
| `per_*__compact` / `split_vf` | 1.80 | 1140 | forced 2-VF tax |

Fit: [`opsim_fit.json`](opsim_fit.json) — B2 claims OK on measured cells.

## Remaining gaps

| Item | Status |
|------|--------|
| `keeplive_vselr` | **compile-illegal** (`pto.vmi.vselr` not legalized on this stack) |
| ui8 SF `group_store` | layout-contract fail; omitted from quant morph microbench |
| Full wave-1 22 / wave-2 46 | critical 7 done; rest can use `--all-wave1` |
| Silicon msprof | still unavailable here (no `/dev/davinci*`) — optional |

## Env notes

| Check | Result |
|-------|--------|
| Ascend driver / `npu-smi` | missing (not needed for opsim) |
| A5 sim pack | present (`Ascend950PR_9599`) |
| `torch_npu` | stubbed for compile; ACL launch under sim |
| SSH `192.168.1.52` | unreachable (irrelevant for opsim) |
