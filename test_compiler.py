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
        x = Qbool(init=ALL)
        y = Qbool()
        res_x = Cbool()
        res_y = Cbool()

        prog = Program([
            x,
            y,
            res_x,
            res_y,
            Uncompute([
                t := Qbool(),  # Local temporary qbool (qfree compute-copy-uncompute)
                CNOT(x, t),
                CNOT(t, y)     # Pure logical Qbools, no indices!
            ]),
            Measure(x, res_x),
            Measure(y, res_y)
        ])

        # Verify it passes static type check & uncomputation safety perfectly!
        LinearTypeChecker().check(prog)

        # 2. Dynamically verify simulator runs Uncompute and strictly returns temp to |0>
        sim = QuantumSimulator(verify_uncompute=True)
        outcomes = sim.run(prog)
        self.assertEqual(outcomes["res_x"], outcomes["res_y"])

        # 3. Test that nested Uncompute blocks are supported statically and dynamically
        src = Qbool(init=ALL)
        z = Qbool()
        res_src = Cbool()
        res_z = Cbool()
        nested_prog = Program([
            src,
            z,
            res_src,
            res_z,
            Uncompute([
                t1 := Qbool(),
                CNOT(src, t1),
                Uncompute([
                    t2 := Qbool(),
                    CNOT(src, t2),
                    CNOT(t2, t1)
                ]),
                CNOT(t1, z)
            ]),
            Measure(src, res_src),
            Measure(z, res_z)
        ])
        LinearTypeChecker().check(nested_prog)
        sim_nested = QuantumSimulator(verify_uncompute=True)
        nested_outcomes = sim_nested.run(nested_prog)
        # t1 = src ^ src = 0, so z stays False while t1, t2 return cleanly to |0>
        self.assertFalse(nested_outcomes["res_z"])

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
                XGate(temp_ctrl),
                ifq(temp_ctrl, then_body=[XGate(u_tgt)])
            ]),
            Measure(u_tgt, u_res)
        ])
        LinearTypeChecker().check(prog_uncompute_ifq)
        sim_uncompute = QuantumSimulator(verify_uncompute=True)
        out_uncompute = sim_uncompute.run(prog_uncompute_ifq)
        self.assertTrue(out_uncompute["u_res"])

    def test_implicit_scopes(self):
        # 1. Test basic Scope syntax and representation
        s = scope([
            t := Qbool("t"),
            Hadamard(t)
        ])
        self.assertEqual(str(s), "scope([Qbool('t'), Hadamard(t)])")

        # 2. Test Scope selective uncomputation: local variable uncomputed, external preserved!
        prog = Program([
            x := Qbool(init=ALL),
            y := Qbool(),
            res_x := Cbool(),
            res_y := Cbool(),
            scope([
                t := Qbool(),      # Local qfree ancilla
                CNOT(x, t),        # Local operation (gets inverted!)
                CNOT(t, y)         # Crossing operation (not inverted!)
            ]),
            Measure(x, res_x),
            Measure(y, res_y)
        ])
        LinearTypeChecker().check(prog)
        sim = QuantumSimulator(verify_uncompute=True)
        outcomes = sim.run(prog)
        self.assertEqual(outcomes["res_x"], outcomes["res_y"])

        # 3. Test direct allocation and auto-uncomputation inside ifq branches (no explicit Uncompute wrapper!)
        prog_ifq_scope = Program([
            ctrl := Qbool(),
            target := Qbool(),
            res_c := Cbool(),
            res_t := Cbool(),
            Hadamard(ctrl),
            ifq(ctrl, then_body=[
                temp := Qbool(),       # Allocated directly inside ifq branch!
                XGate(temp),
                CNOT(temp, target)     # Copies state, temp gets auto-uncomputed!
            ]),
            Measure(ctrl, res_c),
            Measure(target, res_t)
        ])
        LinearTypeChecker().check(prog_ifq_scope)
        sim_ifq = QuantumSimulator(verify_uncompute=True)
        out_ifq = sim_ifq.run(prog_ifq_scope)
        self.assertEqual(out_ifq["res_c"], out_ifq["res_t"])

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
                    XGate(t) # X . X = I, cleanly qfree and uncomputes!
                ]),
                CNOT(t, y)
            ]),
            Measure(y, res_y)
        ])
        LinearTypeChecker().check(prog_inv)
        sim_inv = QuantumSimulator(verify_uncompute=True)
        out_inv = sim_inv.run(prog_inv)
        self.assertFalse(out_inv["res_y"])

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

    def test_masked_gate_access_modes(self):
        # Disjoint mask bit inside ifq must be allowed
        prog_ok = Program([
            x := QInt[3]("x", init=1),
            res := Cint("res"),
            ifq(x[0], then_body=[XGate(x, mask=0b010)]),
            Measure(x, res),
        ])
        LinearTypeChecker().check(prog_ok)
        out = QuantumSimulator().run(prog_ok)
        self.assertEqual(out["res"], 3)

        # Overlapping mask bit with active control must be rejected
        prog_conflict = Program([
            x2 := QInt[3]("x2"),
            res2 := Cint("res2"),
            ifq(x2[0], then_body=[XGate(x2, mask=0b001)]),
            Measure(x2, res2),
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_conflict)
        self.assertIn("conflicting modes", str(ctx.exception))

    def test_ifq_validation_for_and_non_unitary(self):
        # Measure hidden inside forq inside ifq must be rejected
        prog_for_measure = Program([
            ctrl := Qbool("ctrl"),
            tgt := Qbool("tgt"),
            c := Cbool("c"),
            ifq(ctrl, then_body=[
                forq(range(1), lambda _: [Measure(tgt, c)])
            ]),
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_for_measure)
        self.assertIn("Measurement is not allowed", str(ctx.exception))

        # Non-unitary QIntDiv / QIntMod inside ifq must be rejected
        prog_ifq_div = Program([
            ctrl2 := Qbool("ctrl2"),
            x := QInt[3]("x"),
            c_ctrl := Cbool("c_ctrl"),
            c_x := Cint("c_x"),
            ifq(ctrl2, then_body=[x // 2]),
            Measure(ctrl2, c_ctrl),
            Measure(x, c_x),
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_ifq_div)
        self.assertIn("Non-unitary operation QIntDiv", str(ctx.exception))

        # Non-coprime QIntMul must be rejected statically by LinearTypeChecker
        prog_non_coprime_check = Program([
            x2 := QInt[3]("x2"),
            res2 := Cint("res2"),
            x2 * 2,
            Measure(x2, res2),
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_non_coprime_check)
        self.assertIn("not invertible modulo 8", str(ctx.exception))

    def test_uncomputation_initializers_recycling_and_verification(self):
        from compiler import UncomputationError

        # 1. Local variable with init=True / init=5 / init=ALL must uncompute cleanly back to |0>
        prog_clean = Program([
            y := Qbool("y"),
            res_y := Cbool("res_y"),
            scope([
                t1 := Qbool("t1", init=True),
                CNOT(t1, y),
            ]),
            scope([
                t2 := QInt[3]("t2", init=5),
                CNOT(t2[0], y),
            ]),
            scope([
                t3 := Qbool("t3", init=ALL),
            ]),
            Measure(y, res_y),
        ])
        LinearTypeChecker().check(prog_clean)
        sim_clean = QuantumSimulator(verify_uncompute=True)
        out_clean = sim_clean.run(prog_clean)
        # y flipped twice (by t1=|1> and t2[0]=|1>), so y == False
        self.assertFalse(out_clean["res_y"])

        # 2. Entangled temporary that fails to disentangle is rejected statically AND caught dynamically
        prog_dirty = Program([
            y2 := Qbool("y2"),
            res_y2 := Cbool("res_y2"),
            scope([
                t := Qbool("t", init=ALL),
                CNOT(t, y2),
            ]),
            Measure(y2, res_y2),
        ])
        with self.assertRaises(LinearTypeError) as ctx_dirty:
            LinearTypeChecker().check(prog_dirty)
        self.assertIn("Uncomputation safety violation", str(ctx_dirty.exception))
        # Defense-in-depth: bypassing type check still triggers runtime UncomputationError
        with self.assertRaises(UncomputationError):
            QuantumSimulator(verify_uncompute=True).run(prog_dirty)

        # 3. Sequential ifq branches must recycle local qubits
        prog_ifq_recycle = Program([
            ctrl := Qbool("ctrl", init=True),
            res_c := Cbool("res_c"),
            ifq(ctrl, then_body=[
                a := Qbool("a", init=True),
            ]),
            ifq(ctrl, then_body=[
                b := Qbool("b", init=True),
            ]),
            Measure(ctrl, res_c),
        ])
        LinearTypeChecker().check(prog_ifq_recycle)
        sim_recycle = QuantumSimulator(verify_uncompute=True)
        out_recycle = sim_recycle.run(prog_ifq_recycle)
        self.assertTrue(out_recycle["res_c"])
        # ctrl (1) + recycled local qubit (1) == 2 physical qubits total
        self.assertEqual(sim_recycle.num_qubits, 2)

    def test_swap_crossing_and_ifq_inversion(self):
        from passes import get_inverse, is_crossing_operation

        # 1. SwapGate between local and external is crossing and statically rejected (mutates local in crossing op)
        loc = Qbool("loc", init=True)
        ext = Qbool("ext")
        self.assertTrue(is_crossing_operation(SwapGate(loc, ext), {"loc"}))
        prog_swap_cross = Program([
            ext,
            res_ext := Cbool("res_ext"),
            scope([
                loc,
                SwapGate(loc, ext),
            ]),
            Measure(ext, res_ext),
        ])
        with self.assertRaises(LinearTypeError) as ctx_swap:
            LinearTypeChecker().check(prog_swap_cross)
        self.assertIn("crossing operation mutates local variable", str(ctx_swap.exception))

        # 2. get_inverse(Ifq) must invert non-self-inverse crossing operations in branches
        ctrl = Qbool("ctrl", init=True)
        x = QInt[3]("x", init=2)
        c_ctrl = Cbool("c_ctrl")
        c_x = Cint("c_x")
        cond_add = ifq(ctrl, then_body=[x + 3])
        prog_inv_ifq = Program([
            ctrl,
            x,
            c_ctrl,
            c_x,
            cond_add,
            get_inverse(cond_add),
            Measure(ctrl, c_ctrl),
            Measure(x, c_x),
        ])
        LinearTypeChecker().check(prog_inv_ifq)
        out_inv = QuantumSimulator().run(prog_inv_ifq)
        self.assertTrue(out_inv["c_ctrl"])
        self.assertEqual(out_inv["c_x"], 2)

    def test_static_hidden_uncomputation_rules(self):
        # Rule 2 negative: mutating external qubit `x` that local `t` depended on must be rejected
        prog_clobber = Program([
            x := Qbool("x", init=ALL),
            out := Qbool("out"),
            rx := Cbool("rx"),
            ro := Cbool("ro"),
            scope([
                t := Qbool("t"),
                CNOT(x, t),
                XGate(x),        # Clobbers local dependency x!
                CNOT(t, out),
            ]),
            Measure(x, rx),
            Measure(out, ro),
        ])
        with self.assertRaises(LinearTypeError) as ctx:
            LinearTypeChecker().check(prog_clobber)
        self.assertIn("mutates external qubit(s) {x}", str(ctx.exception))

        # Rule 2 positive: mutating a *disjoint* bit of the same register `x[1]` is allowed & cleanly uncomputes
        prog_disjoint = Program([
            xreg := QInt[2]("xreg", init=ALL),
            out2 := Qbool("out2"),
            rx2 := Cint("rx2"),
            ro2 := Cbool("ro2"),
            scope([
                t2 := Qbool("t2"),
                CNOT(xreg[0], t2),
                XGate(xreg[1]),  # Disjoint bit xreg[1] does not clobber xreg[0]!
                CNOT(t2, out2),
            ]),
            Measure(xreg, rx2),
            Measure(out2, ro2),
        ])
        LinearTypeChecker().check(prog_disjoint)
        QuantumSimulator(verify_uncompute=True).simulate_statevector(prog_disjoint)

        # Rule 3 negative: non-qfree local gate (Hadamard) interacting with external target rejected
        prog_non_qfree = Program([
            target := Qbool("target"),
            rt := Cbool("rt"),
            scope([
                t3 := Qbool("t3"),
                Hadamard(t3),
                ifq(t3, then_body=[XGate(target)]),
            ]),
            Measure(target, rt),
        ])
        with self.assertRaises(LinearTypeError) as ctx2:
            LinearTypeChecker().check(prog_non_qfree)
        self.assertIn("non-qfree local operation", str(ctx2.exception))

        # Rule 3 positive: non-qfree *crossing* op controlled by a qfree local ancilla is allowed & clean!
        prog_cross_non_qfree = Program([
            src := Qbool("src", init=ALL),
            tgt := Qbool("tgt"),
            r_src := Cbool("r_src"),
            r_tgt := Cbool("r_tgt"),
            scope([
                t4 := Qbool("t4"),
                CNOT(src, t4),                       # qfree local
                ifq(t4, then_body=[Hadamard(tgt)]),  # non-qfree crossing op reading t4 as const -> SAFE!
            ]),
            Measure(src, r_src),
            Measure(tgt, r_tgt),
        ])
        LinearTypeChecker().check(prog_cross_non_qfree)
        QuantumSimulator(verify_uncompute=True).simulate_statevector(prog_cross_non_qfree)

    def test_optimizer_non_mutating_and_compiler_exports(self):
        import compiler

        # Every symbol in compiler.__all__ must actually be exported
        for name in compiler.__all__:
            self.assertTrue(hasattr(compiler, name), f"Missing export in compiler.py: {name}")

        # GateOptimizer.optimize must not mutate the original program's nested scopes
        inner = scope([
            t := Qbool("t"),
            Hadamard(t),
            Hadamard(t),
        ])
        prog = Program([inner])
        opt = GateOptimizer.optimize(prog)
        self.assertEqual(len(inner.body), 3)
        self.assertEqual(len(opt.body[0].body), 1)

    def test_visualizer_causal_order_else_and_masks(self):
        from compiler import CircuitVisualizer, QuteCompiler

        # 1. Bell state example: target's [X] must appear strictly before its [M]
        compiled = QuteCompiler().compile("examples/bell_state.qute")
        ascii_art = compiled.draw()
        target_line = [line for line in ascii_art.splitlines() if line.startswith("target")][0]
        self.assertIn("[X]", target_line)
        self.assertIn("[M]", target_line)
        self.assertLess(target_line.index("[X]"), target_line.index("[M]"))

        # 2. ifq with else_body renders both ● and ○ controls
        prog_else = Program([
            ctrl := Qbool("ctrl"),
            tgt := Qbool("tgt"),
            c1 := Cbool("c1"),
            c2 := Cbool("c2"),
            ifq(ctrl, then_body=[XGate(tgt)], else_body=[Hadamard(tgt)]),
            Measure(ctrl, c1),
            Measure(tgt, c2),
        ])
        else_ascii = CircuitVisualizer.draw(prog_else)
        else_mermaid = CircuitVisualizer.to_mermaid(prog_else)
        self.assertIn("●", else_ascii)
        self.assertIn("○", else_ascii)
        self.assertIn("[H]", else_ascii)
        self.assertIn('(("○")):::ctrl', else_mermaid)

        # 3. Masked gate only renders on the selected bit wire, and arithmetic renders cleanly
        prog_mask = Program([
            x := QInt[3]("x"),
            res := Cint("res"),
            Hadamard(x, mask=0b010),
            x + 3,
            Measure(x, res),
        ])
        mask_ascii = CircuitVisualizer.draw(prog_mask)
        lines = {line.split(":")[0].strip(): line for line in mask_ascii.splitlines() if ":" in line}
        self.assertNotIn("[H]", lines["x[0]"])
        self.assertIn("[H]", lines["x[1]"])
        self.assertNotIn("[H]", lines["x[2]"])
        self.assertIn("[+3]", lines["x[0]"])


if __name__ == "__main__":
    unittest.main()
