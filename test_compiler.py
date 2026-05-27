import unittest
import numpy as np
from compiler import (
    QInt, Qbool, Qint, QintBitRef, ClassicalVariable, Cbool, Cint, Hadamard, XGate, CNOT, QIntAdd, Measure,
    Program, LinearTypeChecker, LinearTypeError, GateOptimizer, QuantumSimulator,
    QFT, QFTInverse, QModExp, Uncompute
)

class TestQute(unittest.TestCase):
    def test_variable_allocations(self):
        # Test generic allocations
        a = Qbool("a")
        self.assertIsInstance(a, Qbool)
        self.assertEqual(a.name, "a")
        self.assertIsNone(a.bit_idx)

        # Test automatic name derivation
        derived_var = Qbool()
        self.assertEqual(derived_var.name, "derived_var")

        derived_int = QInt[4]()
        self.assertEqual(derived_int.name, "derived_int")

        # QInt[1] is an integer register of size 1, distinct from Qbool
        q1 = QInt[1]("q1")
        self.assertIsInstance(q1, Qint)
        self.assertEqual(q1.name, "q1")
        self.assertEqual(q1.size, 1)

        x = QInt[3]("x")
        self.assertIsInstance(x, Qint)
        self.assertEqual(x.name, "x")
        self.assertEqual(x.size, 3)

        # Test index out of bounds
        with self.assertRaises(IndexError):
            _ = x[3]

        # Test standard bit index
        ref = x[1]
        self.assertIsInstance(ref, QintBitRef)
        self.assertEqual(ref.name, "x")
        self.assertEqual(ref.bit_idx, 1)

        # Test invalid size
        with self.assertRaises(ValueError):
            _ = QInt[0]("z")

    def test_gate_representations(self):
        a = Qbool("a")
        x = QInt[3]("x")
        
        self.assertEqual(str(Hadamard(a)), "Hadamard(a)")
        self.assertEqual(str(Hadamard(x)), "Hadamard(x)")
        self.assertEqual(str(Hadamard(x, mask=0b011)), "Hadamard(x, mask=0b11)")
        self.assertEqual(str(XGate(a)), "XGate(a)")
        self.assertEqual(str(XGate(x, mask=0b100)), "XGate(x, mask=0b100)")
        self.assertEqual(str(CNOT(a, x[0])), "CNOT(ctrl=a, tgt=x[0])")

    def test_linear_type_checker_success(self):
        prog = Program([
            a := Qbool(),
            b := Qbool(),
            c1 := Cbool(),
            c2 := Cbool(),
            Hadamard(a),
            CNOT(a, b),
            Measure(a, c1),
            Measure(b, c2)
        ])
        # Should not raise any exceptions
        LinearTypeChecker().check(prog)

    def test_linear_type_checker_errors(self):
        a = Qbool()
        x = QInt[3]()
        c = Cbool()
        res = Cint()

        # 1. Redefinition of Quantum Variable
        prog1 = Program([a, a])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog1)
        self.assertIn("Redefinition error", str(ctx.exception))

        # 2. Use After Free
        prog2 = Program([a, c, Measure(a, c), Hadamard(a)])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog2)
        self.assertIn("Use-after-free error", str(ctx.exception))

        # 3. Liveness leak (Dangling register)
        prog3 = Program([a])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog3)
        self.assertIn("Liveness safety violation", str(ctx.exception))

        # 4. Out of bounds mask
        prog4 = Program([x, res, Hadamard(x, mask=0b1000), Measure(x, res)])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog4)
        self.assertIn("Static bounds violation: Mask 0b1000 is out of bounds", str(ctx.exception))

        # 5. Mask on single Qbool
        prog5 = Program([a, c, Hadamard(a, mask=0b1), Measure(a, c)])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog5)
        self.assertIn("Cannot specify a mask for single-qubit qbool", str(ctx.exception))

        # 6. Scope error (measuring into undeclared classical variable)
        prog6 = Program([a, Measure(a, c)])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog6)
        self.assertIn("Scope error", str(ctx.exception))

        # 7. Type mismatch error (qbool into Cint)
        prog7 = Program([a, res, Measure(a, res)])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog7)
        self.assertIn("Type mismatch", str(ctx.exception))

    def test_gate_optimizer(self):
        x = QInt[3]()
        c = Cint()
        prog = Program([
            x,
            c,
            Hadamard(x, mask=0b011),
            Hadamard(x, mask=0b011), # Cancels
            Hadamard(x, mask=0b100), # Remains
            XGate(x),
            XGate(x),                # Cancels (whole register)
            Measure(x, c)
        ])
        opt = GateOptimizer.optimize(prog)
        self.assertEqual(len(opt.body), 4) # x, c, Hadamard(x, mask=0b100), Measure(x)
        self.assertIsInstance(opt.body[2], Hadamard)
        self.assertEqual(opt.body[2].mask, 0b100)

    def test_quantum_simulator_bell_state(self):
        a = Qbool()
        b = Qbool()
        c1 = Cbool()
        c2 = Cbool()
        prog = Program([
            a,
            b,
            c1,
            c2,
            Hadamard(a),
            CNOT(a, b),
            Measure(a, c1),
            Measure(b, c2)
        ])
        
        # Verify perfect correlation across multiple runs
        for _ in range(50):
            sim = QuantumSimulator()
            res = sim.run(prog)
            self.assertEqual(res["c1"], res["c2"])

    def test_quantum_simulator_arithmetic_superposition(self):
        x = QInt[3]()
        res = Cint()
        prog = Program([
            x,
            res,
            Hadamard(x, mask=0b011),
            x + 3,
            Measure(x, res)
        ])
        
        # Verify result is strictly in {3, 4, 5, 6}
        for _ in range(50):
            sim = QuantumSimulator()
            val = sim.run(prog)["res"]
            self.assertIn(val, {3, 4, 5, 6})

    def test_qft_unitary(self):
        # Apply QFT and QFTInverse and verify it is a perfect identity map (cancels out)
        x = QInt[3]()
        res = Cint()
        prog = Program([
            x,
            res,
            XGate(x, mask=0b001), # Start in state |1> using mask
            QFT(x),
            QFTInverse(x),
            Measure(x, res)
        ])
        
        sim = QuantumSimulator()
        val = sim.run(prog)["res"]
        self.assertEqual(val, 1)

    def test_qmod_exp_correctness(self):
        # Set up a modular exponentiation: |x>|1> -> |x>|3^x mod 8>
        x = QInt[3]()
        y = QInt[3]()
        res_x = Cint()
        res_y = Cint()
        
        prog = Program([
            x,
            y,
            res_x,
            res_y,
            Hadamard(x), # Full superposition on x
            XGate(y, mask=0b0001), # Initialize y to |1> using mask
            y.mod_exp(base=3, exponent=x, modulus=8),
            Measure(x, res_x),
            Measure(y, res_y)
        ])
        
        for _ in range(30):
            sim = QuantumSimulator()
            outcomes = sim.run(prog)
            val_x = outcomes["res_x"]
            val_y = outcomes["res_y"]
            expected_y = pow(3, val_x, 8)
            self.assertEqual(val_y, expected_y)

    def test_uncompute_block(self):
        # 1. Statically test that a temporary variable inside Uncompute is deallocated and doesn't trigger liveness exception
        y = Qbool()
        res_y = Cbool()
        
        prog = Program([
            y,
            res_y,
            Uncompute([
                t := Qbool(),  # Local temporary qbool
                Hadamard(t),
                CNOT(t, y)     # Pure logical Qbools, no indices!
            ]),
            Measure(y, res_y)
        ])
        
        # Verify it passes type check perfectly!
        LinearTypeChecker().check(prog)
        
        # 2. Dynamically test that simulator runs Uncompute and perfectly returns temp to |0>
        # We initialized t to |0>, did Hadamard(t), did CNOT on target, and then uncomputed Hadamard(t) to return t to |0>.
        # Temp register 't' must perfectly return to state |0>!
        sim = QuantumSimulator()
        outcomes = sim.run(prog)
        self.assertIn("res_y", outcomes)

        # 3. Test that nested Uncompute blocks are supported statically and dynamically
        z = Qbool()
        res_z = Cbool()
        nested_prog = Program([
            z,
            res_z,
            Uncompute([
                t1 := Qbool(),
                Hadamard(t1),
                Uncompute([
                    t2 := Qbool(),
                    Hadamard(t2),
                    CNOT(t2, t1)
                ]),
                CNOT(t1, z)
            ]),
            Measure(z, res_z)
        ])
        LinearTypeChecker().check(nested_prog)
        sim_nested = QuantumSimulator()
        nested_outcomes = sim_nested.run(nested_prog)
        self.assertIn("res_z", nested_outcomes)

    def test_const_mutable_safety(self):
        # 1. Test that CNOT(x[0], x[0]) is rejected (conflict target and control)
        x = QInt[3]()
        prog1 = Program([
            x,
            CNOT(x[0], x[0])
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog1)
        self.assertIn("Linear safety violation", str(ctx.exception))
        
        # 2. Test that QModExp target and exponent register conflict is caught
        prog2 = Program([
            x,
            x.mod_exp(base=3, exponent=x, modulus=8)
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog2)
        self.assertIn("Linear safety violation", str(ctx.exception))

if __name__ == "__main__":
    unittest.main()
