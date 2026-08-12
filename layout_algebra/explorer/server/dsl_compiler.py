"""Compile editable PTO DSL to unified VMI and preserve source provenance."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


_ALLOWED_IMPORTS = {"ptodsl"}
_ALLOWED_IMPORTED_NAMES = {"pto", "scalar"}
_ALLOWED_NAME_CALLS = {"range"}
_ALLOWED_METHOD_CALLS = {"as_ptr"}
_SITE_RE = re.compile(r"#\s*@layout-site\s+([\w.-]+)")
_VMI_TEXT_RE = re.compile(r"\bpto\.vmi\.([a-zA-Z_]\w*)\b")


class DSLValidationError(ValueError):
    pass


def _attribute_name(node: ast.AST) -> str | None:
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        if current.attr.startswith("__"):
            return None
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name) or current.id.startswith("__"):
        return None
    parts.append(current.id)
    return ".".join(reversed(parts))


def validate_dsl_source(source: str) -> ast.Module:
    """Reject Python outside the small PTODSL authoring subset.

    The explorer is LAN-visible, so editable Python must not become an
    unrestricted remote-code-execution endpoint.
    """
    try:
        tree = ast.parse(source, filename="editable.ptodsl.py")
    except SyntaxError as exc:
        raise DSLValidationError(str(exc)) from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            raise DSLValidationError("use only `from ptodsl import pto[, scalar]`")
        if isinstance(node, ast.ImportFrom):
            if node.module not in _ALLOWED_IMPORTS:
                raise DSLValidationError(f"import from {node.module!r} is not allowed")
            names = {alias.name for alias in node.names}
            if not names <= _ALLOWED_IMPORTED_NAMES:
                raise DSLValidationError(f"unsupported ptodsl imports: {sorted(names)}")
        if isinstance(
            node,
            (
                ast.AsyncFunctionDef,
                ast.AsyncFor,
                ast.AsyncWith,
                ast.Await,
                ast.ClassDef,
                ast.Delete,
                ast.Global,
                ast.Nonlocal,
                ast.Raise,
                ast.Try,
                ast.With,
                ast.While,
                ast.Yield,
                ast.YieldFrom,
                ast.Lambda,
            ),
        ):
            raise DSLValidationError(f"{node.__class__.__name__} is not allowed in editable PTO DSL")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise DSLValidationError("dunder names are not allowed")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise DSLValidationError("dunder attributes are not allowed")
        if isinstance(node, ast.Call):
            name = _attribute_name(node.func)
            if name is None:
                raise DSLValidationError("dynamic/indirect calls are not allowed")
            if name in _ALLOWED_NAME_CALLS:
                continue
            if name.startswith("pto.") or name.startswith("scalar."):
                continue
            if name.rsplit(".", 1)[-1] in _ALLOWED_METHOD_CALLS:
                continue
            raise DSLValidationError(f"call {name!r} is outside the PTO DSL subset")

    kernels = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and any((_attribute_name(d.func) if isinstance(d, ast.Call) else _attribute_name(d)) == "pto.jit"
                for d in node.decorator_list)
    ]
    if len(kernels) != 1:
        raise DSLValidationError("editable source must contain exactly one @pto.jit kernel")
    return tree


def _kernel_name(tree: ast.Module) -> str:
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call) and _attribute_name(decorator.func) == "pto.jit":
                for kw in decorator.keywords:
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                        return str(kw.value.value)
                return node.name
    raise DSLValidationError("no @pto.jit kernel found")


def _dsl_vmi_calls(tree: ast.Module, source: str) -> list[dict[str, Any]]:
    lines = source.splitlines()
    markers: list[tuple[int, str]] = []
    for line_no, line in enumerate(lines, start=1):
        match = _SITE_RE.search(line)
        if match:
            markers.append((line_no, match.group(1)))

    calls: list[dict[str, Any]] = []
    per_op: dict[str, int] = {}
    for node in sorted(
        (n for n in ast.walk(tree) if isinstance(n, ast.Call)),
        key=lambda n: (n.lineno, n.col_offset),
    ):
        full_name = _attribute_name(node.func)
        if not full_name or not full_name.startswith("pto.vmi."):
            continue
        op = full_name.removeprefix("pto.vmi.")
        ordinal = per_op.get(op, 0)
        per_op[op] = ordinal + 1
        marker = None
        for marker_line, marker_name in markers:
            if marker_line < node.lineno and node.lineno - marker_line <= 2:
                marker = marker_name
        calls.append(
            {
                "dsl_line": node.lineno,
                "dsl_col": node.col_offset + 1,
                "dsl_text": lines[node.lineno - 1].strip() if node.lineno <= len(lines) else "",
                "op": f"pto.vmi.{op}",
                "op_name": op,
                "op_ordinal": ordinal,
                "site": marker,
            }
        )
    return calls


def _vmi_op_lines(vmi_source: str) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for line_no, line in enumerate(vmi_source.splitlines(), start=1):
        match = _VMI_TEXT_RE.search(line)
        if not match:
            continue
        op = match.group(1)
        found.setdefault(op, []).append(
            {
                "vmi_line": line_no,
                "vmi_text": line.strip(),
                "vmi_ssa": (
                    re.match(r"\s*(%[\w.]+)\s*=", line).group(1)
                    if re.match(r"\s*(%[\w.]+)\s*=", line)
                    else ""
                ),
            }
        )
    return found


def correlate_dsl_to_vmi(source: str, vmi_source: str, tree: ast.Module | None = None) -> dict[str, Any]:
    tree = tree or validate_dsl_source(source)
    vmi_lines = _vmi_op_lines(vmi_source)
    mappings: list[dict[str, Any]] = []
    for call in _dsl_vmi_calls(tree, source):
        candidates = vmi_lines.get(call["op_name"], [])
        target = candidates[call["op_ordinal"]] if call["op_ordinal"] < len(candidates) else None
        mappings.append({**call, **(target or {}), "bound": target is not None})
    return {
        "source_kind": "pto_dsl_python",
        "generated_kind": "unified_vmi_ir",
        "mappings": mappings,
        "sites": {m["site"]: m for m in mappings if m.get("site")},
    }


def compile_dsl_to_vmi(source: str, *, timeout_s: int = 20) -> dict[str, Any]:
    tree = validate_dsl_source(source)
    kernel_name = _kernel_name(tree)
    helper = r"""
import importlib.util
import pathlib
import sys
import traceback

src_path = pathlib.Path(sys.argv[1])
kernel_name = sys.argv[2]
module_name = "_layout_explorer_ptodsl"
try:
    spec = importlib.util.spec_from_file_location(module_name, src_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    kernel = getattr(module, kernel_name)
    print(kernel.compile().mlir_text(), end="")
except Exception:
    traceback.print_exc()
    sys.exit(2)
"""
    with tempfile.TemporaryDirectory(prefix="layout_explorer_dsl_") as td:
        source_path = Path(td) / "editable.ptodsl.py"
        source_path.write_text(source)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
            "LD_LIBRARY_PATH": os.environ.get("LD_LIBRARY_PATH", ""),
            "HOME": td,
            "TMPDIR": td,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, "-c", helper, str(source_path), kernel_name],
                text=True,
                capture_output=True,
                timeout=timeout_s,
                cwd=td,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            return {
                "ok": False,
                "compiled": False,
                "kernel_name": kernel_name,
                "diagnostics": f"PTO DSL compile timed out after {timeout_s}s",
            }
    if proc.returncode != 0:
        return {
            "ok": False,
            "compiled": False,
            "kernel_name": kernel_name,
            "diagnostics": proc.stderr or proc.stdout,
        }
    vmi_source = proc.stdout
    return {
        "ok": True,
        "compiled": True,
        "kernel_name": kernel_name,
        "vmi_source": vmi_source,
        "provenance": correlate_dsl_to_vmi(source, vmi_source, tree),
        "diagnostics": proc.stderr,
    }
