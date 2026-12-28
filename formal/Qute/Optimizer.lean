/-
Formalization and machine-checked soundness proof of Qute's `GateOptimizer` pass
(mirrors `optimize_list` in `passes.py`).
-/

import Qute.Syntax
import Qute.Semantics

namespace Qute

/-- Single-step peephole reduction when prepending `op` onto an already-optimized tail `acc`. -/
def pushOpt (op : GateOp) (acc : List GateOp) : List GateOp :=
  match op, acc with
  | .H q₁, .H q₂ :: rest =>
      if q₁ = q₂ then rest else op :: .H q₂ :: rest
  | .X q₁, .X q₂ :: rest =>
      if q₁ = q₂ then rest else op :: .X q₂ :: rest
  | .Y q₁, .Y q₂ :: rest =>
      if q₁ = q₂ then rest else op :: .Y q₂ :: rest
  | .Z q₁, .Z q₂ :: rest =>
      if q₁ = q₂ then rest else op :: .Z q₂ :: rest
  | .CNOT c₁ t₁, .CNOT c₂ t₂ :: rest =>
      if c₁ = c₂ ∧ t₁ = t₂ then rest else op :: .CNOT c₂ t₂ :: rest
  | .Swap a₁ b₁, .Swap a₂ b₂ :: rest =>
      if (a₁ = a₂ ∧ b₁ = b₂) ∨ (a₁ = b₂ ∧ b₁ = a₂) then rest else op :: .Swap a₂ b₂ :: rest
  | .Phase q₁ φ₁, .Phase q₂ φ₂ :: rest =>
      if q₁ = q₂ then
        let φ := φ₁ + φ₂
        if φ = 0 then rest else .Phase q₁ φ :: rest
      else
        op :: .Phase q₂ φ₂ :: rest
  | .Phase _ φ, rest =>
      if φ = 0 then rest else op :: rest
  | _, _ => op :: acc

/-- Recursive gate optimizer mirroring `passes.optimize_list`. -/
def optimizeOps : List GateOp → List GateOp
  | [] => []
  | .Ifq c ts es :: rest =>
      pushOpt (.Ifq c (optimizeOps ts) (optimizeOps es)) (optimizeOps rest)
  | op :: rest =>
      pushOpt op (optimizeOps rest)

/-- `pushOpt op acc` is always semantically equivalent to `op :: acc`. -/
theorem pushOpt_sound (op : GateOp) (acc : List GateOp) :
    pushOpt op acc ≃ (op :: acc) := by
  cases op with
  | H q₁ =>
    cases acc with
    | nil => exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | H q₂ =>
        by_cases h : q₁ = q₂
        · subst h
          simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.hh q₁) (CircuitEq.refl tl))
        · simp [pushOpt, h]; exact CircuitEq.refl _
      | _ => exact CircuitEq.refl _
  | X q₁ =>
    cases acc with
    | nil => exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | X q₂ =>
        by_cases h : q₁ = q₂
        · subst h
          simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.xx q₁) (CircuitEq.refl tl))
        · simp [pushOpt, h]; exact CircuitEq.refl _
      | _ => exact CircuitEq.refl _
  | Y q₁ =>
    cases acc with
    | nil => exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | Y q₂ =>
        by_cases h : q₁ = q₂
        · subst h
          simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.yy q₁) (CircuitEq.refl tl))
        · simp [pushOpt, h]; exact CircuitEq.refl _
      | _ => exact CircuitEq.refl _
  | Z q₁ =>
    cases acc with
    | nil => exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | Z q₂ =>
        by_cases h : q₁ = q₂
        · subst h
          simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.zz q₁) (CircuitEq.refl tl))
        · simp [pushOpt, h]; exact CircuitEq.refl _
      | _ => exact CircuitEq.refl _
  | CNOT c₁ t₁ =>
    cases acc with
    | nil => exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | CNOT c₂ t₂ =>
        by_cases h : c₁ = c₂ ∧ t₁ = t₂
        · rcases h with ⟨rfl, rfl⟩
          simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.cnot_cnot c₁ t₁) (CircuitEq.refl tl))
        · simp [pushOpt, h]; exact CircuitEq.refl _
      | _ => exact CircuitEq.refl _
  | Swap a₁ b₁ =>
    cases acc with
    | nil => exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | Swap a₂ b₂ =>
        by_cases h : (a₁ = a₂ ∧ b₁ = b₂) ∨ (a₁ = b₂ ∧ b₁ = a₂)
        · cases h with
          | inl h1 =>
            rcases h1 with ⟨rfl, rfl⟩
            simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.swap_swap a₁ b₁) (CircuitEq.refl tl))
          | inr h2 =>
            rcases h2 with ⟨rfl, rfl⟩
            simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.swap_swap_rev a₁ b₁) (CircuitEq.refl tl))
        · simp [pushOpt, h]; exact CircuitEq.refl _
      | _ => exact CircuitEq.refl _
  | Phase q₁ φ₁ =>
    cases acc with
    | nil =>
      by_cases h0 : φ₁ = 0
      · subst h0
        simpa [pushOpt] using CircuitEq.symm (CircuitEq.phase_zero q₁)
      · simp [pushOpt, h0]; exact CircuitEq.refl _
    | cons hd tl =>
      cases hd with
      | Phase q₂ φ₂ =>
        by_cases hq : q₁ = q₂
        · subst hq
          by_cases h0 : φ₁ + φ₂ = 0
          · simp only [pushOpt, ↓reduceIte, h0]
            have hm := CircuitEq.phase_merge q₁ φ₁ φ₂
            rw [h0] at hm
            have hc := CircuitEq.trans hm (CircuitEq.phase_zero q₁)
            simpa using CircuitEq.symm (CircuitEq.append_congr hc (CircuitEq.refl tl))
          · simp only [pushOpt, ↓reduceIte, h0]
            simpa using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.phase_merge q₁ φ₁ φ₂) (CircuitEq.refl tl))
        · simp [pushOpt, hq]; exact CircuitEq.refl _
      | _ =>
        by_cases h0 : φ₁ = 0
        · subst h0
          simpa [pushOpt] using CircuitEq.symm (CircuitEq.append_congr (CircuitEq.phase_zero q₁) (CircuitEq.refl _))
        · simp [pushOpt, h0]; exact CircuitEq.refl _
  | Ifq c ts es =>
    exact CircuitEq.refl _

/-- Main Soundness Theorem: Qute's `GateOptimizer` always preserves circuit semantics. -/
theorem optimizeOps_sound : ∀ (ops : List GateOp), optimizeOps ops ≃ ops
  | [] => by simp only [optimizeOps]; exact CircuitEq.refl []
  | .Ifq c ts es :: rest => by
      simp only [optimizeOps]
      have hpush := pushOpt_sound (.Ifq c (optimizeOps ts) (optimizeOps es)) (optimizeOps rest)
      have hif := CircuitEq.ifq_congr (c := c) (optimizeOps_sound ts) (optimizeOps_sound es)
      have hrest := optimizeOps_sound rest
      have hcomb := CircuitEq.append_congr hif hrest
      exact CircuitEq.trans hpush (by simpa using hcomb)
  | .H q :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.H q) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))
  | .X q :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.X q) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))
  | .Y q :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.Y q) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))
  | .Z q :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.Z q) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))
  | .Phase q φ :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.Phase q φ) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))
  | .CNOT c t :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.CNOT c t) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))
  | .Swap a b :: rest => by
      simp only [optimizeOps]
      exact CircuitEq.trans (pushOpt_sound (.Swap a b) (optimizeOps rest))
        (CircuitEq.cons_congr (optimizeOps_sound rest))

end Qute
