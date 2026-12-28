/-
Formalization of Qute's unitary gate inversion (`get_inverse` in `passes.py`).
Proves involutivity (`invert (invert op) = op`) and preservation of linear well-typedness.
-/

import Qute.Syntax
import Qute.Linearity

namespace Qute

mutual
  /-- Mathematical adjoint / inverse of a single `GateOp` (mirrors `passes.get_inverse`). -/
  def invertOp : GateOp → GateOp
    | .H t               => .H t
    | .X t               => .X t
    | .Y t               => .Y t
    | .Z t               => .Z t
    | .Phase t phi       => .Phase t (-phi)
    | .CNOT c t          => .CNOT c t
    | .Swap q1 q2        => .Swap q1 q2
    | .Ifq c thenOps elseOps =>
        .Ifq c (invertOps thenOps) (invertOps elseOps)

  /-- Mathematical adjoint / inverse of a gate sequence: reverse and invert each gate. -/
  def invertOps : List GateOp → List GateOp
    | []        => []
    | op :: ops => invertOps ops ++ [invertOp op]
end

theorem invertOps_append (xs ys : List GateOp) :
    invertOps (xs ++ ys) = invertOps ys ++ invertOps xs := by
  induction xs with
  | nil => simp [invertOps]
  | cons x rest ih =>
    simp [invertOps, ih, List.append_assoc]

mutual
  /-- Inversion of a single gate operation is an exact involution. -/
  theorem invertOp_involutive : ∀ (op : GateOp), invertOp (invertOp op) = op
    | .H _           => rfl
    | .X _           => rfl
    | .Y _           => rfl
    | .Z _           => rfl
    | .Phase _ phi   => by simp [invertOp]
    | .CNOT _ _      => rfl
    | .Swap _ _      => rfl
    | .Ifq c ts es   => by
        simp [invertOp, invertOps_involutive ts, invertOps_involutive es]

  /-- Inversion of a gate sequence is an exact involution. -/
  theorem invertOps_involutive : ∀ (ops : List GateOp), invertOps (invertOps ops) = ops
    | []        => rfl
    | op :: ops => by
        simp [invertOps, invertOps_append, invertOp_involutive op, invertOps_involutive ops]
end

/-- `invertOp` leaves `gateAccessModes` completely unchanged. -/
theorem invertOp_accessModes (op : GateOp) :
    gateAccessModes (invertOp op) = gateAccessModes op := by
  cases op <;> rfl

/-- Membership characterization for `invertOps`. -/
theorem mem_invertOps {op : GateOp} {ops : List GateOp} :
    op ∈ invertOps ops ↔ ∃ orig ∈ ops, invertOp orig = op := by
  induction ops with
  | nil => simp [invertOps]
  | cons x xs ih =>
    simp [invertOps, ih, or_comm, eq_comm]

/-- Inverting any well-typed gate operation preserves linear & `const`/`mutable` safety. -/
theorem invertOp_preserves_wellTyped {active controls : List QId} {op : GateOp}
    (h : GateWellTyped active controls op) :
    GateWellTyped active controls (invertOp op) := by
  induction h with
  | H hact hcf        => exact .H hact hcf
  | X hact hcf        => exact .X hact hcf
  | Y hact hcf        => exact .Y hact hcf
  | Z hact hcf        => exact .Z hact hcf
  | Phase hact hcf    => exact .Phase hact hcf
  | CNOT hc ht hcf    => exact .CNOT hc ht hcf
  | Swap h1 h2 hcf    => exact .Swap h1 h2 hcf
  | Ifq hc _ _ iht ihe =>
    refine .Ifq hc ?_ ?_
    · intro op' hmem
      rcases mem_invertOps.mp hmem with ⟨orig, horig, rfl⟩
      exact iht orig horig
    · intro op' hmem
      rcases mem_invertOps.mp hmem with ⟨orig, horig, rfl⟩
      exact ihe orig horig

end Qute
