"""Core data structures and execution harness for Qute regression & Silq equivalence benchmarks."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

import numpy as np

from compiler import (
    ASTNode,
    CircuitVisualizer,
    For,
    GateOptimizer,
    Ifq,
    LinearTypeChecker,
    Program,
    QuantumSimulator,
    QuteCompiler,
    Scope,
)


@dataclass
class BenchmarkCase:
    """Declarative specification of a Qute regression & Qute-vs-Silq comparison benchmark."""

    name: str
    category: str
    origin: str  # "silq_examples", "examples", or "new"
    description: str
    build_program: Callable[[], Program]
    verify_behavior: Callable[[], str]
    silq_file: Optional[str] = None
    silq_runnable: bool = False
    qute_file: Optional[str] = None
    silq_support: str = "native"  # "native" | "partial" | "n/a"
    qute_dsl_support: str = "native"  # "native" | "hybrid" | "workaround"
    qute_standalone_support: str = "unsupported"  # "native" | "partial" | "unsupported"
    verify_uncompute: bool = True
    qute_pros: List[str] = field(default_factory=list)
    qute_cons: List[str] = field(default_factory=list)
    silq_pros: List[str] = field(default_factory=list)
    silq_cons: List[str] = field(default_factory=list)


@dataclass
class BenchmarkResult:
    """Execution result and static/dynamic metrics for a single BenchmarkCase."""

    name: str
    category: str
    origin: str
    passed: bool
    details: str
    num_qubits: int
    circuit_depth: int
    ast_nodes_raw: int
    ast_nodes_opt: int
    silq_cli_status: str
    elapsed_ms: float
    error: Optional[str] = None


def count_ast_nodes(node: ASTNode) -> int:
    """Recursively counts AST nodes in a Qute Program or block."""
    if isinstance(node, Program):
        return sum(count_ast_nodes(child) for child in node.body)
    if isinstance(node, (Scope, For)):
        return 1 + sum(count_ast_nodes(child) for child in node.body)
    if isinstance(node, Ifq):
        return (
            1
            + count_ast_nodes(node.then_body)
            + (count_ast_nodes(node.else_body) if node.else_body else 0)
        )
    return 1


def states_equal_up_to_global_phase(
    psi1: np.ndarray, psi2: np.ndarray, atol: float = 1e-9
) -> bool:
    """Checks whether two normalized state vectors agree up to a global phase factor."""
    if psi1.shape != psi2.shape:
        return False
    # Align global phase using the largest-magnitude entry
    idx = int(np.argmax(np.abs(psi1)))
    if abs(psi1[idx]) < atol and abs(psi2[idx]) < atol:
        return bool(np.allclose(psi1, psi2, atol=atol))
    if abs(psi2[idx]) < atol:
        return False
    phase = psi1[idx] / psi2[idx]
    if abs(abs(phase) - 1.0) > 1e-6:
        return False
    return bool(np.allclose(psi1, psi2 * phase, atol=atol))


def run_silq_cli(silq_path: str, timeout: float = 15.0) -> str:
    """Runs the external `silq` CLI if installed on PATH for live differential checks."""
    silq_bin = shutil.which("silq")
    if not silq_bin:
        return "skipped (no silq CLI)"
    if not os.path.exists(silq_path):
        return "missing file"
    proc = subprocess.run(
        [silq_bin, "--run", silq_path],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip().splitlines()[:1]
        msg = err[0] if err else f"exit {proc.returncode}"
        return f"failed ({msg})"
    return "passed (live silq)"


def run_benchmark(case: BenchmarkCase, repo_root: Optional[str] = None) -> BenchmarkResult:
    """Runs type checking, optimization, visualization, simulation, and behavioral verification."""
    root = repo_root or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    t0 = time.perf_counter()

    silq_status = "n/a"
    if case.silq_file:
        if case.silq_runnable:
            silq_status = run_silq_cli(os.path.join(root, case.silq_file))
        else:
            silq_status = "reference (fragment)"

    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            prog = case.build_program()
            LinearTypeChecker().check(prog)
            raw_count = count_ast_nodes(prog)
            opt_prog = GateOptimizer.optimize(prog)
            opt_count = count_ast_nodes(opt_prog)
            LinearTypeChecker().check(opt_prog)

            _, moments = CircuitVisualizer._build_wires_and_moments(opt_prog)
            circuit_depth = len(moments)

            sim = QuantumSimulator(verify_uncompute=case.verify_uncompute)
            sim.simulate_statevector(opt_prog)
            num_qubits = sim.num_qubits

            # Verify standalone .qute file through QuteCompiler if one is linked
            if case.qute_file:
                qute_path = os.path.join(root, case.qute_file)
                compiled = QuteCompiler().compile(qute_path)
                compiled.draw()
                compiled.to_mermaid()
                compiled.run()

            details = case.verify_behavior()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return BenchmarkResult(
            name=case.name,
            category=case.category,
            origin=case.origin,
            passed=True,
            details=details,
            num_qubits=num_qubits,
            circuit_depth=circuit_depth,
            ast_nodes_raw=raw_count,
            ast_nodes_opt=opt_count,
            silq_cli_status=silq_status,
            elapsed_ms=elapsed_ms,
        )
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return BenchmarkResult(
            name=case.name,
            category=case.category,
            origin=case.origin,
            passed=False,
            details="",
            num_qubits=0,
            circuit_depth=0,
            ast_nodes_raw=0,
            ast_nodes_opt=0,
            silq_cli_status=silq_status,
            elapsed_ms=elapsed_ms,
            error=f"{type(exc).__name__}: {exc}",
        )
