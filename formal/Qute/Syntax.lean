/-
Core AST definitions for Qute in Lean 4.
Mirrors the core quantum/classical constructs in `language.py`.
-/

namespace Qute

/-- Physical qubit identifier: register name and optional 0-based bit index. -/
structure QId where
  name : String
  bit  : Option Nat := none
  deriving DecidableEq, Repr

/-- Exact discrete phase representation (closed under `+` and unary `-`). -/
abbrev Phase := Int

/-- Core unitary gate and structured control AST nodes. -/
inductive GateOp where
  | H     (target : QId)
  | X     (target : QId)
  | Y     (target : QId)
  | Z     (target : QId)
  | Phase (target : QId) (phi : Phase)
  | CNOT  (ctrl target : QId)
  | Swap  (q1 q2 : QId)
  | Ifq   (ctrl : QId) (thenOps elseOps : List GateOp)
  deriving Repr, BEq

/-- Top-level program statements mirroring Qute declarations, gates, scopes, and measurements. -/
inductive Stmt where
  | allocQ  (q : QId)
  | allocC  (c : String)
  | gate    (op : GateOp)
  | measure (q : QId) (dest : String)
  | scope   (locals : List QId) (body : List GateOp)
  deriving Repr, BEq

/-- A Qute program is a finite sequence of statements. -/
abbrev Program := List Stmt

end Qute
