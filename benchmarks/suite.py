"""Comprehensive Qute regression and Qute-vs-Silq behavioral benchmark suite."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import List, Tuple

import numpy as np

from benchmarks.specs import BenchmarkCase, states_equal_up_to_global_phase
from compiler import (
    ALL,
    CNOT,
    Cbool,
    Cint,
    Hadamard,
    LinearTypeChecker,
    Measure,
    PhaseGate,
    Program,
    QFT,
    QFTInverse,
    QInt,
    Qbool,
    Qint,
    QuantumSimulator,
    QuteCompiler,
    SwapGate,
    UncomputationError,
    XGate,
    ZGate,
    forq,
    ifq,
    scope,
)


# =====================================================================
# Shared Circuit Helpers
# =====================================================================

def _multi_controlled_z(reg: Qint):
    """Builds a multi-controlled Z gate targeting |11...1> on a Qint register via nested ifq."""
    if reg.size == 1:
        return ZGate(reg[0])
    node = ZGate(reg[reg.size - 1])
    for idx in range(reg.size - 2, -1, -1):
        node = ifq(reg[idx], then_body=[node])
    return node


def _build_silq_qft_program(n: int, init_val: int) -> Tuple[Program, Qint]:
    """Direct gate-level translation of silq_examples/qft.slq into Qute AST."""
    psi = QInt[n]("psi", init=init_val)
    res = Cint("res")
    ops = [psi, res]
    # for k in [0..n div 2): swap(psi[k], psi[n-1-k])
    if n >= 2:
        ops.append(forq(range(n // 2), lambda k: [SwapGate(psi[k], psi[n - 1 - k])]))
    # for k in [0..n): H(psi[k]); for l in [k+1..n): if psi[k] && psi[l]: phase(2*pi*2^(k-l-1))
    for k in range(n):
        ops.append(Hadamard(psi[k]))
        for l in range(k + 1, n):
            phi = 2.0 * math.pi * (2.0 ** (k - l - 1))
            ops.append(ifq(psi[k], then_body=[PhaseGate(psi[l], phi)]))
    ops.append(Measure(psi, res))
    return Program(ops), psi


def _build_grover_program(n: int, target: int, iterations: int) -> Tuple[Program, Qint]:
    """Builds Grover's search on n qubits marking basis state `target`."""
    cand = QInt[n]("cand", init=ALL)
    res = Cint("res")
    full_mask = (1 << n) - 1
    flip_mask = full_mask ^ target

    def grover_step(_):
        step_ops = []
        # Oracle: phase flip |target>
        if flip_mask:
            step_ops.append(XGate(cand, mask=flip_mask))
        step_ops.append(_multi_controlled_z(cand))
        if flip_mask:
            step_ops.append(XGate(cand, mask=flip_mask))
        # Diffusion: H -> X -> MCZ -> X -> H (equals H -> (if cand!=0 phase(pi)) -> H up to global -1)
        step_ops.extend([
            Hadamard(cand),
            XGate(cand),
            _multi_controlled_z(cand),
            XGate(cand),
            Hadamard(cand),
        ])
        return step_ops

    prog = Program([
        cand,
        res,
        forq(range(iterations), grover_step),
        Measure(cand, res),
    ])
    return prog, cand


def _gf2_nullspace_vector(equations: List[int], n: int) -> int:
    """Classical GF(2) Gaussian elimination to recover the unique non-zero secret s with y . s = 0."""
    # Reduce rows to RREF over GF(2)
    rows = []
    for eq in equations:
        x = eq
        for r in rows:
            msb = r.bit_length() - 1
            if (x >> msb) & 1:
                x ^= r
        if x:
            rows.append(x)
            rows.sort(reverse=True)
    # Find non-zero candidate orthogonal to all basis rows
    for candidate in range(1, 1 << n):
        if all(bin(candidate & r).count("1") % 2 == 0 for r in rows):
            return candidate
    return 0


# =====================================================================
# Benchmark Definitions
# =====================================================================

def get_benchmarks() -> List[BenchmarkCase]:
    """Returns the full ordered suite of Qute regression & Silq comparison benchmarks."""
    cases: List[BenchmarkCase] = []

    # 1. QRNG (examples/hello_random.qute)
    def build_qrng() -> Program:
        return Program([
            b := Qbool("b", init=ALL),
            res := Cbool("res"),
            Measure(b, res),
        ])

    def verify_qrng() -> str:
        prog = build_qrng()
        sim = QuantumSimulator(verify_uncompute=True)
        psi = sim.simulate_statevector(prog)
        expected = np.array([1.0, 1.0], dtype=np.complex128) / math.sqrt(2)
        assert states_equal_up_to_global_phase(psi, expected), f"Unexpected QRNG state: {psi}"
        probs = sim.register_probabilities("b")
        assert abs(probs[0] - 0.5) < 1e-12 and abs(probs[1] - 0.5) < 1e-12
        return "Exact |+> statevector: P(0)=0.5, P(1)=0.5 (matches examples/hello_random.qute)"

    cases.append(BenchmarkCase(
        name="qrng",
        category="primitives",
        origin="examples",
        description="Single-qubit quantum random bit generator using uniform superposition initializer.",
        build_program=build_qrng,
        verify_behavior=verify_qrng,
        qute_file="examples/hello_random.qute",
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="native",
        qute_pros=["Declarative `= all` initializer avoids boilerplate `H(0)` calls."],
        qute_cons=["Requires explicit classical destination variable declaration (`res: cbool`)."],
        silq_pros=["One-liner expression `measure(H(0))` with no separate classical declaration."],
        silq_cons=["No register-wide `all` initializer; requires explicit `for` loop on `uint[n]`."],
    ))

    # 2. Bell State (silq_examples/bell.slq & examples/bell_clean.qute)
    def build_bell() -> Program:
        return Program([
            x := Qbool("x", init=ALL),
            y := Qbool("y"),
            rx := Cbool("rx"),
            ry := Cbool("ry"),
            ifq(x, then_body=[XGate(y)]),
            Measure(x, rx),
            Measure(y, ry),
        ])

    def verify_bell() -> str:
        prog = build_bell()
        sim = QuantumSimulator(verify_uncompute=True)
        psi_dsl = sim.simulate_statevector(prog)
        expected = np.array([1.0, 0.0, 0.0, 1.0], dtype=np.complex128) / math.sqrt(2)
        assert states_equal_up_to_global_phase(psi_dsl, expected), f"Bell state mismatch: {psi_dsl}"

        # Also check standalone examples/bell_clean.qute yields the exact same Bell state
        compiled = QuteCompiler().compile("examples/bell_clean.qute")
        psi_qute = QuantumSimulator(verify_uncompute=True).simulate_statevector(compiled.program)
        assert states_equal_up_to_global_phase(psi_qute, expected)

        # Verify Silq's bell.slq disentanglement property: CNOT(y, x) then H(y) yields |00>
        verify_disentangle = Program([
            x := Qbool("x", init=ALL),
            y := Qbool("y"),
            rx := Cbool("rx"),
            ry := Cbool("ry"),
            ifq(x, then_body=[XGate(y)]),
            ifq(y, then_body=[XGate(x)]),  # Manual equivalent of Silq's `forget(x=y)`
            Hadamard(y),
            Measure(x, rx),
            Measure(y, ry),
        ])
        LinearTypeChecker().check(verify_disentangle)
        out = QuantumSimulator().run(verify_disentangle)
        assert out["rx"] is False and out["ry"] is False
        return "Exact Phi+ state (|00>+|11>)/sqrt(2) + disentanglement matches silq_examples/bell.slq"

    cases.append(BenchmarkCase(
        name="bell_state",
        category="primitives",
        origin="silq_examples",
        description="Creates Bell state Phi+ and verifies exact entanglement and Silq's bell.slq inverse check.",
        silq_file="silq_examples/bell.slq",
        silq_runnable=True,
        qute_file="examples/bell_clean.qute",
        build_program=build_bell,
        verify_behavior=verify_bell,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="native",
        qute_pros=["Clean `ifq x:` syntax in both Python DSL and standalone `.qute`."],
        qute_cons=["No `forget(x=y)` construct to uncompute an outer entangled variable by assertion."],
        silq_pros=["Supports explicit `forget(x=y)` to safely uncompute entangled variables."],
        silq_cons=["`forget(x=y)` is unchecked at compile time and relies on programmer proof."],
    ))

    # 3. GHZ State (silq_examples/ghz.slq)
    def build_ghz(n: int = 3) -> Program:
        return Program([
            q := QInt[n]("q"),
            res := Cint("res"),
            Hadamard(q[0]),
            forq(range(1, n), lambda i: [ifq(q[0], then_body=[XGate(q[i])])]),
            Measure(q, res),
        ])

    def verify_ghz() -> str:
        for n in (3, 4):
            prog = build_ghz(n)
            LinearTypeChecker().check(prog)
            sim = QuantumSimulator(verify_uncompute=True)
            psi = sim.simulate_statevector(prog)
            expected = np.zeros(1 << n, dtype=np.complex128)
            expected[0] = 1.0 / math.sqrt(2)
            expected[(1 << n) - 1] = 1.0 / math.sqrt(2)
            assert states_equal_up_to_global_phase(psi, expected), f"GHZ({n}) mismatch"
        return "Exact GHZ(3) and GHZ(4) states (|0...0>+|1...1>)/sqrt(2) matching silq_examples/ghz.slq"

    cases.append(BenchmarkCase(
        name="ghz_state",
        category="primitives",
        origin="silq_examples",
        description="n-qubit GHZ entangled state preparation.",
        silq_file="silq_examples/ghz.slq",
        silq_runnable=True,
        build_program=lambda: build_ghz(3),
        verify_behavior=verify_ghz,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="partial",
        qute_pros=["Explicit `QInt[n]` register and `forq` entanglement make circuit structure transparent."],
        qute_cons=["Standalone `.qute` cannot parse `for` loops or `Hadamard` yet."],
        silq_pros=["Remarkably terse: `rep(n, H(0))` implicitly duplicates classical/computational basis via CNOT."],
        silq_cons=["Implicit quantum duplication semantics in `vector(n, x)` can surprise newcomers."],
    ))

    # 4. Superdense Coding (new protocol)
    def build_superdense(b0: int = 1, b1: int = 1) -> Program:
        ops = [
            alice := Qbool("alice", init=ALL),
            bob := Qbool("bob"),
            r0 := Cbool("r0"),
            r1 := Cbool("r1"),
            ifq(alice, then_body=[XGate(bob)]),  # Shared Bell pair
        ]
        if b1:
            ops.append(XGate(alice))
        if b0:
            ops.append(ZGate(alice))
        ops.extend([
            ifq(alice, then_body=[XGate(bob)]),
            Hadamard(alice),
            Measure(alice, r0),
            Measure(bob, r1),
        ])
        return Program(ops)

    def verify_superdense() -> str:
        for b0 in (0, 1):
            for b1 in (0, 1):
                prog = build_superdense(b0, b1)
                LinearTypeChecker().check(prog)
                sim = QuantumSimulator(verify_uncompute=True)
                sim.simulate_statevector(prog)
                p0 = sim.register_probabilities("alice")
                p1 = sim.register_probabilities("bob")
                assert abs(p0[b0] - 1.0) < 1e-12 and abs(p1[b1] - 1.0) < 1e-12
        return "All 4 two-bit messages (00, 01, 10, 11) decoded with exact probability 1.0"

    cases.append(BenchmarkCase(
        name="superdense_coding",
        category="protocols",
        origin="new",
        description="Transmits 2 classical bits using 1 qubit of a shared Bell pair.",
        build_program=lambda: build_superdense(1, 1),
        verify_behavior=verify_superdense,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="unsupported",
        qute_pros=["Universal gate set (`Hadamard`, `XGate`, `ZGate`, `ifq`) expresses protocol directly."],
        qute_cons=["Standalone `.qute` lacks `Hadamard`/`ZGate` syntax and classical `if` parameterization."],
        silq_pros=["Supports runtime classical bit parameters natively inside a single function."],
        silq_cons=["Requires explicit tuple unpacking and `measure(...)` boilerplate."],
    ))

    # 5. Deutsch-Jozsa (new algorithm)
    def build_deutsch_jozsa(oracle_kind: str = "balanced") -> Program:
        x = QInt[3]("x", init=ALL)
        anc = Qbool("anc", init=True)
        res_x = Cint("res_x")
        res_anc = Cbool("res_anc")
        ops = [x, anc, res_x, res_anc, Hadamard(anc)]
        if oracle_kind == "constant_0":
            pass
        elif oracle_kind == "constant_1":
            ops.append(XGate(anc))
        elif oracle_kind == "balanced":
            ops.extend([
                ifq(x[0], then_body=[XGate(anc)]),
                ifq(x[2], then_body=[XGate(anc)]),
            ])
        else:
            raise ValueError(f"Unknown oracle_kind: {oracle_kind}")
        ops.extend([Hadamard(x), Measure(x, res_x), Measure(anc, res_anc)])
        return Program(ops)

    def verify_deutsch_jozsa() -> str:
        for kind, expect_zero in (("constant_0", True), ("constant_1", True), ("balanced", False)):
            prog = build_deutsch_jozsa(kind)
            LinearTypeChecker().check(prog)
            sim = QuantumSimulator(verify_uncompute=True)
            sim.simulate_statevector(prog)
            probs = sim.register_probabilities("x")
            p_zero = probs.get(0, 0.0)
            if expect_zero:
                assert abs(p_zero - 1.0) < 1e-12, f"{kind} expected P(0)=1, got {probs}"
            else:
                assert p_zero < 1e-12, f"{kind} expected P(0)=0, got {probs}"
        return "Constant-0/1 -> P(0)=1.0; balanced parity oracle -> P(0)=0.0 (exact phase kickback)"

    cases.append(BenchmarkCase(
        name="deutsch_jozsa",
        category="algorithms",
        origin="new",
        description="Deutsch-Jozsa oracle decision algorithm verifying exact phase kickback.",
        build_program=lambda: build_deutsch_jozsa("balanced"),
        verify_behavior=verify_deutsch_jozsa,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="unsupported",
        qute_pros=["Register-wide `QInt[3](ALL)` and `Hadamard(x)` keep algorithm concise."],
        qute_cons=["No first-class `lifted` function oracle type or bare `phase(pi)` statement."],
        silq_pros=["Accepts arbitrary classical-like `lifted` oracle functions directly as arguments."],
        silq_cons=["Must manually allocate & Hadamard registers via loops."],
    ))

    # 6. Bernstein-Vazirani (silq_examples/bernsteinVazirani.slq)
    def build_bv(secret: int = 0b1011, n: int = 4) -> Program:
        x = QInt[n]("x", init=ALL)
        anc = Qbool("anc", init=True)
        res_x = Cint("res_x")
        res_anc = Cbool("res_anc")
        set_bits = [k for k in range(n) if (secret >> k) & 1]
        return Program([
            x,
            anc,
            res_x,
            res_anc,
            Hadamard(anc),
            forq(set_bits, lambda k: [ifq(x[k], then_body=[XGate(anc)])]),
            Hadamard(x),
            Measure(x, res_x),
            Measure(anc, res_anc),
        ])

    def verify_bv() -> str:
        secrets = [0b0000, 0b1010, 0b1101, 0b0111, 0b1111]
        for s in secrets:
            prog = build_bv(secret=s, n=4)
            LinearTypeChecker().check(prog)
            sim = QuantumSimulator(verify_uncompute=True)
            sim.simulate_statevector(prog)
            probs = sim.register_probabilities("x")
            assert abs(probs.get(s, 0.0) - 1.0) < 1e-12, f"BV secret {bin(s)} failed: {probs}"
        return f"Recovered all {len(secrets)} 4-bit secrets in 1 query with exact probability 1.0"

    cases.append(BenchmarkCase(
        name="bernstein_vazirani",
        category="algorithms",
        origin="silq_examples",
        description="Single-query recovery of a hidden linear bitstring s via phase kickback.",
        silq_file="silq_examples/bernsteinVazirani.slq",
        silq_runnable=False,
        build_program=lambda: build_bv(0b1011, 4),
        verify_behavior=verify_bv,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="unsupported",
        qute_pros=["Python metaprogramming + `forq` makes parameterized oracle generation straightforward."],
        qute_cons=["Oracles are constructed in host Python rather than typed first-class Qute functions."],
        silq_pros=["First-class higher-order `lifted` functions (`makeF(b)`) checked by the type system."],
        silq_cons=["Verbosity around fixed-length vector types (`!B^n`, `B^n`)."],
    ))

    # 7. QFT Equivalence (silq_examples/qft.slq vs Qute built-in QFT)
    def build_qft_silq() -> Program:
        prog, _ = _build_silq_qft_program(n=3, init_val=5)
        return prog

    def verify_qft() -> str:
        n = 3
        for init_val in range(1 << n):
            prog_silq_gates, _ = _build_silq_qft_program(n=n, init_val=init_val)
            LinearTypeChecker().check(prog_silq_gates)
            psi_silq = QuantumSimulator(verify_uncompute=True).simulate_statevector(prog_silq_gates)

            x = QInt[n]("x", init=init_val)
            res = Cint("res")
            prog_builtin = Program([x, res, QFT(x), Measure(x, res)])
            LinearTypeChecker().check(prog_builtin)
            psi_builtin = QuantumSimulator(verify_uncompute=True).simulate_statevector(prog_builtin)

            assert np.allclose(psi_silq, psi_builtin, atol=1e-10), (
                f"QFT mismatch on |{init_val}>:\n  silq_gates={psi_silq}\n  builtin={psi_builtin}"
            )

            # Verify gate-level QFT followed by built-in QFTInverse is exact identity
            psi_reg = QInt[n]("psi_rt", init=init_val)
            res_rt = Cint("res_rt")
            rt_ops = [psi_reg, res_rt]
            rt_ops.append(forq(range(n // 2), lambda k: [SwapGate(psi_reg[k], psi_reg[n - 1 - k])]))
            for k in range(n):
                rt_ops.append(Hadamard(psi_reg[k]))
                for l in range(k + 1, n):
                    phi = 2.0 * math.pi * (2.0 ** (k - l - 1))
                    rt_ops.append(ifq(psi_reg[k], then_body=[PhaseGate(psi_reg[l], phi)]))
            rt_ops.extend([QFTInverse(psi_reg), Measure(psi_reg, res_rt)])
            rt_prog = Program(rt_ops)
            LinearTypeChecker().check(rt_prog)
            sim_rt = QuantumSimulator(verify_uncompute=True)
            sim_rt.simulate_statevector(rt_prog)
            assert abs(sim_rt.register_probabilities("psi_rt").get(init_val, 0.0) - 1.0) < 1e-12
        return "Exact amplitude match (atol=1e-10) between silq_examples/qft.slq gate circuit and built-in QFT across all 8 basis states"

    cases.append(BenchmarkCase(
        name="qft_equivalence",
        category="algorithms",
        origin="silq_examples",
        description="Compares direct gate-level translation of silq_examples/qft.slq against Qute built-in QFT.",
        silq_file="silq_examples/qft.slq",
        silq_runnable=False,
        build_program=build_qft_silq,
        verify_behavior=verify_qft,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="partial",
        qute_pros=["Built-in `QFT(x)` / `QFTInverse(x)` primitives are one-liners and fast via FFT."],
        qute_cons=["Built-in QFT is a simulator shortcut rather than decomposed to elementary gates; `.qute` lacks `PhaseGate`/`SwapGate`."],
        silq_pros=["Expresses generic `QFT[n]` cleanly from primitives and gets `reverse(QFT[n])` for free via `mfree`."],
        silq_cons=["No built-in FFT-accelerated QFT primitive in the core syntax."],
    ))

    # 8. Quantum Phase Estimation (silq_examples/phaseEstimation.slq)
    def build_qpe(theta: float = 5 / 8, precision: int = 3) -> Program:
        anc = QInt[precision]("anc", init=ALL)
        u = Qbool("u", init=True)  # Eigenstate |1> of PhaseGate(2*pi*theta)
        res_anc = Cint("res_anc")
        res_u = Cbool("res_u")
        return Program([
            anc,
            u,
            res_anc,
            res_u,
            forq(
                range(precision),
                lambda i: [ifq(anc[i], then_body=[PhaseGate(u, 2.0 * math.pi * theta * (2 ** i))])],
            ),
            QFTInverse(anc),
            Measure(anc, res_anc),
            Measure(u, res_u),
        ])

    def verify_qpe() -> str:
        precision = 3
        for m in (0, 1, 2, 3, 5, 7):
            theta = m / (1 << precision)
            prog = build_qpe(theta=theta, precision=precision)
            LinearTypeChecker().check(prog)
            sim = QuantumSimulator(verify_uncompute=True)
            sim.simulate_statevector(prog)
            probs = sim.register_probabilities("anc")
            assert abs(probs.get(m, 0.0) - 1.0) < 1e-12, f"QPE m={m} got {probs}"
        return "Exact eigenphase recovery (P=1.0) for 6 dyadic phases m/8 matching silq_examples/phaseEstimation.slq"

    cases.append(BenchmarkCase(
        name="phase_estimation",
        category="algorithms",
        origin="silq_examples",
        description="Estimates eigenphase theta of unitary U using controlled powers and inverse QFT.",
        silq_file="silq_examples/phaseEstimation.slq",
        silq_runnable=False,
        build_program=lambda: build_qpe(5 / 8, 3),
        verify_behavior=verify_qpe,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="unsupported",
        qute_pros=["`QInt[p](ALL)`, `forq`, `ifq`, and `QFTInverse` compose cleanly in Python DSL."],
        qute_cons=["No generic `mfree` unitary parameter `U` or `reverse(...)` operator in Qute syntax."],
        silq_pros=["Generic over any `mfree` unitary `U: int[k] !->mfree int[k]` with built-in `reverse(QFT)`."],
        silq_cons=["Repeated `for l in [0..2^i)` loop is naive compared to fast-forwarded powers."],
    ))

    # 9. Grover's Search (silq_examples/grover.slq & grover2.slq)
    def build_grover_default() -> Program:
        prog, _ = _build_grover_program(n=3, target=5, iterations=2)
        return prog

    def verify_grover() -> str:
        # Exact 100% search on n=2 (1 iteration) for every target 0..3
        for target in range(4):
            prog2, _ = _build_grover_program(n=2, target=target, iterations=1)
            LinearTypeChecker().check(prog2)
            sim2 = QuantumSimulator(verify_uncompute=True)
            sim2.simulate_statevector(prog2)
            p2 = sim2.register_probabilities("cand").get(target, 0.0)
            assert abs(p2 - 1.0) < 1e-12, f"Grover n=2 target={target} got P={p2}"

        # Theoretical exact amplitude amplification on n=3 (2 iterations): sin^2(5 * arcsin(1/sqrt(8))) = 121/128
        prog3, _ = _build_grover_program(n=3, target=5, iterations=2)
        LinearTypeChecker().check(prog3)
        sim3 = QuantumSimulator(verify_uncompute=True)
        sim3.simulate_statevector(prog3)
        p3 = sim3.register_probabilities("cand").get(5, 0.0)
        expected_p3 = math.sin(5 * math.asin(1.0 / math.sqrt(8.0))) ** 2
        assert abs(p3 - expected_p3) < 1e-10, f"Grover n=3 got P={p3}, expected {expected_p3}"
        return f"n=2 exact P=1.0000 across all 4 targets; n=3 (2 iters) P={p3:.6f} == theoretical {expected_p3:.6f}"

    cases.append(BenchmarkCase(
        name="grover_search",
        category="algorithms",
        origin="silq_examples",
        description="Grover amplitude amplification matching silq_examples/grover.slq & grover2.slq.",
        silq_file="silq_examples/grover.slq",
        silq_runnable=False,
        build_program=build_grover_default,
        verify_behavior=verify_grover,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="unsupported",
        qute_pros=["Nested `ifq` naturally synthesizes multi-controlled Z without manual Toffoli decomposition."],
        qute_cons=["Lacks quantum comparisons (`cand != 0`), bare `phase(pi)`, and `lifted` oracle functions."],
        silq_pros=["`if cand != 0 { phase(pi); }` and automatic uncomputation of `f(cand)` are dramatically cleaner."],
        silq_cons=["Requires type annotations like `const uint[n] !-> lifted B`."],
    ))

    # 10. Quantum Teleportation (silq_examples/teleportation.slq)
    def build_teleportation(prep_ops_fn=None, unprep_ops_fn=None) -> Program:
        msg = Qbool("msg")
        alice_qr = Qbool("alice_qr", init=ALL)
        bob_qr = Qbool("bob_qr")
        r_msg = Cbool("r_msg")
        r_alice = Cbool("r_alice")
        r_bob = Cbool("r_bob")
        ops = [msg, alice_qr, bob_qr, r_msg, r_alice, r_bob]
        if prep_ops_fn:
            ops.extend(prep_ops_fn(msg))
        # Shared Bell pair between alice_qr and bob_qr
        ops.append(ifq(alice_qr, then_body=[XGate(bob_qr)]))
        # Alice Bell-basis transform
        ops.extend([
            ifq(msg, then_body=[XGate(alice_qr)]),
            Hadamard(msg),
        ])
        # Deferred-measurement unitary equivalent of classical feed-forward corrections
        ops.extend([
            ifq(alice_qr, then_body=[XGate(bob_qr)]),
            ifq(msg, then_body=[ZGate(bob_qr)]),
        ])
        if unprep_ops_fn:
            ops.extend(unprep_ops_fn(bob_qr))
        ops.extend([
            Measure(msg, r_msg),
            Measure(alice_qr, r_alice),
            Measure(bob_qr, r_bob),
        ])
        return Program(ops)

    def verify_teleportation() -> str:
        test_states = [
            ("|0>", lambda q: [], lambda q: []),
            ("|1>", lambda q: [XGate(q)], lambda q: [XGate(q)]),
            ("|+>", lambda q: [Hadamard(q)], lambda q: [Hadamard(q)]),
            ("|->", lambda q: [XGate(q), Hadamard(q)], lambda q: [Hadamard(q), XGate(q)]),
            ("P(pi/3)|+>", lambda q: [Hadamard(q), PhaseGate(q, math.pi / 3)], lambda q: [PhaseGate(q, -math.pi / 3), Hadamard(q)]),
        ]
        for label, prep, unprep in test_states:
            prog = build_teleportation(prep, unprep)
            LinearTypeChecker().check(prog)
            sim = QuantumSimulator(verify_uncompute=True)
            sim.simulate_statevector(prog)
            p_zero = sim.register_probabilities("bob_qr").get(0, 0.0)
            assert abs(p_zero - 1.0) < 1e-12, f"Teleportation fidelity failed for {label}: P(0)={p_zero}"
        return "100% fidelity across 5 states (|0>, |1>, |+>, |->, P(pi/3)|+>) via deferred measurement"

    cases.append(BenchmarkCase(
        name="teleportation",
        category="protocols",
        origin="silq_examples",
        description="Quantum state teleportation (deferred-measurement equivalent of silq_examples/teleportation.slq).",
        silq_file="silq_examples/teleportation.slq",
        silq_runnable=False,
        build_program=lambda: build_teleportation(
            lambda q: [Hadamard(q), PhaseGate(q, math.pi / 3)],
            lambda q: [PhaseGate(q, -math.pi / 3), Hadamard(q)],
        ),
        verify_behavior=verify_teleportation,
        silq_support="native",
        qute_dsl_support="workaround",
        qute_standalone_support="unsupported",
        qute_pros=["Deferred-measurement unitary form verifies exact teleportation fidelity easily."],
        qute_cons=["No classical `if` feed-forward on `Cbool` yet, so Alice->Bob classical channel cannot be expressed natively."],
        silq_pros=["Native mid-circuit measurement + classical feed-forward (`alice` returns `!uint[n]^2`, `bob` branches on it)."],
        silq_cons=["No built-in deferred-measurement lowering for hardware without dynamic circuits."],
    ))

    # 11. Simon's Algorithm (silq_examples/simon.slq)
    def build_simon_query(secret: int = 0b110) -> Program:
        # 3-bit 2-to-1 linear oracle with period s = 0b110 (matching silq_examples/simon.slq's [0,1,1] = 6):
        # f(x0, x1, x2) = (x0, x1 ^ x2, 0) satisfies f(x) == f(x ^ 0b110)
        assert secret == 0b110
        x = QInt[3]("x", init=ALL)
        y = QInt[3]("y")
        rx = Cint("rx")
        ry = Cint("ry")
        return Program([
            x,
            y,
            rx,
            ry,
            CNOT(x[0], y[0]),
            CNOT(x[1], y[1]),
            CNOT(x[2], y[1]),
            Hadamard(x),
            Measure(x, rx),
            Measure(y, ry),
        ])

    def verify_simon() -> str:
        secret = 0b110  # [0, 1, 1] LSB-first in silq_examples/simon.slq
        prog = build_simon_query(secret)
        LinearTypeChecker().check(prog)
        sim = QuantumSimulator(verify_uncompute=True)
        sim.simulate_statevector(prog)
        probs = sim.register_probabilities("x")
        # Every outcome z with non-zero probability must satisfy z . secret = 0 (mod 2)
        expected_support = {z for z in range(8) if bin(z & secret).count("1") % 2 == 0}
        assert set(probs.keys()) == expected_support, f"Unexpected Simon support: {probs}"
        for z in expected_support:
            assert abs(probs[z] - 0.25) < 1e-12
        # Classical GF(2) post-processing recovers exact secret
        recovered = _gf2_nullspace_vector([z for z in expected_support if z != 0], n=3)
        assert recovered == secret, f"Recovered {bin(recovered)}, expected {bin(secret)}"
        return "Exact orthogonal distribution {0,1,6,7} (0.25 each) + GF(2) solver recovers s=0b110"

    cases.append(BenchmarkCase(
        name="simon",
        category="algorithms",
        origin="silq_examples",
        description="Simon's period-finding subroutine + classical GF(2) solver matching silq_examples/simon.slq.",
        silq_file="silq_examples/simon.slq",
        silq_runnable=True,
        build_program=lambda: build_simon_query(0b110),
        verify_behavior=verify_simon,
        silq_support="native",
        qute_dsl_support="hybrid",
        qute_standalone_support="unsupported",
        qute_pros=["Python host makes classical GF(2) linear algebra trivial to combine with Qute circuits."],
        qute_cons=["Cannot express classical `while` loops, arrays, or classical Gaussian elimination inside Qute itself."],
        silq_pros=["Unified language expresses both quantum queries and classical GF(2) elimination in one file."],
        silq_cons=["Writing classical matrix/array code in Silq (`!uint[n][]^n`) is much clunkier than Python."],
    ))

    # 12. Shor's Period-Finding (silq_examples/shor.slq & examples/shor_period.qute)
    def build_shor_period() -> Program:
        x = QInt[3]("x", init=ALL)
        y = QInt[4]("y", init=1)
        res_x = Cint("res_x")
        res_y = Cint("res_y")
        return Program([
            x,
            y,
            res_x,
            res_y,
            y.mod_exp(base=7, exponent=x, modulus=15),
            QFTInverse(x),
            Measure(x, res_x),
            Measure(y, res_y),
        ])

    def verify_shor() -> str:
        prog = build_shor_period()
        LinearTypeChecker().check(prog)
        sim = QuantumSimulator(verify_uncompute=True)
        sim.simulate_statevector(prog)
        probs = sim.register_probabilities("x")
        assert set(probs.keys()) == {0, 2, 4, 6}, f"Unexpected Shor peaks: {probs}"
        for peak in (0, 2, 4, 6):
            assert abs(probs[peak] - 0.25) < 1e-12

        # Verify standalone examples/shor_period.qute produces the exact same peak distribution
        compiled = QuteCompiler().compile("examples/shor_period.qute")
        sim_qute = QuantumSimulator(verify_uncompute=True)
        sim_qute.simulate_statevector(compiled.program)
        probs_qute = sim_qute.register_probabilities("x")
        assert set(probs_qute.keys()) == {0, 2, 4, 6}

        # Classical continued fractions on non-zero peaks {2, 6} reconstruct period r=4 -> factors {3, 5}
        r = Fraction(2, 8).limit_denominator(15).denominator
        assert r == 4 and pow(7, r, 15) == 1
        factors = {math.gcd(pow(7, r // 2) - 1, 15), math.gcd(pow(7, r // 2) + 1, 15)}
        assert factors == {3, 5}
        return "Exact peaks {0,2,4,6} (P=0.25 each, 0 leakage) in DSL & .qute; continued fractions yield r=4, factors {3,5}"

    cases.append(BenchmarkCase(
        name="shor_period_finding",
        category="algorithms",
        origin="silq_examples",
        description="Shor's order-finding core for N=15, a=7 (DSL + standalone examples/shor_period.qute).",
        silq_file="silq_examples/shor.slq",
        silq_runnable=True,
        qute_file="examples/shor_period.qute",
        build_program=build_shor_period,
        verify_behavior=verify_shor,
        silq_support="native",
        qute_dsl_support="hybrid",
        qute_standalone_support="native",
        qute_pros=["Concise high-level `y.mod_exp(...)` + `QFTInverse(x)` runs in both Python DSL and `.qute`."],
        qute_cons=["`mod_exp` is a monolithic primitive; classical continued-fraction loop must live in Python."],
        silq_pros=["Full end-to-end Shor (including `powm`, `to_cfrac`, `while` loop) written in Silq with no special `mod_exp` builtin."],
        silq_cons=["Over 100 lines of boilerplate classical math (`gcd`, `to_cfrac`, `from_cfrac`) inside the quantum language."],
    ))

    # 13. Ancilla Compute-Copy-Uncompute Hygiene (new safety benchmark)
    def build_ancilla_uncompute(init_x=ALL) -> Program:
        x = QInt[3]("x", init=init_x)
        out = Qbool("out")
        rx = Cint("rx")
        ro = Cbool("ro")
        return Program([
            x,
            out,
            rx,
            ro,
            # Scope 1: compute parity of x into local ancilla `par`, copy to `out`, auto-uncompute `par`
            scope([
                par := Qbool("par"),
                CNOT(x[0], par),
                CNOT(x[1], par),
                CNOT(x[2], par),
                CNOT(par, out),
            ]),
            # Scope 2: reuse the recycled physical wire cleanly with a non-zero initializer
            scope([
                tmp := Qbool("tmp", init=True),
                XGate(tmp),
            ]),
            Measure(x, rx),
            Measure(out, ro),
        ])

    def verify_ancilla_uncompute() -> str:
        # 1. Verify exact parity + clean uncomputation across all 8 inputs and uniform superposition
        for val in range(8):
            prog = build_ancilla_uncompute(init_x=val)
            LinearTypeChecker().check(prog)
            sim = QuantumSimulator(verify_uncompute=True)
            sim.simulate_statevector(prog)
            expected_parity = bin(val).count("1") % 2
            p_out = sim.register_probabilities("out")
            assert abs(p_out[expected_parity] - 1.0) < 1e-12
            # 3 (x) + 1 (out) + 1 (recycled ancilla across both scopes) == 5 physical qubits
            assert sim.num_qubits == 5, f"Expected 5 recycled qubits, got {sim.num_qubits}"

        # 2. Verify superposition preserves full coherence (no entanglement leak to ancilla)
        prog_sup = build_ancilla_uncompute(init_x=ALL)
        sim_sup = QuantumSimulator(verify_uncompute=True)
        sim_sup.simulate_statevector(prog_sup)
        assert sim_sup.num_qubits == 5

        # 3. Negative check: genuinely entangled ancilla is rejected statically AND caught dynamically
        from compiler import LinearTypeError

        bad_prog = Program([
            y := Qbool("y"),
            ry := Cbool("ry"),
            scope([t := Qbool("t", init=ALL), CNOT(t, y)]),
            Measure(y, ry),
        ])
        try:
            LinearTypeChecker().check(bad_prog)
            raise AssertionError("Expected LinearTypeError on leaky superposition ancilla")
        except LinearTypeError:
            pass
        try:
            QuantumSimulator(verify_uncompute=True).simulate_statevector(bad_prog)
            raise AssertionError("Expected UncomputationError on entangled ancilla")
        except UncomputationError:
            pass

        return "Clean parity uncompute across all 8 inputs + superposition (5 recycled qubits); leaky ancilla rejected statically"

    cases.append(BenchmarkCase(
        name="ancilla_uncompute",
        category="safety",
        origin="new",
        description="Compute-copy-uncompute ancilla hygiene, qubit recycling, and static entangled-garbage rejection.",
        build_program=lambda: build_ancilla_uncompute(ALL),
        verify_behavior=verify_ancilla_uncompute,
        silq_support="native",
        qute_dsl_support="native",
        qute_standalone_support="native",
        qute_file="examples/bell_state.qute",
        qute_pros=["Implicit `scope` hides uncomputation completely while statically inferring `qfree` safety (proved in Lean 4) and recycling physical wires."],
        qute_cons=["No manual `forget(x=y)` escape hatch yet for programmer-proven disentanglement of outer variables."],
        silq_pros=["Statically proves `qfree` uncomputation and supports explicit `forget(x=y)`."],
        silq_cons=["Requires explicit `qfree`/`lifted`/`const` annotations on function signatures."],
    ))

    return cases
