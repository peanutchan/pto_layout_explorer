# PTO Layout Explorer

Compiler-Explorer–style UI for Ascend **VF layout algebra**: editable PTO DSL →
generated VMI → layout algebra / auto infer → assigned VMI + expanded VPTO,
with CA evidence hooks.

Q-VMI-01 opens as a **PTOAS inference lab** (Legal tree + rooftop). Next-agent
handoff: [`layout_algebra/explorer/AGENT_HANDOFF.md`](layout_algebra/explorer/AGENT_HANDOFF.md).

Repo: [peanutchan/pto_layout_explorer](https://github.com/peanutchan/pto_layout_explorer)

## Layout

```text
layout_algebra/
  explorer/          # FastAPI UI + server
  scripts/           # cost model, CA helpers, algebra→VPTO regression
  target_caps_*.yaml # soft TargetCaps used by auto infer
  heatmaps/          # proof / regression summaries (no opsim dumps)
wheels/              # tested ptoas-vmi 0.1.3 aarch64 wheel (Git LFS)
VERSIONS.md          # pinned wheel + layout-explorer PTOAS branch
requirements.txt     # explorer Python deps (FastAPI / uvicorn)
```

## Quick start

```bash
git clone https://github.com/peanutchan/pto_layout_explorer.git
cd pto_layout_explorer
git lfs install && git lfs pull

python3.12 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install ./wheels/aarch64/cp312/ptoas_vmi-0.1.3-cp312-cp312-manylinux_2_34_aarch64.whl
pip install -r requirements.txt

# Optional but needed for layout_plan auto/override:
#   build peanutchan/PTOAS-official@layout-explorer and export PTOAS_BIN

export PYTHON_BIN=$PWD/.venv/bin/python
./layout_algebra/explorer/run_server.sh
# → http://127.0.0.1:8765/
```

See [`VERSIONS.md`](VERSIONS.md) for the tested wheel SHA and the PTOAS branch
that provides `layout_plan`.

## Mental model

| Column | Layer |
|--------|--------|
| 1 | Editable PTO DSL (`ptodsl`) |
| 2 | Generated unified VMI |
| 3 | Layout algebra / auto infer → `pto.vmi.layout_plan` |
| 4 | Assigned VMI snapshot + expanded VPTO (1:n highlight) |

More detail: [`layout_algebra/explorer/README.md`](layout_algebra/explorer/README.md).

## Related

- PTOAS layout_plan branch: https://github.com/peanutchan/PTOAS-official/tree/layout-explorer
- Upstream PTOAS: https://github.com/hw-native-sys/PTOAS
