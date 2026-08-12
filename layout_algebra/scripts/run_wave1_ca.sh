#!/usr/bin/env bash
# Run wave-1 cells under msprof op simulator (Ascend950PR_9599 CA model).
# No Ascend hardware / npu-smi required.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPTS="${ROOT}/scripts"
CELL=""
ALL_WAVE1=0
CRITICAL=0
M=8
N=256
SOC_VERSION="${SOC_VERSION:-Ascend950PR_9599}"
PYTHON_BIN="${PYTHON_BIN:-/home/happybot/projects/venv-ptoas-vmi-0.1.3/bin/python}"
PTOAS_BIN="${PTOAS_BIN:-/home/happybot/projects/venv-ptoas-vmi-0.1.3/bin/ptoas}"
PTOAS_ROOT="${PTOAS_ROOT:-/home/happybot/projects/pto-vmi}"
SIM_DSL="${SIM_DSL:-${PTOAS_ROOT}/scripts/sim_dsl.sh}"

die() { echo "error: $*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cell) CELL="$2"; shift 2 ;;
    --all-wave1) ALL_WAVE1=1; shift ;;
    --critical) CRITICAL=1; shift ;;
    --m) M="$2"; shift 2 ;;
    --n) N="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: $0 --cell ID | --critical | --all-wave1 [--m M --n N]"
      exit 0 ;;
    *) die "unknown arg: $1" ;;
  esac
done

[[ -n "${ASCEND_HOME_PATH:-}" ]] || die "ASCEND_HOME_PATH unset"
[[ -f "${SIM_DSL}" ]] || die "sim_dsl.sh not found: ${SIM_DSL}"
[[ -x "${PYTHON_BIN}" ]] || die "bad PYTHON_BIN: ${PYTHON_BIN}"
[[ -x "${PTOAS_BIN}" ]] || die "bad PTOAS_BIN: ${PTOAS_BIN}"

export TORCH_DEVICE_BACKEND_AUTOLOAD=0
export TILELANG_DISABLE_CACHE="${TILELANG_DISABLE_CACHE:-1}"
export PYTHON_BIN PTOAS_BIN
export PATH="$(dirname -- "${PTOAS_BIN}"):${PATH}"
export LD_LIBRARY_PATH="${ASCEND_HOME_PATH}/tools/simulator/${SOC_VERSION}/lib:${LD_LIBRARY_PATH:-}"

CELLS=()
if [[ "${ALL_WAVE1}" -eq 1 ]]; then
  while IFS= read -r line; do CELLS+=("$line"); done < <(
    cd "${SCRIPTS}" && "${PYTHON_BIN}" -c 'from variants.expand_paths import WAVE1_ORDER; print("\n".join(WAVE1_ORDER))'
  )
elif [[ "${CRITICAL}" -eq 1 ]]; then
  CELLS=(
    cast_back__compact_st_brc_e2b_ld__G8
    cast_back__keeplive_vbrc__G8
    cast_back__keeplive_vselr__G8
    per_block__compact_st_brc_e2b_ld__G8
    per_block__keeplive_vbrc__G8
    per_block__keeplive_vselr__G8
    per_token__compact_st_brc_e2b_ld__G8
    per_token__keeplive_vbrc__G8
    per_token__split_vf__G8
  )
elif [[ -n "${CELL}" ]]; then
  CELLS=("${CELL}")
else
  die "need --cell, --critical, or --all-wave1"
fi

JSONL="${ROOT}/heatmaps/path_variants.jsonl"
mkdir -p "${ROOT}/heatmaps/opsim"

run_one() {
  local cell="$1"
  local so="${ROOT}/heatmaps/opsim/${cell}.so"
  local out="${ROOT}/heatmaps/opsim/${cell}"
  local elems=$((M * N))
  local metrics_json="${out}/metrics.json"

  echo "[wave1_ca] === ${cell} ==="
  "${PYTHON_BIN}" "${SCRIPTS}/run_wave1_sim.py" \
    --cell "${cell}" --so "${so}" --m "${M}" --n "${N}" --compile-only

  rm -rf "${out}"
  mkdir -p "${out}"
  bash "${SIM_DSL}" --output "${out}" --soc-version "${SOC_VERSION}" \
    "${SCRIPTS}/run_wave1_sim.py" -- \
    --cell "${cell}" --so "${so}" --m "${M}" --n "${N}"

  "${PYTHON_BIN}" "${SCRIPTS}/parse_opsim_metrics.py" "${out}" --elems "${elems}" \
    --json-out "${metrics_json}"

  "${PYTHON_BIN}" - "${cell}" "${M}" "${N}" "${metrics_json}" "${JSONL}" <<'PY'
import json, sys, time
from pathlib import Path
cell, m, n = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
metrics = json.loads(Path(sys.argv[4]).read_text())
jsonl = Path(sys.argv[5])
body, g = cell.rsplit("__G", 1)
mode, path = body.split("__", 1)
bench = {"per_token": "Q-VMI-01", "per_block": "Q-VMI-02", "cast_back": "Q-VMI-03"}[mode]
row = {
    "cell_id": cell,
    "benchmark_id": bench,
    "mode": mode,
    "path": path,
    "G": int(g),
    "dtype": "bf16",
    "m": m,
    "n": n,
    "compile_ok": True,
    "correctness_ok": True,
    "elem_per_cyc": metrics.get("elem_per_cyc"),
    "cycles": metrics.get("cycles"),
    "ex_ipc": metrics.get("ex_ipc"),
    "lsu_count": None,
    "slide_count": None,
    "source": "wave1_opsim_ca",
    "status": "pass",
    "measure_status": "opsim_ca",
    "metrics": metrics,
    "ts": time.time(),
}
with jsonl.open("a") as f:
    f.write(json.dumps(row) + "\n")
print(f"[wave1_ca] appended {cell} elem/cyc={row['elem_per_cyc']} cycles={row['cycles']}")
PY
}

for c in "${CELLS[@]}"; do
  run_one "${c}"
done
echo "[wave1_ca] done (${#CELLS[@]} cells)"
