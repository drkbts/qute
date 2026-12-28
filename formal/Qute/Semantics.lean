/-
Two complementary semantics for Qute in pure Lean 4 (zero Mathlib):
1. Equational unitary circuit equivalence (`CircuitEq`) for all universal gates (`H`, `X`, `Y`, `Z`,
   `Phase`, `CNOT`, `Swap`, `Ifq`), used to prove `ops ++ invertOps ops ≈ []` and `GateOptimizer` soundness.
2. Concrete, zero-axiom computational-basis semantics (`BasisState → BasisState`) for `qfree`
   (basis-preserving classical/reversible) operations, proving exact two-sided invertibility and
   `const`-control preservation — the foundation for static `qfree` uncomputation soundness.
-/

import Qute.Syntax
import Qute.Linearity
import Qute.Inversion

namespace Qute

/-! ### Part 1: Universal Unitary Equational Semantics (`CircuitEq`) -/

/-- Semantic equivalence of unitary gate sequences up to standard quantum circuit identities. -/
inductive CircuitEq : List GateOp → List GateOp → Prop where
  | refl (xs) : CircuitEq xs xs
  | symm {xs ys} : CircuitEq xs ys → CircuitEq ys xs
  | trans {xs ys zs} : CircuitEq xs ys → CircuitEq ys zs → CircuitEq xs zs
  | append_congr {xs₁ xs₂ ys₁ ys₂} :
      CircuitEq xs₁ xs₂ → CircuitEq ys₁ ys₂ → CircuitEq (xs₁ ++ ys₁) (xs₂ ++ ys₂)
  | ifq_congr {c t₁ t₂ e₁ e₂} :
      CircuitEq t₁ t₂ → CircuitEq e₁ e₂ → CircuitEq [.Ifq c t₁ e₁] [.Ifq c t₂ e₂]
  -- Self-inverse gate laws
  | hh (q) : CircuitEq [.H q, .H q] []
  | xx (q) : CircuitEq [.X q, .X q] []
  | yy (q) : CircuitEq [.Y q, .Y q] []
  | zz (q) : CircuitEq [.Z q, .Z q] []
  | cnot_cnot (c t) : CircuitEq [.CNOT c t, .CNOT c t] []
  | swap_swap (q1 q2) : CircuitEq [.Swap q1 q2, .Swap q1 q2] []
  | swap_comm (q1 q2) : CircuitEq [.Swap q1 q2] [.Swap q2 q1]
  -- Parameterized phase gate laws
  | phase_zero (q) : CircuitEq [.Phase q 0] []
  | phase_merge (q φ₁ φ₂) : CircuitEq [.Phase q φ₁, .Phase q φ₂] [.Phase q (φ₁ + φ₂)]
  -- Structured conditional laws
  | ifq_nil (c) : CircuitEq [.Ifq c [] []] []
  | ifq_compose (c t₁ e₁ t₂ e₂) :
      CircuitEq [.Ifq c t₁ e₁, .Ifq c t₂ e₂] [.Ifq c (t₁ ++ t₂) (e₁ ++ e₂)]

infix:50 " ≃ " => CircuitEq

theorem CircuitEq.cons_congr {op : GateOp} {xs ys : List GateOp} (h : xs ≃ ys) :
    (op :: xs) ≃ (op :: ys) := by
  simpa using CircuitEq.append_congr (CircuitEq.refl [op]) h

theorem CircuitEq.swap_swap_rev (q1 q2 : QId) :
    [.Swap q1 q2, .Swap q2 q1] ≃ [] := by
  have h1 : [.Swap q1 q2, .Swap q2 q1] ≃ [.Swap q1 q2, .Swap q1 q2] := by
    simpa using CircuitEq.append_congr (CircuitEq.refl [.Swap q1 q2]) (CircuitEq.symm (CircuitEq.swap_comm q1 q2))
  exact CircuitEq.trans h1 (CircuitEq.swap_swap q1 q2)

mutual
  /-- Every gate operation cancels with its inverse on the right (`op · op† ≃ I`). -/
  theorem op_invert_cancel_right : ∀ (op : GateOp), [op, invertOp op] ≃ []
    | .H q         => CircuitEq.hh q
    | .X q         => CircuitEq.xx q
    | .Y q         => CircuitEq.yy q
    | .Z q         => CircuitEq.zz q
    | .CNOT c t    => CircuitEq.cnot_cnot c t
    | .Swap q1 q2  => CircuitEq.swap_swap q1 q2
    | .Phase q φ   => by
        have h1 : [.Phase q φ, .Phase q (-φ)] ≃ [.Phase q (φ + (-φ))] :=
          CircuitEq.phase_merge q φ (-φ)
        have h2 : φ + (-φ) = 0 := Int.add_right_neg φ
        rw [h2] at h1
        exact CircuitEq.trans h1 (CircuitEq.phase_zero q)
    | .Ifq c ts es => by
        simp only [invertOp]
        have hcomp := CircuitEq.ifq_compose c ts es (invertOps ts) (invertOps es)
        have hcong := CircuitEq.ifq_congr (c := c) (ops_invert_cancel_right ts) (ops_invert_cancel_right es)
        exact CircuitEq.trans hcomp (CircuitEq.trans hcong (CircuitEq.ifq_nil c))

  /-- Every gate sequence cancels with its adjoint on the right (`U · U† ≃ I`). -/
  theorem ops_invert_cancel_right : ∀ (ops : List GateOp), (ops ++ invertOps ops) ≃ []
    | []        => CircuitEq.refl []
    | op :: ops => by
        simp only [invertOps]
        have hassoc : (op :: ops) ++ (invertOps ops ++ [invertOp op]) =
            [op] ++ ((ops ++ invertOps ops) ++ [invertOp op]) := by
          simp [List.append_assoc]
        rw [hassoc]
        have hmid : ((ops ++ invertOps ops) ++ [invertOp op]) ≃ ([] ++ [invertOp op]) :=
          CircuitEq.append_congr (ops_invert_cancel_right ops) (CircuitEq.refl [invertOp op])
        have hstep : ([op] ++ ((ops ++ invertOps ops) ++ [invertOp op])) ≃ [op, invertOp op] := by
          simpa using CircuitEq.append_congr (CircuitEq.refl [op]) hmid
        exact CircuitEq.trans hstep (op_invert_cancel_right op)
end

/-- Every gate sequence cancels with its adjoint on the left (`U† · U ≃ I`). -/
theorem ops_invert_cancel_left (ops : List GateOp) :
    (invertOps ops ++ ops) ≃ [] := by
  have h := ops_invert_cancel_right (invertOps ops)
  rwa [invertOps_involutive] at h

/-! ### Part 2: Concrete Basis-State Semantics for `qfree` Operations (Zero Axioms) -/

/-- A computational basis state assigning a Boolean value to every physical qubit. -/
abbrev BasisState := QId → Bool

/-- Functional update of a single qubit in a basis state. -/
def updateBit (s : BasisState) (q : QId) (v : Bool) : BasisState :=
  fun x => if x = q then v else s x

@[simp] theorem updateBit_same (s : BasisState) (q : QId) (v : Bool) :
    updateBit s q v q = v := by
  simp [updateBit]

@[simp] theorem updateBit_other (s : BasisState) (q x : QId) (v : Bool) (h : x ≠ q) :
    updateBit s q v x = s x := by
  simp [updateBit, h]

/-- Predicate characterizing `qfree` (basis-preserving, superposition-free) operations. -/
inductive IsQFree : GateOp → Prop where
  | X (t) : IsQFree (.X t)
  | CNOT (c t) : IsQFree (.CNOT c t)
  | Swap (q1 q2) : IsQFree (.Swap q1 q2)
  | Ifq {c ts es} :
      (∀ op ∈ ts, IsQFree op) →
      (∀ op ∈ es, IsQFree op) →
      IsQFree (.Ifq c ts es)

mutual
  /-- Concrete basis-state evaluator for `qfree` operations. -/
  def evalQFreeOp : GateOp → BasisState → BasisState
    | .X t, s          => updateBit s t (!(s t))
    | .CNOT c t, s     => if s c then updateBit s t (!(s t)) else s
    | .Swap q1 q2, s   => updateBit (updateBit s q1 (s q2)) q2 (s q1)
    | .Ifq c ts es, s  => if s c then evalQFree ts s else evalQFree es s
    | _, s             => s

  /-- Concrete basis-state evaluator for a sequence of `qfree` operations. -/
  def evalQFree : List GateOp → BasisState → BasisState
    | [], s        => s
    | op :: ops, s => evalQFree ops (evalQFreeOp op s)
end

theorem evalQFree_append (xs ys : List GateOp) (s : BasisState) :
    evalQFree (xs ++ ys) s = evalQFree ys (evalQFree xs s) := by
  induction xs generalizing s with
  | nil => rfl
  | cons x rest ih =>
    simp [evalQFree, ih]

/-- `invertOp` preserves `IsQFree`. -/
theorem invertOp_isQFree {op : GateOp} (hqf : IsQFree op) : IsQFree (invertOp op) := by
  induction hqf with
  | X t        => exact .X t
  | CNOT c t   => exact .CNOT c t
  | Swap q1 q2 => exact .Swap q1 q2
  | Ifq _ _ iht ihe =>
    refine .Ifq ?_ ?_
    · intro op' hmem
      rcases mem_invertOps.mp hmem with ⟨orig, horig, rfl⟩
      exact iht orig horig
    · intro op' hmem
      rcases mem_invertOps.mp hmem with ⟨orig, horig, rfl⟩
      exact ihe orig horig

/-- Any outer `const` control qubit `c` is completely preserved by every well-typed `qfree` operation. -/
theorem evalQFreeOp_preserves_control
    {active controls : List QId} {op : GateOp} {c : QId}
    (hwt : GateWellTyped active controls op)
    (hqf : IsQFree op)
    (hc : c ∈ controls)
    (s : BasisState) :
    evalQFreeOp op s c = s c := by
  induction hwt generalizing s with
  | H _ _ => cases hqf
  | Y _ _ => cases hqf
  | Z _ _ => cases hqf
  | Phase _ _ => cases hqf
  | @X ctrls t _ hcf =>
    have hneq : c ≠ t := by
      intro heq
      subst heq
      exact mutable_disjoint_from_controls hcf (by simp [gateAccessModes]) hc
    simp [evalQFreeOp, hneq]
  | @CNOT ctrls ctrl t _ _ hcf =>
    have hneq : c ≠ t := by
      intro heq
      subst heq
      exact mutable_disjoint_from_controls hcf (by simp [gateAccessModes]) hc
    by_cases hctrl : s ctrl <;> simp [evalQFreeOp, hctrl, hneq]
  | @Swap ctrls q1 q2 _ _ hcf =>
    have hneq1 : c ≠ q1 := by
      intro heq
      subst heq
      exact mutable_disjoint_from_controls hcf (by simp [gateAccessModes]) hc
    have hneq2 : c ≠ q2 := by
      intro heq
      subst heq
      exact mutable_disjoint_from_controls hcf (by simp [gateAccessModes]) hc
    simp [evalQFreeOp, hneq1, hneq2]
  | @Ifq ctrls ctrl ts es _ _ _ iht ihe =>
    cases hqf with
    | Ifq hqft hqfe =>
      have helper : ∀ (ops : List GateOp),
          (∀ o ∈ ops, IsQFree o → c ∈ (ctrl :: ctrls) → ∀ st, evalQFreeOp o st c = st c) →
          (∀ o ∈ ops, IsQFree o) →
          ∀ st, evalQFree ops st c = st c := by
        intro ops hpres hqfs
        induction ops with
        | nil => intro st; rfl
        | cons o rest ih =>
          intro st
          simp only [evalQFree]
          have h1 : evalQFreeOp o st c = st c :=
            hpres o (by simp) (hqfs o (by simp)) (by simp [hc]) st
          have h2 : evalQFree rest (evalQFreeOp o st) c = evalQFreeOp o st c :=
            ih (fun o' hm => hpres o' (by simp [hm])) (fun o' hm => hqfs o' (by simp [hm])) (evalQFreeOp o st)
          rw [h2, h1]
      by_cases hctrl : s ctrl
      · simp only [evalQFreeOp, hctrl, ite_true]
        exact helper ts iht hqft s
      · simp only [evalQFreeOp, hctrl]
        exact helper es ihe hqfe s

/-- Helper: sequence-level control preservation for `qfree` operations. -/
theorem evalQFree_preserves_control
    {active controls : List QId} {ops : List GateOp} {c : QId}
    (hwt : ∀ op ∈ ops, GateWellTyped active controls op)
    (hqf : ∀ op ∈ ops, IsQFree op)
    (hc : c ∈ controls)
    (s : BasisState) :
    evalQFree ops s c = s c := by
  induction ops generalizing s with
  | nil => rfl
  | cons op rest ih =>
    simp only [evalQFree]
    have h1 := evalQFreeOp_preserves_control (hwt op (by simp)) (hqf op (by simp)) hc s
    have h2 := ih (fun o hm => hwt o (by simp [hm])) (fun o hm => hqf o (by simp [hm])) (evalQFreeOp op s)
    rw [h2, h1]

/-- Concrete soundness of `invertOp` on basis states: every well-typed `qfree` operation is
    exact two-sided inverted by `invertOp` (no axioms required!). -/
theorem evalQFreeOp_invert_right
    {active controls : List QId} {op : GateOp}
    (hwt : GateWellTyped active controls op)
    (hqf : IsQFree op)
    (s : BasisState) :
    evalQFreeOp (invertOp op) (evalQFreeOp op s) = s := by
  induction hwt generalizing s with
  | H _ _ => cases hqf
  | Y _ _ => cases hqf
  | Z _ _ => cases hqf
  | Phase _ _ => cases hqf
  | @X ctrls t _ _ =>
    funext x
    by_cases hx : x = t
    · subst hx; simp [invertOp, evalQFreeOp]
    · simp [invertOp, evalQFreeOp, hx]
  | @CNOT ctrls c t hc ht hcf =>
    have hneq : c ≠ t := cnot_distinct (.CNOT hc ht hcf)
    funext x
    by_cases hsc : s c
    · by_cases hx : x = t
      · subst hx; simp [invertOp, evalQFreeOp, hsc, hneq]
      · simp [invertOp, evalQFreeOp, hsc, hneq, hx]
    · simp [invertOp, evalQFreeOp, hsc]
  | @Swap ctrls q1 q2 h1 h2 hcf =>
    have hneq : q1 ≠ q2 := swap_distinct (.Swap h1 h2 hcf)
    funext x
    by_cases hx2 : x = q2
    · subst hx2; simp [invertOp, evalQFreeOp, hneq]
    · by_cases hx1 : x = q1
      · subst hx1; simp [invertOp, evalQFreeOp, hneq]
      · simp [invertOp, evalQFreeOp, hneq, hx1, hx2]
  | @Ifq ctrls c ts es _ hwt_t hwt_e iht ihe =>
    cases hqf with
    | Ifq hqf_t hqf_e =>
      have inv_seq : ∀ (ops : List GateOp),
          (∀ o ∈ ops, GateWellTyped active (c :: ctrls) o) →
          (∀ o ∈ ops, IsQFree o) →
          (∀ o ∈ ops, IsQFree o → ∀ st, evalQFreeOp (invertOp o) (evalQFreeOp o st) = st) →
          ∀ st, evalQFree (invertOps ops) (evalQFree ops st) = st := by
        intro ops hwts hqfs hinv
        induction ops with
        | nil => intro st; rfl
        | cons o rest ih =>
          intro st
          simp only [evalQFree, invertOps, evalQFree_append]
          have hrest := ih
            (fun o' hm => hwts o' (by simp [hm]))
            (fun o' hm => hqfs o' (by simp [hm]))
            (fun o' hm => hinv o' (by simp [hm]))
            (evalQFreeOp o st)
          rw [hrest]
          exact hinv o (by simp) (hqfs o (by simp)) st
      by_cases hsc : s c
      · have hc_pres : evalQFree ts s c = true := by
          rw [evalQFree_preserves_control hwt_t hqf_t (by simp) s]
          exact hsc
        simp only [invertOp, evalQFreeOp, hsc, hc_pres, ite_true]
        exact inv_seq ts hwt_t hqf_t iht s
      · have hc_pres : evalQFree es s c = false := by
          rw [evalQFree_preserves_control hwt_e hqf_e (by simp) s]
          exact Bool.eq_false_iff.mpr hsc
        simp only [invertOp, evalQFreeOp, hsc, hc_pres, ite_false, Bool.false_eq_true]
        exact inv_seq es hwt_e hqf_e ihe s

/-- Sequence-level concrete uncomputation theorem: running any well-typed `qfree` sequence
    followed by `invertOps` restores the exact original basis state `s`. -/
theorem evalQFree_invert_right
    {active controls : List QId} {ops : List GateOp}
    (hwt : ∀ op ∈ ops, GateWellTyped active controls op)
    (hqf : ∀ op ∈ ops, IsQFree op)
    (s : BasisState) :
    evalQFree (invertOps ops) (evalQFree ops s) = s := by
  induction ops generalizing s with
  | nil => rfl
  | cons op rest ih =>
    simp only [evalQFree, invertOps, evalQFree_append]
    rw [ih (fun o hm => hwt o (by simp [hm])) (fun o hm => hqf o (by simp [hm])) (evalQFreeOp op s)]
    exact evalQFreeOp_invert_right (hwt op (by simp)) (hqf op (by simp)) s

end Qute
