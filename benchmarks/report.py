"""CLI report runner for the Qute regression & Qute-vs-Silq comparison suite.

Usage:
    python3 -m benchmarks.report
    python3 -m benchmarks.report --markdown
    python3 -m benchmarks.report --markdown --output COMPARISON_SILQ.md
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Tuple

from benchmarks.specs import BenchmarkCase, BenchmarkResult, run_benchmark
from benchmarks.suite import get_benchmarks


def run_all(repo_root: str | None = None) -> List[Tuple[BenchmarkCase, BenchmarkResult]]:
    """Executes every benchmark in the suite and returns (case, result) pairs."""
    root = repo_root or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return [(case, run_benchmark(case, repo_root=root)) for case in get_benchmarks()]


def format_terminal_report(rows: List[Tuple[BenchmarkCase, BenchmarkResult]]) -> str:
    """Formats benchmark execution results and Qute-vs-Silq matrix for terminal output."""
    lines: List[str] = []
    passed = sum(1 for _, r in rows if r.passed)
    total = len(rows)

    lines.append("=" * 98)
    lines.append(f"Qute Regression & Silq Behavioral Comparison Suite ({passed}/{total} passed)")
    lines.append("=" * 98)
    header = (
        f"{'Benchmark':<21} {'Origin':<13} {'Status':<6} {'Qubits':>6} {'Depth':>5} "
        f"{'DSL':<10} {'.qute':<11} {'Silq CLI'}"
    )
    lines.append(header)
    lines.append("-" * 98)

    for case, res in rows:
        status = "PASS" if res.passed else "FAIL"
        lines.append(
            f"{case.name:<21} {case.origin:<13} {status:<6} {res.num_qubits:>6} "
            f"{res.circuit_depth:>5} {case.qute_dsl_support:<10} "
            f"{case.qute_standalone_support:<11} {res.silq_cli_status}"
        )
        if res.passed:
            lines.append(f"    -> {res.details}")
        else:
            lines.append(f"    !! ERROR: {res.error}")

    lines.append("=" * 98)
    return "\n".join(lines)


def format_markdown_report(rows: List[Tuple[BenchmarkCase, BenchmarkResult]]) -> str:
    """Generates a complete Markdown comparison report of Qute vs Silq grounded in benchmark runs."""
    passed = sum(1 for _, r in rows if r.passed)
    total = len(rows)

    lines: List[str] = [
        "# Qute vs. Silq: Behavioral Regression Suite & Language Comparison",
        "",
        "This report is generated directly from the runnable benchmark suite (`python3 -m benchmarks.report --markdown`). "
        f"Every benchmark verifies Qute's **linear type checker**, **gate optimizer**, **circuit visualizer**, and **exact pre-measurement quantum state / probability distribution** against the corresponding Silq semantics (`{passed}/{total}` passing).",
        "",
        "## 1. Benchmark Matrix",
        "",
        "| Benchmark | Category | Origin | Status | Qubits | Depth | AST (raw → opt) | Silq | Qute Python DSL | Standalone `.qute` | Verification |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]

    for case, res in rows:
        status = "PASS" if res.passed else "FAIL"
        ast_str = f"{res.ast_nodes_raw} → {res.ast_nodes_opt}"
        detail = (res.details if res.passed else f"ERROR: {res.error}").replace("|", "\\|")
        silq_ref = f"`{case.silq_file}`" if case.silq_file else "spec"
        lines.append(
            f"| `{case.name}` | {case.category} | {case.origin} | **{status}** | "
            f"{res.num_qubits} | {res.circuit_depth} | {ast_str} | "
            f"{case.silq_support} ({silq_ref}) | {case.qute_dsl_support} | "
            f"{case.qute_standalone_support} | {detail} |"
        )

    lines.extend([
        "",
        "## 2. High-Level Pros & Cons: Qute vs. Silq",
        "",
        "| Dimension | Qute (Current State) | Silq (ETH Zürich) |",
        "| :--- | :--- | :--- |",
        "| **Host Ecosystem & Hybrid Algorithms** | **Pro:** Embedded in Python, making classical post-processing (GF(2) elimination in Simon, continued fractions in Shor) effortless and zero-boilerplate. | **Con:** Unified language requires writing classical math (`gcd`, continued fractions, GF(2) arrays) inside Silq's rigid type system. |",
        "| **Register Initializers & Built-ins** | **Pro:** Declarative `= all` / `= 5` initializers, masked register gates (`mask=0b011`), and high-level `QFT`/`mod_exp` keep circuits concise. | **Con:** Requires explicit `for` loops to Hadamard registers; no built-in masked gates or `mod_exp` primitive. |",
        "| **Automatic Uncomputation Safety** | **Pro:** Hidden `scope` uncomputation is statically verified by `LinearTypeChecker` (`qfree` + dependency preservation, proved in Lean 4 `formal/Qute/Uncompute.lean`) with zero user annotations. | **Pro:** Static `qfree`/`lifted` effect system proves safe automatic uncomputation at compile time and supports `forget(x=y)` (requires annotations on functions). |",
        "| **Classical Control & Feed-Forward** | **Con:** Classical variables (`Cbool`, `Cint`) are currently measurement sinks only; protocols like Teleportation need deferred-measurement workarounds. | **Pro:** First-class classical `if`/`while`, mid-circuit measurement, and feed-forward (`teleportation.slq`, `shor.slq`, `dlog.slq`). |",
        "| **Functions, Generics & Oracles** | **Con:** No user-defined Qute functions (`def`), register-size generics, higher-order oracles, or `reverse(U)` operator in `.qute` syntax. | **Pro:** First-class parameterized functions (`QFT[n]`), `mfree` `reverse(...)`, and higher-order `lifted` oracles (`grover.slq`, `phaseEstimation.slq`). |",
        "| **Quantum Expressions & Predicates** | **Con:** No quantum-quantum arithmetic, comparisons (`cand != 0`, `x < N`), or bare `phase(pi)` statement; Grover requires nested `ifq` + bit-flip masks. | **Pro:** High-level expressions (`if cand != 0 { phase(pi); }`, `x < N`, `r = r * x % p`) synthesize reversible logic cleanly. |",
        "| **Standalone Language Maturity** | **Con:** Standalone `.qute` currently supports 4/13 benchmarks natively (missing `for`, `def`, `H`/`Y`/`Z`/`Phase`/`Swap`, floats, classical control). | **Pro:** Single cohesive standalone language with full CLI runner (`silq --run`). |",
        "| **Visualization & Debugging** | **Pro:** Built-in ASCII & Mermaid circuit visualization plus deterministic `simulate_statevector` / `register_probabilities` inspection. | **Con:** No built-in circuit diagram generator; primarily a simulator/interpreter. |",
        "",
        "## 3. Per-Benchmark Language Notes",
        "",
    ])

    for case, _ in rows:
        lines.append(f"### `{case.name}` ({case.category})")
        lines.append(f"*{case.description}*")
        if case.silq_file:
            lines.append(f"- **Silq reference:** `{case.silq_file}`")
        if case.qute_file:
            lines.append(f"- **Standalone Qute:** `{case.qute_file}`")
        for p in case.qute_pros:
            lines.append(f"- **Qute pro:** {p}")
        for c in case.qute_cons:
            lines.append(f"- **Qute con:** {c}")
        for p in case.silq_pros:
            lines.append(f"- **Silq pro:** {p}")
        for c in case.silq_cons:
            lines.append(f"- **Silq con:** {c}")
        lines.append("")

    lines.extend([
        "## 4. Running & Extending the Suite",
        "",
        "```bash",
        "# Run as part of the full unittest regression suite",
        "python3 -m unittest discover -v",
        "",
        "# Print the terminal comparison table",
        "python3 -m benchmarks.report",
        "",
        "# Regenerate this Markdown comparison report",
        "python3 -m benchmarks.report --markdown --output COMPARISON_SILQ.md",
        "```",
        "",
        "> **Note on live Silq execution:** If the ETH Zürich `silq` binary is installed on `PATH`, `benchmarks/specs.py` automatically invokes `silq --run` on standalone runnable `.slq` files alongside the exact mathematical verification.",
        "",
    ])

    return "\n".join(lines)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Qute regression & Silq comparison benchmarks.")
    parser.add_argument("--markdown", action="store_true", help="Emit Markdown comparison report.")
    parser.add_argument("--output", type=str, default=None, help="Write report output to a file path.")
    args = parser.parse_args(argv)

    rows = run_all()
    report = format_markdown_report(rows) if args.markdown else format_terminal_report(rows)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"Wrote benchmark report to {args.output}")
    else:
        print(report)

    return 0 if all(r.passed for _, r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
