# Qute Formal Verification (Lean 4)

A lightweight, zero-Mathlib Lean 4 formalization of Qute's core AST, substructural linear type system, unitary inversion, concrete `qfree` basis-state semantics, and `GateOptimizer` rewrite soundness.

## Modules & Proved Theorems

| Module | Mirrors | Key Machine-Checked Theorems |
| :--- | :--- | :--- |
| `Qute/Syntax.lean` | `language.py` | Core `QId`, `Phase`, `GateOp`, `Stmt`, and `Program` AST definitions. |
| `Qute/Linearity.lean` | `passes.py` (`LinearTypeChecker`) | `checkStepNoConflict_iff`, `cnot_self_rejected`, `swap_self_rejected`, `ifq_control_mutate_rejected`, `mutable_disjoint_from_controls`, `checkProg_preserves_wf`, `no_double_measure`, `no_gate_after_measure_X`, `validProgram_no_dangling`. |
| `Qute/Inversion.lean` | `passes.py` (`get_inverse`) | `invertOp_involutive`, `invertOps_involutive`, `invertOp_preserves_wellTyped`. |
| `Qute/Semantics.lean` | Unitary laws & `qfree` core | `op_invert_cancel_right`, `ops_invert_cancel_right`, `ops_invert_cancel_left`, plus zero-axiom concrete basis-state theorems `evalQFreeOp_preserves_control`, `evalQFreeOp_invert_right`, and `evalQFree_invert_right`. |
| `Qute/Optimizer.lean` | `passes.py` (`GateOptimizer`) | `pushOpt_sound`, `optimizeOps_sound` (`optimizeOps ops ≃ ops`). |
| `Qute/Uncompute.lean` | `passes.py` (`Scope` static check) | `scope_uncompute_restores_locals`, `scope_uncompute_preserves_external`, `scope_isolated_cancels`, `bell_leaky_scope_rejected`, `clobbered_dep_scope_rejected`, `swap_local_ext_rejected`. |

## Running Locally

```bash
cd formal
lake build
```

All 6 modules compile with zero warnings, zero `sorry`s, and zero axioms (verified automatically by `test_formal.py` during `python3 -m unittest discover -v`).
