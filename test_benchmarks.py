"""Unittest regression suite driving all Qute & Qute-vs-Silq benchmarks."""

import os
import unittest

from benchmarks.report import format_markdown_report, format_terminal_report, run_all
from benchmarks.specs import BenchmarkCase, run_benchmark
from benchmarks.suite import get_benchmarks
from compiler import Cbool, Hadamard, Measure, Program, Qbool, QuantumSimulator

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))


class TestBenchmarks(unittest.TestCase):
    """Runs every registered benchmark as an individual regression test."""

    def test_statevector_rejects_ops_after_measure(self):
        b1 = Qbool("b1")
        b2 = Qbool("b2")
        c1 = Cbool("c1")
        c2 = Cbool("c2")
        prog = Program([b1, b2, c1, c2, Measure(b1, c1), Hadamard(b2), Measure(b2, c2)])
        with self.assertRaises(ValueError):
            QuantumSimulator().simulate_statevector(prog)

    def test_report_generators(self):
        rows = run_all(repo_root=REPO_ROOT)
        self.assertGreaterEqual(len(rows), 13)
        for case, res in rows:
            self.assertTrue(res.passed, f"Benchmark '{case.name}' failed: {res.error}")

        term = format_terminal_report(rows)
        self.assertIn("Qute Regression & Silq Behavioral Comparison Suite", term)
        self.assertIn("qft_equivalence", term)

        md = format_markdown_report(rows)
        self.assertIn("# Qute vs. Silq", md)
        self.assertIn("shor_period_finding", md)
        self.assertIn("ancilla_uncompute", md)


def _make_benchmark_test(case: BenchmarkCase):
    def _test(self: unittest.TestCase):
        res = run_benchmark(case, repo_root=REPO_ROOT)
        self.assertTrue(
            res.passed,
            f"Benchmark '{case.name}' failed: {res.error}",
        )
        self.assertGreater(res.num_qubits, 0)
        self.assertGreater(res.circuit_depth, 0)
        if case.silq_file:
            self.assertTrue(
                os.path.exists(os.path.join(REPO_ROOT, case.silq_file)),
                f"Referenced Silq file missing: {case.silq_file}",
            )
        if case.qute_file:
            self.assertTrue(
                os.path.exists(os.path.join(REPO_ROOT, case.qute_file)),
                f"Referenced Qute file missing: {case.qute_file}",
            )

    _test.__name__ = f"test_benchmark_{case.name}"
    _test.__doc__ = case.description
    return _test


for _case in get_benchmarks():
    setattr(TestBenchmarks, f"test_benchmark_{_case.name}", _make_benchmark_test(_case))


if __name__ == "__main__":
    unittest.main()
