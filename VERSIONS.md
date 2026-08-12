# Tested dependency versions

This repo was validated with the following PTOAS / host stack.

## PTOAS wheel (host Python)

| Package | Version | Wheel |
|---------|---------|-------|
| `ptoas-vmi` | **0.1.3** | `wheels/aarch64/cp312/ptoas_vmi-0.1.3-cp312-cp312-manylinux_2_34_aarch64.whl` |

- Platform: `cp312` / `manylinux_2_34_aarch64`
- SHA256: see [`wheels/SHA256SUMS`](wheels/SHA256SUMS)
- Companion bin tarball (optional): `wheels/aarch64/ptoas-bin-aarch64.tar.gz`

Install into a venv:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install ./wheels/aarch64/cp312/ptoas_vmi-0.1.3-cp312-cp312-manylinux_2_34_aarch64.whl
pip install -r requirements.txt
```

## Layout-plan capable `ptoas` (required for algebra → VPTO)

The stock **0.1.3** wheel is the tested host/runtime baseline. First-class
`pto.vmi.layout_plan` (`--vmi-layout-mode=auto|override`, `--dump-assigned-vmi`,
StageSplit on flat DSL bodies, …) lives on:

- Fork branch: [`peanutchan/PTOAS-official@layout-explorer`](https://github.com/peanutchan/PTOAS-official/tree/layout-explorer)
- Upstream base: [`hw-native-sys/PTOAS` `main`](https://github.com/hw-native-sys/PTOAS)

Point the explorer at that binary:

```bash
export PTOAS_BIN=/path/to/PTOAS/build-llvm21/tools/ptoas/ptoas
export PATH="$(dirname "$PTOAS_BIN"):$PATH"
```

If `PTOAS_BIN` is unset, the server searches `PATH` and a few common local
build/venv locations.

## Explorer regression gate (reference)

Algebra → VPTO regression on Q-VMI-01 (.pto + DSL) was green against this
stack while developing the layout explorer (see
`layout_algebra/heatmaps/algebra_vpto_regression.{json,md}`).
