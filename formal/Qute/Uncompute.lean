/-
Static inference rules and machine-checked soundness proofs for Qute's hidden
automatic uncomputation at lexical `Scope` / `Ifq` boundaries.

Uncomputation stays completely hidden in Qute syntax. The compiler statically checks
`ScopeUncomputeSafe locals body` (zero programmer annotations required):
  1. No crossing operation mutates any local variable (e.g. `Swap local ext` is rejected).
  2. No crossing operation mutates any external qubit read by local operations (no dependency clobbering).
  3. Whenever crossing operations read a local variable, every local operation must be `qfree`
     (basis-preserving, so local ancillas cannot leak superposition entanglement).

Main theorems proved below (zero `sorry`, zero axioms):
  - `scope_uncompute_restores_locals`: Every local qubit returns strictly to its initial value (`|0>`).
  - `scope_uncompute_preserves_external`: Uncomputation never disturbs any external qubit's computed value.
  - `scope_isolated_cancels`: Purely local scopes (even with `H`/`Y`/`Z`/`Phase`) cancel to identity `≃ []`.
  - `bell_leaky_scope_rejected`, `clobbered_dep_scope_rejected`, `swap_local_ext_rejected`:
    Leaky patterns are provably rejected by `ScopeUncomputeSafe`.
-/

import Qute.Syntax
import Qute.Linearity
import Qute.Inversion
import Qute.Semantics

namespace Qute

/-! ### Recursive Access Collection & Crossing Classification -/

mutual
  /-- Collects all qubit accesses recursively (including `Ifq` conditions and branch bodies). -/
  def allAccessModes : GateOp → List (QId × AccessMode)
    | .Ifq c ts es => (c, .const) :: (allAccessModesList ts ++ allAccessModesList es)
    | op           => gateAccessModes op

  /-- Collects all qubit accesses across a list of gate operations. -/
  def allAccessModesList : List GateOp → List (QId × AccessMode)
    | []        => []
    | op :: ops => allAccessModes op ++ allAccessModesList ops
end

theorem allAccessModesList_append (xs ys : List GateOp) :
    allAccessModesList (xs ++ ys) = allAccessModesList xs ++ allAccessModesList ys := by
  induction xs with
  | nil => rfl
  | cons x rest ih => simp [allAccessModesList, ih, List.append_assoc]

/-- Qubit `q` is mutated somewhere inside `op`. -/
def mutatesQId (op : GateOp) (q : QId) : Prop :=
  (q, AccessMode.mutable) ∈ allAccessModes op

/-- Qubit `q` is read (`const`) somewhere inside `op`. -/
def readsQId (op : GateOp) (q : QId) : Prop :=
  (q, AccessMode.const) ∈ allAccessModes op

/-- Qubit `q` is read or mutated somewhere inside `op`. -/
def touchesQId (op : GateOp) (q : QId) : Prop :=
  readsQId op q ∨ mutatesQId op q

/-- `op` is a crossing operation for `locals` iff it mutates at least one qubit outside `locals`. -/
def isCrossing (locals : List QId) (op : GateOp) : Bool :=
  (allAccessModes op).any fun p => p.2 == .mutable && !(locals.contains p.1)

/-- Local (non-crossing) operations inside a scope body. -/
def localOps (locals : List QId) (body : List GateOp) : List GateOp :=
  body.filter fun op => !(isCrossing locals op)

/-- Crossing operations inside a scope body (mutate at least one external qubit). -/
def crossingOps (locals : List QId) (body : List GateOp) : List GateOp :=
  body.filter fun op => isCrossing locals op

theorem isCrossing_false_mutates_local {locals : List QId} {op : GateOp} {q : QId}
    (hnc : isCrossing locals op = false) (hmut : mutatesQId op q) : q ∈ locals := by
  unfold isCrossing at hnc
  rw [List.any_eq_false] at hnc
  have h := hnc (q, .mutable) hmut
  simp at h
  exact h

/- `invertOp` preserves exact recursive qubit accesses (up to list membership). -/
mutual
  /-- `invertOp` preserves exact recursive qubit accesses. -/
  theorem mem_allAccessModes_invertOp :
      ∀ (op : GateOp) (p : QId × AccessMode),
        p ∈ allAccessModes (invertOp op) ↔ p ∈ allAccessModes op
    | .H _, _         => Iff.rfl
    | .X _, _         => Iff.rfl
    | .Y _, _         => Iff.rfl
    | .Z _, _         => Iff.rfl
    | .Phase _ _, _   => Iff.rfl
    | .CNOT _ _, _    => Iff.rfl
    | .Swap _ _, _    => Iff.rfl
    | .Ifq c ts es, p => by
        simp only [invertOp, allAccessModes, List.mem_cons, List.mem_append]
        rw [mem_allAccessModesList_invertOps ts p, mem_allAccessModesList_invertOps es p]

  /-- `invertOps` preserves exact recursive qubit accesses. -/
  theorem mem_allAccessModesList_invertOps :
      ∀ (ops : List GateOp) (p : QId × AccessMode),
        p ∈ allAccessModesList (invertOps ops) ↔ p ∈ allAccessModesList ops
    | [], _        => Iff.rfl
    | op :: ops, p => by
        simp only [invertOps, allAccessModesList_append, allAccessModesList, List.mem_append, List.append_nil]
        rw [mem_allAccessModesList_invertOps ops p, mem_allAccessModes_invertOp op p]
        exact Or.comm
end

/-! ### Static Hidden-Uncomputation Safety Judgment (`ScopeUncomputeSafe`) -/

/--
Static safety predicate for hidden automatic uncomputation of `locals` in `body`
(mirrors the check implemented in `passes.LinearTypeChecker` for `Scope`).
-/
structure ScopeUncomputeSafe (locals : List QId) (body : List GateOp) : Prop where
  /-- Rule 1: No crossing operation mutates any local variable. -/
  noCrossingMutatesLocal :
    ∀ op ∈ crossingOps locals body, ∀ l ∈ locals, ¬ mutatesQId op l
  /-- Rule 2: No crossing operation mutates any external qubit read by local operations. -/
  noCrossingClobbersDep :
    ∀ cop ∈ crossingOps locals body, ∀ lop ∈ localOps locals body,
      ∀ q, readsQId lop q → ¬ mutatesQId cop q
  /-- Rule 3: If any crossing operation touches a local variable, all local operations are `qfree`. -/
  localQFreeIfEntangled :
    (∃ cop ∈ crossingOps locals body, ∃ l ∈ locals, touchesQId cop l) →
    ∀ lop ∈ localOps locals body, IsQFree lop

/-! ### Region-Projection Lemmas on Concrete Basis States -/

/-- Two basis states agree on a qubit region `R`. -/
def agreeOn (R : QId → Prop) (s₁ s₂ : BasisState) : Prop :=
  ∀ q, R q → s₁ q = s₂ q

/-- Any `qfree` operation preserves every qubit it does not mutate. -/
theorem evalQFreeOp_preserves_unmutated
    {op : GateOp} {q : QId} (hqf : IsQFree op) (hnm : ¬ mutatesQId op q) (s : BasisState) :
    evalQFreeOp op s q = s q := by
  induction hqf generalizing s with
  | X t =>
    have hneq : q ≠ t := by
      intro heq; subst heq; exact hnm (by simp [mutatesQId, allAccessModes, gateAccessModes])
    simp [evalQFreeOp, hneq]
  | CNOT c t =>
    have hneq : q ≠ t := by
      intro heq; subst heq; exact hnm (by simp [mutatesQId, allAccessModes, gateAccessModes])
    by_cases hsc : s c <;> simp [evalQFreeOp, hsc, hneq]
  | Swap q1 q2 =>
    have hneq1 : q ≠ q1 := by
      intro heq; subst heq; exact hnm (by simp [mutatesQId, allAccessModes, gateAccessModes])
    have hneq2 : q ≠ q2 := by
      intro heq; subst heq; exact hnm (by simp [mutatesQId, allAccessModes, gateAccessModes])
    simp [evalQFreeOp, hneq1, hneq2]
  | @Ifq c ts es _ _ iht ihe =>
    have seq_pres : ∀ (ops : List GateOp),
        (∀ o ∈ ops, ¬ mutatesQId o q → ∀ st, evalQFreeOp o st q = st q) →
        (∀ o ∈ ops, ¬ mutatesQId o q) →
        ∀ st, evalQFree ops st q = st q := by
      intro ops hstep hnms
      induction ops with
      | nil => intro st; rfl
      | cons o rest ih =>
        intro st
        simp only [evalQFree]
        have h1 := hstep o (by simp) (hnms o (by simp)) st
        have h2 := ih (fun o' hm => hstep o' (by simp [hm])) (fun o' hm => hnms o' (by simp [hm])) (evalQFreeOp o st)
        rw [h2, h1]
    have hnm_mem : ∀ (ops : List GateOp),
        (q, AccessMode.mutable) ∉ allAccessModesList ops →
        ∀ o ∈ ops, ¬ mutatesQId o q := by
      intro ops
      induction ops with
      | nil => intro _ o hm; cases hm
      | cons hd tl ih =>
        intro hnot o hm hmut
        simp only [allAccessModesList, List.mem_append, not_or] at hnot
        cases List.mem_cons.mp hm with
        | inl heq => subst heq; exact hnot.1 hmut
        | inr htl => exact ih hnot.2 o htl hmut
    have hnm_t : (q, AccessMode.mutable) ∉ allAccessModesList ts := by
      intro hmem; exact hnm (by simp [mutatesQId, allAccessModes, hmem])
    have hnm_e : (q, AccessMode.mutable) ∉ allAccessModesList es := by
      intro hmem; exact hnm (by simp [mutatesQId, allAccessModes, hmem])
    by_cases hsc : s c
    · simp only [evalQFreeOp, hsc, ite_true]
      exact seq_pres ts iht (hnm_mem ts hnm_t) s
    · simp only [evalQFreeOp, hsc]
      exact seq_pres es ihe (hnm_mem es hnm_e) s

/-- If a `qfree` operation only touches qubits inside region `R`, then `evalQFreeOp` respects `agreeOn R`. -/
theorem evalQFreeOp_respects_agreeOn
    {R : QId → Prop} {op : GateOp}
    (hqf : IsQFree op)
    (hclosed : ∀ q, touchesQId op q → R q)
    {s₁ s₂ : BasisState}
    (hag : agreeOn R s₁ s₂) :
    agreeOn R (evalQFreeOp op s₁) (evalQFreeOp op s₂) := by
  induction hqf generalizing s₁ s₂ with
  | X t =>
    intro q hq
    by_cases hqt : q = t
    · subst hqt; simp [evalQFreeOp, hag q hq]
    · simp [evalQFreeOp, hqt, hag q hq]
  | CNOT c t =>
    intro q hq
    have hc : R c := hclosed c (Or.inl (by simp [readsQId, allAccessModes, gateAccessModes]))
    have hce : s₁ c = s₂ c := hag c hc
    by_cases hsc : s₁ c
    · have hsc2 : s₂ c = true := by rw [← hce]; exact hsc
      by_cases hqt : q = t
      · subst hqt; simp [evalQFreeOp, hsc, hsc2, hag q hq]
      · simp [evalQFreeOp, hsc, hsc2, hqt, hag q hq]
    · have hsc2 : s₂ c = false := by rw [← hce]; exact Bool.eq_false_iff.mpr hsc
      simp [evalQFreeOp, hsc, hsc2, hag q hq]
  | Swap q1 q2 =>
    intro q hq
    have h1 : R q1 := hclosed q1 (Or.inr (by simp [mutatesQId, allAccessModes, gateAccessModes]))
    have h2 : R q2 := hclosed q2 (Or.inr (by simp [mutatesQId, allAccessModes, gateAccessModes]))
    by_cases hq2 : q = q2
    · subst hq2; simp [evalQFreeOp, hag q1 h1]
    · by_cases hq1 : q = q1
      · subst hq1; simp [evalQFreeOp, hq2, hag q2 h2]
      · simp [evalQFreeOp, hq1, hq2, hag q hq]
  | @Ifq c ts es _ _ iht ihe =>
    have hc : R c := hclosed c (Or.inl (by simp [readsQId, allAccessModes]))
    have hce : s₁ c = s₂ c := hag c hc
    have mem_list : ∀ (ops : List GateOp) (o : GateOp), o ∈ ops →
        ∀ p, p ∈ allAccessModes o → p ∈ allAccessModesList ops := by
      intro ops o hm p hp
      induction ops with
      | nil => cases hm
      | cons hd tl ih =>
        simp only [allAccessModesList, List.mem_append]
        cases List.mem_cons.mp hm with
        | inl heq => subst heq; exact Or.inl hp
        | inr htl => exact Or.inr (ih htl)
    have seq_resp : ∀ (ops : List GateOp),
        (∀ o ∈ ops, (∀ q, touchesQId o q → R q) → ∀ st₁ st₂, agreeOn R st₁ st₂ → agreeOn R (evalQFreeOp o st₁) (evalQFreeOp o st₂)) →
        (∀ o ∈ ops, ∀ q, touchesQId o q → R q) →
        ∀ st₁ st₂, agreeOn R st₁ st₂ → agreeOn R (evalQFree ops st₁) (evalQFree ops st₂) := by
      intro ops hstep hcls
      induction ops with
      | nil => intro st₁ st₂ h; exact h
      | cons o rest ih =>
        intro st₁ st₂ h
        simp only [evalQFree]
        have h1 := hstep o (by simp) (hcls o (by simp)) st₁ st₂ h
        exact ih (fun o' hm => hstep o' (by simp [hm])) (fun o' hm => hcls o' (by simp [hm])) _ _ h1
    have hcl_t : ∀ o ∈ ts, ∀ q, touchesQId o q → R q := by
      intro o hm q ht
      apply hclosed q
      cases ht with
      | inl hr => exact Or.inl (by simp [readsQId, allAccessModes, mem_list ts o hm _ hr])
      | inr hw => exact Or.inr (by simp [mutatesQId, allAccessModes, mem_list ts o hm _ hw])
    have hcl_e : ∀ o ∈ es, ∀ q, touchesQId o q → R q := by
      intro o hm q ht
      apply hclosed q
      cases ht with
      | inl hr => exact Or.inl (by simp [readsQId, allAccessModes, mem_list es o hm _ hr])
      | inr hw => exact Or.inr (by simp [mutatesQId, allAccessModes, mem_list es o hm _ hw])
    by_cases hsc : s₁ c
    · have hsc2 : s₂ c = true := by rw [← hce]; exact hsc
      simp only [evalQFreeOp, hsc, hsc2, ite_true]
      exact seq_resp ts iht hcl_t s₁ s₂ hag
    · have hsc2 : s₂ c = false := by rw [← hce]; exact Bool.eq_false_iff.mpr hsc
      simp only [evalQFreeOp, hsc, hsc2, Bool.false_eq_true, ite_false]
      exact seq_resp es ihe hcl_e s₁ s₂ hag

theorem evalQFree_respects_agreeOn {R : QId → Prop} {ops : List GateOp}
    (hqf : ∀ op ∈ ops, IsQFree op)
    (hclosed : ∀ op ∈ ops, ∀ q, touchesQId op q → R q)
    {s₁ s₂ : BasisState} (hag : agreeOn R s₁ s₂) :
    agreeOn R (evalQFree ops s₁) (evalQFree ops s₂) := by
  induction ops generalizing s₁ s₂ with
  | nil => exact hag
  | cons op rest ih =>
    simp only [evalQFree]
    have hstep := evalQFreeOp_respects_agreeOn (hqf op (by simp)) (hclosed op (by simp)) hag
    exact ih (fun o hm => hqf o (by simp [hm])) (fun o hm => hclosed o (by simp [hm])) hstep

/-! ### Scope Execution & Main Hidden-Uncomputation Soundness Theorems -/

/-- Executes a scope body followed by Qute's hidden automatic uncomputation of `localOps`. -/
def execScopeQFree (locals : List QId) (body : List GateOp) (s : BasisState) : BasisState :=
  evalQFree (invertOps (localOps locals body)) (evalQFree body s)

/--
**Theorem 1 (Hidden Uncomputation Soundness — Zero Axioms):**
For any well-typed `qfree` scope body satisfying `ScopeUncomputeSafe locals body`,
running `body` followed by Qute's hidden uncomputation `invertOps (localOps locals body)`
restores every local qubit `l ∈ locals` to its exact initial value (`|0>`).
Works for arbitrary interleavings of local and crossing operations!
-/
theorem scope_uncompute_restores_locals
    {active controls locals : List QId} {body : List GateOp}
    (hwt : ∀ op ∈ body, GateWellTyped active controls op)
    (hqf : ∀ op ∈ body, IsQFree op)
    (hsafe : ScopeUncomputeSafe locals body)
    (s : BasisState) :
    ∀ l ∈ locals, execScopeQFree locals body s l = s l := by
  -- Define the closed local-dependency region: R q ↔ q ∈ locals ∨ (some local op reads q)
  let R : QId → Prop := fun q => q ∈ locals ∨ ∃ lop ∈ localOps locals body, readsQId lop q
  -- Every op in `localOps locals body` only touches qubits in `R`
  have hlocal_closed : ∀ lop ∈ localOps locals body, ∀ q, touchesQId lop q → R q := by
    intro lop hlop q ht
    cases ht with
    | inl hr => exact Or.inr ⟨lop, hlop, hr⟩
    | inr hw =>
      have hnc : isCrossing locals lop = false := by
        have hmem := (List.mem_filter.mp hlop).2
        simpa using hmem
      exact Or.inl (isCrossing_false_mutates_local hnc hw)
  -- Every op in `crossingOps locals body` preserves every qubit in `R`
  have hcross_pres : ∀ cop ∈ crossingOps locals body, ∀ st, agreeOn R (evalQFreeOp cop st) st := by
    intro cop hcop st q hq
    have hcop_body : cop ∈ body := (List.mem_filter.mp hcop).1
    have hnm : ¬ mutatesQId cop q := by
      cases hq with
      | inl hl => exact hsafe.noCrossingMutatesLocal cop hcop q hl
      | inr hdep =>
        rcases hdep with ⟨lop, hlop, hr⟩
        exact hsafe.noCrossingClobbersDep cop hcop lop hlop q hr
    exact evalQFreeOp_preserves_unmutated (hqf cop hcop_body) hnm st
  -- Induction: on region `R`, running `xs` agrees with running `localOps locals xs`
  have hproj : ∀ (xs : List GateOp),
      (∀ op ∈ xs, op ∈ body) →
      ∀ s₁ s₂, agreeOn R s₁ s₂ → agreeOn R (evalQFree xs s₁) (evalQFree (localOps locals xs) s₂) := by
    intro xs hsub
    induction xs with
    | nil =>
      intro s₁ s₂ hag
      simpa [localOps, evalQFree] using hag
    | cons op rest ih =>
      intro s₁ s₂ hag
      have hop_body : op ∈ body := hsub op (by simp)
      cases hc : isCrossing locals op with
      | true =>
        have hcop : op ∈ crossingOps locals body := List.mem_filter.mpr ⟨hop_body, hc⟩
        have hag1 : agreeOn R (evalQFreeOp op s₁) s₂ := by
          intro q hq
          rw [hcross_pres op hcop s₁ q hq]
          exact hag q hq
        simpa [localOps, evalQFree, hc] using ih (fun o hm => hsub o (by simp [hm])) (evalQFreeOp op s₁) s₂ hag1
      | false =>
        have hlop : op ∈ localOps locals body := List.mem_filter.mpr ⟨hop_body, by simp [hc]⟩
        have hag1 : agreeOn R (evalQFreeOp op s₁) (evalQFreeOp op s₂) :=
          evalQFreeOp_respects_agreeOn (hqf op hop_body) (hlocal_closed op hlop) hag
        simpa [localOps, evalQFree, hc] using
          ih (fun o hm => hsub o (by simp [hm])) (evalQFreeOp op s₁) (evalQFreeOp op s₂) hag1
  -- Therefore `evalQFree body s` and `evalQFree (localOps locals body) s` agree on `R`
  have hbody_ag : agreeOn R (evalQFree body s) (evalQFree (localOps locals body) s) :=
    hproj body (fun _ hm => hm) s s (fun _ _ => rfl)
  -- `invertOps (localOps locals body)` is also `qfree` and closed on `R`
  have hinv_qf : ∀ op ∈ invertOps (localOps locals body), IsQFree op := by
    intro op hm
    rcases mem_invertOps.mp hm with ⟨orig, horig, rfl⟩
    exact invertOp_isQFree (hqf orig (List.mem_filter.mp horig).1)
  have hinv_closed : ∀ op ∈ invertOps (localOps locals body), ∀ q, touchesQId op q → R q := by
    intro op hm q ht
    rcases mem_invertOps.mp hm with ⟨orig, horig, rfl⟩
    apply hlocal_closed orig horig q
    cases ht with
    | inl hr => exact Or.inl ((mem_allAccessModes_invertOp orig (q, .const)).mp hr)
    | inr hw => exact Or.inr ((mem_allAccessModes_invertOp orig (q, .mutable)).mp hw)
  have hfinal_ag : agreeOn R
      (evalQFree (invertOps (localOps locals body)) (evalQFree body s))
      (evalQFree (invertOps (localOps locals body)) (evalQFree (localOps locals body) s)) :=
    evalQFree_respects_agreeOn hinv_qf hinv_closed hbody_ag
  -- By `evalQFree_invert_right`, the RHS is literally `s`!
  have hloc_wt : ∀ op ∈ localOps locals body, GateWellTyped active controls op :=
    fun op hm => hwt op (List.mem_filter.mp hm).1
  have hloc_qf : ∀ op ∈ localOps locals body, IsQFree op :=
    fun op hm => hqf op (List.mem_filter.mp hm).1
  have hcancel : evalQFree (invertOps (localOps locals body)) (evalQFree (localOps locals body) s) = s :=
    evalQFree_invert_right hloc_wt hloc_qf s
  intro l hl
  have hres := hfinal_ag l (Or.inl hl)
  rw [hcancel] at hres
  exact hres

/--
**Theorem 2 (External Effect Preservation):**
Qute's hidden uncomputation pass (`invertOps (localOps locals body)`) NEVER modifies any
external qubit `e ∉ locals`, preserving all crossing computations intact.
-/
theorem scope_uncompute_preserves_external
    {locals : List QId} {body : List GateOp}
    (hqf : ∀ op ∈ localOps locals body, IsQFree op)
    (s : BasisState) :
    ∀ e, e ∉ locals → execScopeQFree locals body s e = evalQFree body s e := by
  intro e he
  unfold execScopeQFree
  have hstep : ∀ (ops : List GateOp),
      (∀ op ∈ ops, IsQFree op) →
      (∀ op ∈ ops, ¬ mutatesQId op e) →
      ∀ st, evalQFree ops st e = st e := by
    intro ops hqfs hnms
    induction ops with
    | nil => intro st; rfl
    | cons op rest ih =>
      intro st
      simp only [evalQFree]
      have h1 := evalQFreeOp_preserves_unmutated (hqfs op (by simp)) (hnms op (by simp)) st
      have h2 := ih (fun o hm => hqfs o (by simp [hm])) (fun o hm => hnms o (by simp [hm])) (evalQFreeOp op st)
      rw [h2, h1]
  apply hstep (invertOps (localOps locals body))
  · intro op hm
    rcases mem_invertOps.mp hm with ⟨orig, horig, rfl⟩
    exact invertOp_isQFree (hqf orig horig)
  · intro op hm hmut
    rcases mem_invertOps.mp hm with ⟨orig, horig, rfl⟩
    have hmut_orig : mutatesQId orig e := (mem_allAccessModes_invertOp orig (e, .mutable)).mp hmut
    have hnc : isCrossing locals orig = false := by
      simpa using (List.mem_filter.mp horig).2
    exact he (isCrossing_false_mutates_local hnc hmut_orig)

/--
**Theorem 3 (Isolated Universal Scope Cancellation):**
When a scope has no crossing operations (`crossingOps locals body = []`), arbitrary
invertible unitary operations (including `H`, `Y`, `Z`, `Phase`) cleanly cancel to identity `≃ []`.
-/
theorem scope_isolated_cancels (locals : List QId) (body : List GateOp)
    (hiso : crossingOps locals body = []) :
    (body ++ invertOps (localOps locals body)) ≃ [] := by
  have hloc_eq : localOps locals body = body := by
    induction body with
    | nil => rfl
    | cons op rest ih =>
      cases hc : isCrossing locals op with
      | true =>
        simp [crossingOps, hc] at hiso
      | false =>
        have hiso' : crossingOps locals rest = [] := by
          simpa [crossingOps, hc] using hiso
        simp only [localOps, List.filter_cons, hc, Bool.not_false, ↓reduceIte]
        exact congrArg (op :: ·) (ih hiso')
  rw [hloc_eq]
  exact ops_invert_cancel_right body

/-! ### Negative Soundness Checks: Unsafe Patterns Provably Rejected -/

/-- Superposition ancilla entangled with an external target (`H(temp); ifq temp: X(target)`) is rejected. -/
theorem bell_leaky_scope_rejected (temp target : QId) (hne : temp ≠ target) :
    ¬ ScopeUncomputeSafe [temp] [.H temp, .Ifq temp [.X target] []] := by
  intro hsafe
  have hcross_ifq : isCrossing [temp] (.Ifq temp [.X target] []) = true := by
    simp [isCrossing, allAccessModes, allAccessModesList, gateAccessModes, Ne.symm hne]
  have hnc_h : isCrossing [temp] (.H temp) = false := by
    simp [isCrossing, allAccessModes, gateAccessModes]
  have hmem_cross : .Ifq temp [.X target] [] ∈ crossingOps [temp] [.H temp, .Ifq temp [.X target] []] := by
    simp [crossingOps, hcross_ifq]
  have hmem_loc : .H temp ∈ localOps [temp] [.H temp, .Ifq temp [.X target] []] := by
    simp [localOps, hnc_h]
  have htouch : touchesQId (.Ifq temp [.X target] []) temp :=
    Or.inl (by simp [readsQId, allAccessModes])
  have hqf := hsafe.localQFreeIfEntangled ⟨.Ifq temp [.X target] [], hmem_cross, temp, by simp, htouch⟩ (.H temp) hmem_loc
  cases hqf

/-- Mutating an external variable `x` that a local variable `t` depended on is rejected. -/
theorem clobbered_dep_scope_rejected (x t out : QId) (hxt : x ≠ t) :
    ¬ ScopeUncomputeSafe [t] [.CNOT x t, .X x, .CNOT t out] := by
  intro hsafe
  have hnc_cnot : isCrossing [t] (.CNOT x t) = false := by
    simp [isCrossing, allAccessModes, gateAccessModes]
  have hcross_x : isCrossing [t] (.X x) = true := by
    simp [isCrossing, allAccessModes, gateAccessModes, hxt]
  have hmem_loc : .CNOT x t ∈ localOps [t] [.CNOT x t, .X x, .CNOT t out] := by
    simp [localOps, hnc_cnot]
  have hmem_cross : .X x ∈ crossingOps [t] [.CNOT x t, .X x, .CNOT t out] := by
    simp [crossingOps, hcross_x]
  have hread : readsQId (.CNOT x t) x := by simp [readsQId, allAccessModes, gateAccessModes]
  have hmut : mutatesQId (.X x) x := by simp [mutatesQId, allAccessModes, gateAccessModes]
  exact hsafe.noCrossingClobbersDep (.X x) hmem_cross (.CNOT x t) hmem_loc x hread hmut

/-- Swapping a local ancilla `t` with an external variable `ext` is rejected. -/
theorem swap_local_ext_rejected (t ext : QId) (hne : ext ≠ t) :
    ¬ ScopeUncomputeSafe [t] [.Swap t ext] := by
  intro hsafe
  have hcross : isCrossing [t] (.Swap t ext) = true := by
    simp [isCrossing, allAccessModes, gateAccessModes, hne]
  have hmem_cross : .Swap t ext ∈ crossingOps [t] [.Swap t ext] := by
    simp [crossingOps, hcross]
  have hmut : mutatesQId (.Swap t ext) t := by simp [mutatesQId, allAccessModes, gateAccessModes]
  exact hsafe.noCrossingMutatesLocal (.Swap t ext) hmem_cross t (by simp) hmut

end Qute
