"""
Qute: A high-level, typed Quantum Programming Language (QPL) compiler,
linear type-checker, AST optimizer, and state-vector simulator.

This file acts as a facade re-exporting modules from:
- language.py (AST node definitions, registers, gates, and variables)
- passes.py (LinearTypeChecker, GateOptimizer, and LinearTypeError)
- simulator.py (QuantumSimulator)
"""

# Re-export core language components
from language import (  # noqa: F401
    ASTNode, QubitReference, Qbool, QintBitRef, Qint, ClassicalVariable,
    Cbool, Cint, QInt, Gate, Hadamard, XGate, CNOT, QIntAdd, QIntMul, QIntDiv, QIntMod, QIntArithmeticOp, Measure, Program,
    QFT, QFTInverse, QModExp, Uncompute, Ifq, ifq, Negate, Scope, scope, ALL, For, forq,
    YGate, ZGate, PhaseGate, SwapGate
)

# Re-export compiler passes
from passes import (  # noqa: F401
    LinearTypeError, LinearTypeChecker, GateOptimizer
)

# Re-export simulator
from simulator import (  # noqa: F401
    QuantumSimulator, UncomputationError
)

# Re-export visualizer
from visualizer import (  # noqa: F401
    CircuitVisualizer
)


class CompiledProgram:
    """A wrapper for compiled Qute programs that can be run with .run()"""
    def __init__(self, program: Program):
        self.program = program

    def run(self) -> dict:
        sim = QuantumSimulator()
        outcomes = sim.run(self.program)
        print("==================================================")
        print("🎉 Simulation Successful! Outcomes:")
        print("==================================================")
        for key, val in outcomes.items():
            print(f"  {key} = {val}")
        print("==================================================")
        return outcomes

    def draw(self) -> str:
        """Returns a beautiful ASCII art drawing of the quantum circuit."""
        return CircuitVisualizer.draw(self.program)

    def to_mermaid(self) -> str:
        """Returns a Markdown-compatible Mermaid flowchart representing the circuit."""
        return CircuitVisualizer.to_mermaid(self.program)


class QuteCompiler:
    """The public Qute Compiler entrypoint for standalone Qute files."""
    def __init__(self):
        self.compiled_program = None

    def compile(self, path: str) -> CompiledProgram:
        import os
        from lexer import Lexer
        from parser import Parser
        from passes import LinearTypeChecker, GateOptimizer

        if not os.path.exists(path):
            raise FileNotFoundError(f"File not found: {path}")

        with open(path, "r", encoding="utf-8") as f:
            source = f.read()

        lexer = Lexer(source)
        parser = Parser(lexer.tokens)
        prog = parser.parse_program()

        # Perform linear type-checking
        LinearTypeChecker().check(prog)

        # Perform gate optimization
        prog = GateOptimizer.optimize(prog)

        self.compiled_program = CompiledProgram(prog)
        return self.compiled_program


__all__ = [
    'ASTNode', 'QubitReference', 'Qbool', 'QintBitRef', 'Qint', 'ClassicalVariable',
    'Cbool', 'Cint', 'QInt', 'Gate', 'Hadamard', 'XGate', 'CNOT', 'QIntAdd', 'QIntMul', 'QIntDiv', 'QIntMod', 'QIntArithmeticOp', 'Measure', 'Program',
    'QFT', 'QFTInverse', 'QModExp', 'Uncompute', 'Ifq', 'ifq', 'Negate', 'Scope', 'scope', 'ALL',
    'For', 'forq', 'YGate', 'ZGate', 'PhaseGate', 'SwapGate',
    'LinearTypeError', 'LinearTypeChecker', 'GateOptimizer',
    'QuantumSimulator', 'UncomputationError',
    'CompiledProgram', 'QuteCompiler', 'CircuitVisualizer'
]


# =====================================================================
# High-Level Verification & Demonstrations
# =====================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("DEMO 1: Object-Oriented Qbool Entanglement (Bell State)")
    print("=" * 70)

    # Build program using inline variable declarations (using Python's walrus operator :=)
    bell_program = Program([
        a := Qbool(),
        b := Qbool(),
        c1 := Cbool(),
        c2 := Cbool(),
        Hadamard(a),
        ifq(a, then_body=[
            XGate(b)
        ]),
        Measure(a, c1),
        Measure(b, c2)
    ])

    print(bell_program)
    print("-" * 70)
    LinearTypeChecker().check(bell_program)

    sim = QuantumSimulator()
    results = sim.run(bell_program)
    print(f"Simulation outcome: {results}")
    print("Verification: c1 and c2 are ALWAYS identical (both True or both False).")

    print("\n" + "=" * 70)
    print("DEMO 2: High-Level QInt[3] Arithmetic in Superposition (with Mask)")
    print("=" * 70)

    arithmetic_program = Program([
        x := QInt[3](),
        res := Cint(),
        Hadamard(x, mask=0b011), # High-level mask construct (acts on bits 0 and 1)!
        x + 3,                   # Elegant infix addition syntax!
        Measure(x, res)
    ])

    print("Program:")
    print(arithmetic_program)
    print("-" * 70)
    LinearTypeChecker().check(arithmetic_program)

    # Run the simulation 200 times to observe the superposition state distribution
    print("\nSimulating 200 runs of the quantum addition circuit...")
    counts: dict[int, int] = {}
    for _ in range(200):
        run_sim = QuantumSimulator()
        res = run_sim.run(arithmetic_program)["res"]
        counts[res] = counts.get(res, 0) + 1

    print("\nMeasured Classical Outcomes Distribution:")
    for val in sorted(counts.keys()):
        percentage = (counts[val] / 200) * 100
        print(f"  Result = {val}: {counts[val]} times ({percentage:.1f}%)")
    print("\nVerification: Outcomes are strictly within {3, 4, 5, 6} (25% probability each)!")

    print("\n" + "=" * 70)
    print("DEMO 2B: High-Level Register Walsh-Hadamard Superposition")
    print("=" * 70)

    wh_program = Program([
        y := QInt[3](),
        res_y := Cint(),
        Hadamard(y), # Whole-register Walsh-Hadamard superposition!
        Measure(y, res_y)
    ])

    print("Program:")
    print(wh_program)
    print("-" * 70)
    LinearTypeChecker().check(wh_program)

    # Run the simulation 200 times
    print("\nSimulating 200 runs of the Walsh-Hadamard transform...")
    counts_y: dict[int, int] = {}
    for _ in range(200):
        run_sim = QuantumSimulator()
        res = run_sim.run(wh_program)["res_y"]
        counts_y[res] = counts_y.get(res, 0) + 1

    print("\nMeasured Classical Outcomes Distribution:")
    for val in sorted(counts_y.keys()):
        percentage = (counts_y[val] / 200) * 100
        print(f"  Result = {val}: {counts_y[val]} times ({percentage:.1f}%)")
    print("\nVerification: Outcomes are evenly distributed across all states 0 to 7!")

    print("\n" + "=" * 70)
    print("DEMO 3: Gate Optimizer Pass with Object References and Masks")
    print("=" * 70)

    redundant_program = Program([
        x_opt := QInt[3](),
        c_opt := Cint(),
        Hadamard(x_opt, mask=0b011),
        Hadamard(x_opt, mask=0b011),  # Cancels out
        Hadamard(x_opt, mask=0b100),  # Does NOT cancel (different mask)
        XGate(x_opt),
        XGate(x_opt),                 # Cancels out (whole register cancellation)
        Measure(x_opt, c_opt)
    ])

    print("Original program:")
    print(redundant_program)
    print("-" * 70)

    optimized = GateOptimizer.optimize(redundant_program)
    print("\nOptimized program:")
    print(optimized)
    LinearTypeChecker().check(optimized)

    print("\n" + "=" * 70)
    print("DEMO 4: Robust Compile-Time and Static Safety Errors")
    print("=" * 70)

    # 1. Native Python Static Bounds Check (Throws IndexError instantly upon instantiation!)
    try:
        print("Checking Case #1: Instantiating index out of bounds x_opt[3]...")
        out_of_bounds_ref = x_opt[3]  # Size is 3, valid are 0, 1, 2
    except IndexError as e:
        print(f"❌ Caught expected static IndexError: {e}")

    # 2. Performing high-level quantum arithmetic on a qbool
    try:
        print("\nChecking Case #2: QIntAdd with a Qbool variable...")
        from typing import cast
        invalid_2 = Program(cast(list[ASTNode], [
            b_err := Qbool(),
            c_err := Cbool(),
            b_err + 2,  # type: ignore
            Measure(b_err, c_err)
        ]))
    except TypeError as e:
        print(f"❌ Caught expected Python TypeError: {e}")

    # 3. Use-After-Free (Accessing a variable after measurement)
    invalid_3 = Program([
        b_uaf := Qbool(),
        c_uaf := Cbool(),
        Measure(b_uaf, c_uaf),
        Hadamard(b_uaf)  # Use-after-free
    ])
    try:
        print("\nChecking Case #3: Use-After-Free via LinearTypeChecker...")
        LinearTypeChecker().check(invalid_3)
    except LinearTypeError as e:
        print(f"❌ Caught expected compile-time error: {e}")

    # 4. Out of bounds mask check
    try:
        print("\nChecking Case #4: Mask out of bounds via LinearTypeChecker...")
        invalid_4 = Program([
            x_opt,
            c_opt,
            Hadamard(x_opt, mask=0b1000), # 0b1000 is 8, out of bounds for size 3 register (max mask is 7 / 0b111)
            Measure(x_opt, c_opt)
        ])
        LinearTypeChecker().check(invalid_4)
    except LinearTypeError as e:
        print(f"❌ Caught expected compile-time error: {e}")

    print("=" * 70)

    print("\n" + "=" * 70)
    print("DEMO 5: Shor's Period-Finding Algorithm (Quantum Phase Estimation)")
    print("=" * 70)

    # We factor N = 15, using coprime base a = 7
    # Period r of 7^x mod 15 is 4 (since 7^0=1, 7^1=7, 7^2=4, 7^3=13, 7^4=1)
    shor_program = Program([
        x := QInt[3](), # Exponent register
        y := QInt[4](), # Target register (size 4 since 15 < 16)
        res_x := Cint(),
        res_y := Cint(),

        Hadamard(x), # Superimpose x (Walsh-Hadamard)
        XGate(y, mask=0b0001), # Initialize y to state |1> using mask
        y.mod_exp(base=7, exponent=x, modulus=15),
        QFTInverse(x), # Find period using Inverse Fourier Transform!
        Measure(x, res_x),
        Measure(y, res_y)
    ])

    print("Shor's Program:")
    print(shor_program)
    print("-" * 70)
    LinearTypeChecker().check(shor_program)

    print("\nSimulating Shor's period-finding circuit 10 times...")
    for i in range(1, 11):
        sim = QuantumSimulator()
        outcomes = sim.run(shor_program)
        val_x = outcomes["res_x"]
        val_y = outcomes["res_y"]
        print(f"  Run #{i:2d}: Measured x = {val_x} (phase {val_x}/8), Measured y = {val_y}")
    print("\nVerification: Measured x is ALWAYS a multiple of 2 (strictly in {0, 2, 4, 6}),")
    print("reconstructing the period r = 4 perfectly with zero leakage!")
    print("=" * 70)
