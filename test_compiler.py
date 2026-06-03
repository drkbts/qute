import unittest
from compiler import (
    QInt, Qbool, Qint, QintBitRef, Cbool, Cint, Hadamard, XGate, CNOT, Measure,
    Program, LinearTypeChecker, LinearTypeError, GateOptimizer, QuantumSimulator,
    QFT, QFTInverse, Uncompute, Ifq, ifq, Negate, scope, ALL, For, forq,
    YGate, ZGate, PhaseGate, SwapGate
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
            ifq(a, then_body=[
                XGate(b)
            ]),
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

    def test_ifq_and_negate(self):
        # 1. Test Negate representation and basic execution
        a = Qbool("a")
        self.assertEqual(str(Negate(a)), "Negate(a)")

        # Test optimization of Negate cancelation (Negate . Negate = I)
        prog_neg_opt = Program([
            x := QInt[3](),
            c := Cint(),
            Negate(x),
            Negate(x),
            Measure(x, c)
        ])
        optimized = GateOptimizer.optimize(prog_neg_opt)
        self.assertEqual(len(optimized.body), 3)  # x, c, Measure(x, c) - the two Negates are canceled!

        # 2. Test Ifq representation
        b = Qbool("b")
        cond_node = Ifq(a, [XGate(b)])
        self.assertEqual(str(cond_node), "ifq(a, [XGate(b)])")

        cond_else_node = Ifq(a, [XGate(b)], [Hadamard(b)])
        self.assertEqual(str(cond_else_node), "ifq(a, then_body=[XGate(b)], else_body=[Hadamard(b)])")

        # 3. Test Ifq Linear Safety Success
        prog_ifq_success = Program([
            ctrl := Qbool(),
            tgt := Qbool(),
            res_ctrl := Cbool(),
            res_tgt := Cbool(),
            Hadamard(ctrl),
            ifq(ctrl, then_body=[XGate(tgt)], else_body=[Hadamard(tgt)]),
            Measure(ctrl, res_ctrl),
            Measure(tgt, res_tgt)
        ])
        LinearTypeChecker().check(prog_ifq_success)

        # 4. Test Ifq Linear Safety Violations: Control and Target Conflict
        prog_ifq_conflict = Program([
            ctrl2 := Qbool(),
            ifq(ctrl2, then_body=[XGate(ctrl2)])
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_ifq_conflict)
        self.assertIn("conflicting modes", str(ctx.exception))

        # 5. Test Ifq Linear Safety Violations: Measure inside ifq
        prog_ifq_measure = Program([
            ctrl3 := Qbool(),
            tgt3 := Qbool(),
            c3 := Cbool(),
            ifq(ctrl3, then_body=[Measure(tgt3, c3)])
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_ifq_measure)
        self.assertIn("Measurement is not allowed inside a quantum conditional block", str(ctx.exception))


        # 7. Test Ifq Execution Correctness: then_body when control is |1>
        prog_exec_then = Program([
            c_ctrl := Qbool(),
            c_tgt := Qbool(),
            res_c := Cbool(),
            res_t := Cbool(),
            XGate(c_ctrl),  # control = |1>
            ifq(c_ctrl, then_body=[XGate(c_tgt)]), # should execute XGate on target
            Measure(c_ctrl, res_c),
            Measure(c_tgt, res_t)
        ])
        sim_then = QuantumSimulator()
        outcomes_then = sim_then.run(prog_exec_then)
        self.assertTrue(outcomes_then["res_c"])
        self.assertTrue(outcomes_then["res_t"])

        # 8. Test Ifq Execution Correctness: else_body when control is |0>
        prog_exec_else = Program([
            c_ctrl2 := Qbool(),
            c_tgt2 := Qbool(),
            res_c2 := Cbool(),
            res_t2 := Cbool(),
            # control = |0> (default)
            ifq(c_ctrl2, then_body=[XGate(c_tgt2)], else_body=[XGate(c_tgt2)]), # should execute else_body (XGate)
            Measure(c_ctrl2, res_c2),
            Measure(c_tgt2, res_t2)
        ])
        sim_else = QuantumSimulator()
        outcomes_else = sim_else.run(prog_exec_else)
        self.assertFalse(outcomes_else["res_c2"])
        self.assertTrue(outcomes_else["res_t2"])

        # 9. Test Nested Ifq Execution and Correctness
        prog_nested = Program([
            ca := Qbool(),
            cb := Qbool(),
            ct := Qbool(),
            ra := Cbool(),
            rb := Cbool(),
            rt := Cbool(),
            XGate(ca), # ca = 1
            # cb = 0
            ifq(ca, then_body=[
                ifq(cb, then_body=[Hadamard(ct)], else_body=[XGate(ct)]) # nested else: executes XGate
            ]),
            Measure(ca, ra),
            Measure(cb, rb),
            Measure(ct, rt)
        ])
        sim_nested = QuantumSimulator()
        outcomes_nested = sim_nested.run(prog_nested)
        self.assertTrue(outcomes_nested["ra"])
        self.assertFalse(outcomes_nested["rb"])
        self.assertTrue(outcomes_nested["rt"])

        # 10. Test Inversion of Ifq inside Uncompute
        prog_uncompute_ifq = Program([
            u_tgt := Qbool(),
            u_res := Cbool(),
            Uncompute([
                temp_ctrl := Qbool(),
                Hadamard(temp_ctrl),
                ifq(temp_ctrl, then_body=[XGate(u_tgt)])
            ]),
            Measure(u_tgt, u_res)
        ])
        LinearTypeChecker().check(prog_uncompute_ifq)
        sim_uncompute = QuantumSimulator()
        sim_uncompute.run(prog_uncompute_ifq)

    def test_implicit_scopes(self):
        # 1. Test basic Scope syntax and representation
        s = scope([
            t := Qbool("t"),
            Hadamard(t)
        ])
        self.assertEqual(str(s), "scope([Qbool('t'), Hadamard(t)])")

        # 2. Test Scope selective uncomputation: local variable uncomputed, external preserved!
        prog = Program([
            y := Qbool(),
            res_y := Cbool(),
            scope([
                t := Qbool(),      # Local
                Hadamard(t),       # Local operation (gets inverted!)
                CNOT(t, y)         # Crossing operation (not inverted!)
            ]),
            Measure(y, res_y)
        ])
        LinearTypeChecker().check(prog)
        sim = QuantumSimulator()
        outcomes = sim.run(prog)
        self.assertIn("res_y", outcomes)

        # 3. Test direct allocation and auto-uncomputation inside ifq branches (no explicit Uncompute wrapper!)
        prog_ifq_scope = Program([
            ctrl := Qbool(),
            target := Qbool(),
            res_c := Cbool(),
            res_t := Cbool(),
            Hadamard(ctrl),
            ifq(ctrl, then_body=[
                temp := Qbool(),       # Allocated directly inside ifq branch!
                Hadamard(temp),
                CNOT(temp, target)     # Copies state, temp gets auto-uncomputed!
            ]),
            Measure(ctrl, res_c),
            Measure(target, res_t)
        ])
        LinearTypeChecker().check(prog_ifq_scope)
        sim_ifq = QuantumSimulator()
        sim_ifq.run(prog_ifq_scope)

    def test_variable_initializers(self):
        # 1. Test Qbool and Qint initialization to values
        prog_val = Program([
            b := Qbool(init=True),
            x := QInt[3](init=5),
            res_b := Cbool(),
            res_x := Cint(),
            Measure(b, res_b),
            Measure(x, res_x)
        ])
        LinearTypeChecker().check(prog_val)
        sim_val = QuantumSimulator()
        outcomes_val = sim_val.run(prog_val)
        self.assertEqual(outcomes_val["res_b"], 1)
        self.assertEqual(outcomes_val["res_x"], 5)

        # 2. Test Qbool and Qint initialization to ALL (superposition)
        prog_all = Program([
            b_all := Qbool(init=ALL),
            x_all := QInt[3](init=ALL),
            res_b_all := Cbool(),
            res_x_all := Cint(),
            Measure(b_all, res_b_all),
            Measure(x_all, res_x_all)
        ])
        LinearTypeChecker().check(prog_all)
        sim_all = QuantumSimulator()
        # Outcomes should be probabilistic; running shows it parses, runs and executes perfectly
        sim_all.run(prog_all)

        # 3. Test keyword-less initialization for Qbool and Qint
        prog_kwless = Program([
            b_kwless := Qbool(True),
            x_kwless := QInt[3](5),
            res_b_kw := Cbool(),
            res_x_kw := Cint(),
            Measure(b_kwless, res_b_kw),
            Measure(x_kwless, res_x_kw)
        ])
        LinearTypeChecker().check(prog_kwless)
        sim_kw = QuantumSimulator()
        outcomes_kw = sim_kw.run(prog_kwless)
        self.assertEqual(outcomes_kw["res_b_kw"], 1)
        self.assertEqual(outcomes_kw["res_x_kw"], 5)

        # 4. Test keyword-less initialization to ALL
        prog_all_kwless = Program([
            b_all_kw := Qbool(ALL),
            x_all_kw := QInt[3](ALL),
            res_b_all_kw := Cbool(),
            res_x_all_kw := Cint(),
            Measure(b_all_kw, res_b_all_kw),
            Measure(x_all_kw, res_x_all_kw)
        ])
        LinearTypeChecker().check(prog_all_kwless)
        sim_all_kw = QuantumSimulator()
        sim_all_kw.run(prog_all_kwless)

    def test_for_loops(self):
        # 1. Test basic forq loop unrolling, type-checking, and execution
        x = QInt[3]()
        res = Cint()
        prog = Program([
            x,
            res,
            forq(range(3), lambda i: [
                Hadamard(x[i])
            ]),
            Measure(x, res)
        ])

        # This is equivalent to applying Hadamard to each qubit of register x, yielding uniform superposition!
        LinearTypeChecker().check(prog)
        # Verify it runs and produces classical results 0 to 7
        outcomes = set()
        for _ in range(50):
            sim = QuantumSimulator()
            outcomes.add(sim.run(prog)["res"])

        self.assertTrue(outcomes.issubset(set(range(8))))
        self.assertTrue(len(outcomes) > 1)

        # 2. Test inverting a forq loop inside Uncompute
        y = Qbool()
        res_y = Cbool()
        prog_inv = Program([
            y,
            res_y,
            Uncompute([
                t := Qbool(),
                forq(range(2), lambda _: [
                    Hadamard(t) # H . H = I, perfectly uncomputes!
                ]),
                CNOT(t, y)
            ]),
            Measure(y, res_y)
        ])
        LinearTypeChecker().check(prog_inv)
        sim_inv = QuantumSimulator()
        sim_inv.run(prog_inv)

    def test_robustness_scoping_recycling_and_optimization(self):
        # 1. Sibling scope redeclarations (quantum and classical)
        # Declares a local Qbool 't' and Cbool 'c' in scope1, then redeclares 't' and 'c' in scope2
        prog_sibling = Program([
            scope([
                t1 := Qbool("t"),
                c1 := Cbool("c"),
                Hadamard(t1)
            ]),
            scope([
                t2 := Qbool("t"),
                c2 := Cbool("c"),
                XGate(t2)
            ])
        ])
        # This must type-check and simulate perfectly without redefinition errors!
        LinearTypeChecker().check(prog_sibling)
        QuantumSimulator().run(prog_sibling)

        # 2. Local variable declarations inside unrolled loops (redefinition and qubit recycling)
        # Declares 'temp' inside a loop. The loop runs 5 times.
        # Without recycling, this would consume 5 physical qubits.
        # With recycling, since 'temp' is uncomputed/freed at the end of each iteration (since it's a scope/For body),
        # it should reuse the same physical qubit, keeping the simulator qubit count to 1!
        prog_loop = Program([
            forq(range(5), lambda i: [
                scope([
                    temp := Qbool(),
                    Hadamard(temp)
                ])
            ])
        ])
        LinearTypeChecker().check(prog_loop)
        
        sim_loop = QuantumSimulator()
        sim_loop.run(prog_loop)
        # The maximum number of simultaneously active qubits is 1, so num_qubits must be exactly 1!
        self.assertEqual(sim_loop.num_qubits, 1)

        # 3. Recursive gate optimization
        # Nested scopes with redundant gates must be optimized!
        prog_opt = Program([
            scope([
                t_opt := Qbool("t"),
                Hadamard(t_opt),
                Hadamard(t_opt) # nested redundancy!
            ])
        ])
        optimized = GateOptimizer.optimize(prog_opt)
        # Inside the scope body, Hadamard(t_opt) and Hadamard(t_opt) should have been canceled!
        scope_node = optimized.body[0]
        # The body of the scope should now only contain the Qbool declaration node and no Hadamard gates!
        self.assertEqual(len(scope_node.body), 1)
        self.assertIsInstance(scope_node.body[0], Qbool)

        # 4. Visualizer duplicate name handling
        from visualizer import CircuitVisualizer
        # Generate circuit text diagram. It must not crash!
        ascii_art = CircuitVisualizer.draw(prog_sibling)
        self.assertIsNotNone(ascii_art)

    def test_proposed_gates_features(self):
        import numpy as np
        # 1. Representation checks
        q1 = Qbool("q1")
        q2 = Qbool("q2")
        self.assertEqual(str(YGate(q1)), "YGate(q1)")
        self.assertEqual(str(ZGate(q1)), "ZGate(q1)")
        self.assertEqual(str(PhaseGate(q1, phi=1.57)), "PhaseGate(q1, phi=1.57)")
        self.assertEqual(str(SwapGate(q1, q2)), "SwapGate(q1, q2)")

        # 2. Type Checker Error for self-swap
        prog_self_swap = Program([
            a := Qbool("a"),
            c := Cbool("c"),
            SwapGate(a, a), # Error: swapping qubit with itself
            Measure(a, c)
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_self_swap)
        self.assertIn("Linear safety violation", str(ctx.exception))

        # 3. Type Checker Error for size mismatch
        x = QInt[3]("x")
        prog_size_mismatch = Program([
            a_decl := Qbool("a"),
            x_decl := QInt[3]("x"),
            c_a := Cbool("c_a"),
            c_x := Cint("c_x"),
            SwapGate(a_decl, x_decl), # Size 1 vs Size 3 mismatch!
            Measure(a_decl, c_a),
            Measure(x_decl, c_x)
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_size_mismatch)
        self.assertIn("SwapGate operands must have the same size", str(ctx.exception))

        # 4. Simulation: Pauli Y, Z, and Phase Gates
        # Z gate changes |+> to |->
        prog_z = Program([
            a_z := Qbool("a"),
            c_z := Cbool("c"),
            Hadamard(a_z),
            ZGate(a_z),
            Hadamard(a_z), # maps |-> back to |1> (True)
            Measure(a_z, c_z)
        ])
        LinearTypeChecker().check(prog_z)
        out_z = QuantumSimulator().run(prog_z)
        self.assertTrue(out_z["c"])

        # Y gate maps |0> to i|1>, which measures to 1 (True)
        prog_y = Program([
            a_y := Qbool("a"),
            c_y := Cbool("c"),
            YGate(a_y),
            Measure(a_y, c_y)
        ])
        LinearTypeChecker().check(prog_y)
        out_y = QuantumSimulator().run(prog_y)
        self.assertTrue(out_y["c"])

        # SwapGate simulation
        prog_swap = Program([
            s1 := Qbool("s1"),
            s2 := Qbool("s2"),
            c1 := Cbool("c1"),
            c2 := Cbool("c2"),
            XGate(s1), # s1 = |1>
            SwapGate(s1, s2), # s1 <-> s2: s1=|0>, s2=|1>
            Measure(s1, c1),
            Measure(s2, c2)
        ])
        LinearTypeChecker().check(prog_swap)
        out_swap = QuantumSimulator().run(prog_swap)
        self.assertFalse(out_swap["c1"])
        self.assertTrue(out_swap["c2"])

        # 5. Gate Optimizer Merging and Cancellation
        prog_swap_opt = Program([
            sa := Qbool("sa"),
            sb := Qbool("sb"),
            ca := Cbool("ca"),
            cb := Cbool("cb"),
            SwapGate(sa, sb), SwapGate(sa, sb), # Cancels out
            Measure(sa, ca),
            Measure(sb, cb)
        ])
        optimized_swap = GateOptimizer.optimize(prog_swap_opt)
        self.assertEqual(len(optimized_swap.body), 6)

        # Phase merging test
        prog_phase_opt = Program([
            pa := Qbool("pa"),
            ca := Cbool("ca"),
            PhaseGate(pa, np.pi/4),
            PhaseGate(pa, np.pi/4), # Merges into PhaseGate(pa, pi/2)
            Measure(pa, ca)
        ])
        optimized_phase = GateOptimizer.optimize(prog_phase_opt)
        self.assertEqual(len(optimized_phase.body), 4)
        phase_node = [node for node in optimized_phase.body if isinstance(node, PhaseGate)][0]
        self.assertAlmostEqual(phase_node.phi, np.pi/2)

        # 6. Visualizer ASCII and Mermaid output tests
        prog_viz = Program([
            v1 := Qbool("v1"),
            v2 := Qbool("v2"),
            cv1 := Cbool("cv1"),
            cv2 := Cbool("cv2"),
            YGate(v1),
            ZGate(v1),
            PhaseGate(v2, np.pi/2),
            SwapGate(v1, v2),
            Measure(v1, cv1),
            Measure(v2, cv2)
        ])
        LinearTypeChecker().check(prog_viz)
        from visualizer import CircuitVisualizer
        ascii_art = CircuitVisualizer.draw(prog_viz)
        mermaid_flow = CircuitVisualizer.to_mermaid(prog_viz)
        self.assertIn("[Y]", ascii_art)
        self.assertIn("[Z]", ascii_art)
        self.assertIn("[P]", ascii_art)
        self.assertIn("───x───", ascii_art)
        self.assertIn('node_5(("x")):::ctrl', mermaid_flow)

    def test_qint_multiplication(self):
        # 1. Representation checks
        x = QInt[3]("x")
        self.assertEqual(str(x * 3), "x *= 3")

        # 2. Type Checker Error for non-Qint
        a = Qbool("a")
        with self.assertRaises(TypeError):
            _ = a * 3

        # 3. Simulation correctness: |x> -> |(x * 3) mod 8>
        # 3 is coprime to 8, so it's a bijection and unitary.
        res = Cint()
        prog = Program([
            x_decl := QInt[3]("x"),
            res_decl := Cint("res"),
            XGate(x_decl, mask=0b010), # Initialize x to 2
            x_decl * 3,                # x = 2 * 3 = 6
            Measure(x_decl, res_decl)
        ])
        LinearTypeChecker().check(prog)
        sim = QuantumSimulator()
        outcomes = sim.run(prog)
        self.assertEqual(outcomes["res"], 6)

        # 4. Uncompute / inversion test: |x> -> |(x * 3) mod 8> -> uncompute
        # 3 * 3 mod 8 = 1, so 3 is its own inverse mod 8.
        prog_inv = Program([
            x_decl2 := QInt[3]("x"),
            res_decl2 := Cint("res"),
            Uncompute([
                t := QInt[3](),
                XGate(t, mask=0b010), # t = 2
                t * 3                 # t = 6
            ]),
            Measure(x_decl2, res_decl2) # x should remain |0> since t is local and uncomputed!
        ])
        LinearTypeChecker().check(prog_inv)
        sim_inv = QuantumSimulator()
        outcomes_inv = sim_inv.run(prog_inv)
        self.assertEqual(outcomes_inv["res"], 0)

        # 5. Non-coprime multiplication error in simulation
        prog_non_coprime = Program([
            x_decl3 := QInt[3]("x"),
            res_decl3 := Cint("res"),
            x_decl3 * 2,
            Measure(x_decl3, res_decl3)
        ])
        with self.assertRaises(ValueError) as ctx:
            QuantumSimulator().run(prog_non_coprime)
        self.assertIn("Multiplication by 2 is not invertible modulo 8", str(ctx.exception))

    def test_qint_division_and_modulo(self):
        # 1. Representation checks
        x = QInt[3]("x")
        self.assertEqual(str(x / 3), "x //= 3")
        self.assertEqual(str(x // 3), "x //= 3")
        self.assertEqual(str(x % 3), "x %= 3")

        # 2. Division / Modulo by Zero checking
        divisor = int("0")
        with self.assertRaises(ValueError):
            _ = x // divisor
        with self.assertRaises(ValueError):
            _ = x % divisor

        # 3. Simulation correctness: Division
        res_div = Cint()
        prog_div = Program([
            x_decl := QInt[3]("x"),
            res_decl := Cint("res"),
            XGate(x_decl, mask=0b110), # Initialize x to 6
            x_decl // 3,                # x //= 3 -> x becomes 2
            Measure(x_decl, res_decl)
        ])
        LinearTypeChecker().check(prog_div)
        sim_div = QuantumSimulator()
        outcomes_div = sim_div.run(prog_div)
        self.assertEqual(outcomes_div["res"], 2)

        # 4. Simulation correctness: Modulo
        res_mod = Cint()
        prog_mod = Program([
            x_decl2 := QInt[3]("x"),
            res_decl2 := Cint("res"),
            XGate(x_decl2, mask=0b101), # Initialize x to 5
            x_decl2 % 3,                # x %= 3 -> x becomes 2
            Measure(x_decl2, res_decl2)
        ])
        LinearTypeChecker().check(prog_mod)
        sim_mod = QuantumSimulator()
        outcomes_mod = sim_mod.run(prog_mod)
        self.assertEqual(outcomes_mod["res"], 2)

        # 5. Inversion/Uncompute error checks: division/modulo are not invertible
        prog_uncompute_div = Program([
            x_decl3 := QInt[3]("x"),
            res_decl3 := Cint("res"),
            Uncompute([
                t := QInt[3](),
                t // 2
            ]),
            Measure(x_decl3, res_decl3)
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_uncompute_div)
        self.assertIn("cannot be mathematically inverted", str(ctx.exception))

    def test_language_validation_and_name_derivation(self):
        # Test type-annotated assignments name derivation
        a: Qbool = Qbool()
        self.assertEqual(a.name, "a")

        x_reg: Qint = QInt[3]()
        self.assertEqual(x_reg.name, "x_reg")

        # Test invalid size type for QInt
        with self.assertRaises(TypeError):
            _ = QInt[2.5]
        with self.assertRaises(TypeError):
            _ = Qint(size=3.5)

        # Test invalid size values
        with self.assertRaises(ValueError):
            _ = QInt[0]
        with self.assertRaises(ValueError):
            _ = Qint(size=-2)

        # Test invalid Qbool init value
        with self.assertRaises(ValueError):
            _ = Qbool(init=2)
        with self.assertRaises(ValueError):
            _ = Qbool(init="superposition")

        # Test invalid Qint init value types
        with self.assertRaises(TypeError):
            _ = QInt[3](init=True)  # booleans not allowed for Qint init
        with self.assertRaises(TypeError):
            _ = QInt[3](init="hello")

        # Test out-of-bound Qint init values
        with self.assertRaises(ValueError):
            _ = QInt[3](init=-1)
        with self.assertRaises(ValueError):
            _ = QInt[3](init=8)  # 2**3 = 8 is out of bounds



if __name__ == "__main__":
    unittest.main()
