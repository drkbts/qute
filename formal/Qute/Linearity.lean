/-
Substructural linear type system and `const` vs `mutable` access-mode safety for Qute.
Mirrors `LinearTypeChecker` in `passes.py`.
-/

import Qute.Syntax

namespace Qute

/-- Physical qubit access mode in a single gate step. -/
inductive AccessMode where
  | const
  | mutable
  deriving DecidableEq, Repr

/-- Direct qubit accesses of a gate step (mirrors `Gate.get_access_modes`). -/
def gateAccessModes : GateOp → List (QId × AccessMode)
  | .H t           => [(t, .mutable)]
  | .X t           => [(t, .mutable)]
  | .Y t           => [(t, .mutable)]
  | .Z t           => [(t, .mutable)]
  | .Phase t _     => [(t, .mutable)]
  | .CNOT c t      => [(c, .const), (t, .mutable)]
  | .Swap q1 q2    => [(q1, .mutable), (q2, .mutable)]
  | .Ifq c _ _     => [(c, .const)]

/-- Count how many times qubit `q` appears in an access list. -/
def countQId (q : QId) (modes : List (QId × AccessMode)) : Nat :=
  (modes.filter (fun p => p.1 == q)).length

/-- A single gate step is conflict-free iff every qubit accessed as `mutable` appears at most once. -/
def stepNoConflict (modes : List (QId × AccessMode)) : Prop :=
  ∀ q, (q, AccessMode.mutable) ∈ modes → countQId q modes ≤ 1

/-- Executable decidable checker for `stepNoConflict`. -/
def checkStepNoConflict (modes : List (QId × AccessMode)) : Bool :=
  modes.all fun p =>
    match p.2 with
    | .const   => true
    | .mutable => decide (countQId p.1 modes ≤ 1)

theorem checkStepNoConflict_iff (modes : List (QId × AccessMode)) :
    checkStepNoConflict modes = true ↔ stepNoConflict modes := by
  unfold checkStepNoConflict stepNoConflict
  rw [List.all_eq_true]
  constructor
  · intro h q hmem
    have hq := h (q, .mutable) hmem
    simpa using hq
  · intro h p hmem
    cases hm : p.2 with
    | const => simp
    | mutable =>
      have hpair : (p.1, AccessMode.mutable) ∈ modes := by
        cases p
        simp_all
      simpa using h p.1 hpair

/-- All qubits directly mentioned in a gate step (excluding nested `Ifq` bodies). -/
def directQIds (op : GateOp) : List QId :=
  (gateAccessModes op).map Prod.fst

/-- Static well-typedness of a gate operation under active qubits and outer `const` controls. -/
inductive GateWellTyped (active : List QId) : List QId → GateOp → Prop where
  | H {controls t} :
      t ∈ active →
      stepNoConflict (gateAccessModes (.H t) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.H t)
  | X {controls t} :
      t ∈ active →
      stepNoConflict (gateAccessModes (.X t) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.X t)
  | Y {controls t} :
      t ∈ active →
      stepNoConflict (gateAccessModes (.Y t) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.Y t)
  | Z {controls t} :
      t ∈ active →
      stepNoConflict (gateAccessModes (.Z t) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.Z t)
  | Phase {controls t phi} :
      t ∈ active →
      stepNoConflict (gateAccessModes (.Phase t phi) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.Phase t phi)
  | CNOT {controls c t} :
      c ∈ active →
      t ∈ active →
      stepNoConflict (gateAccessModes (.CNOT c t) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.CNOT c t)
  | Swap {controls q1 q2} :
      q1 ∈ active →
      q2 ∈ active →
      stepNoConflict (gateAccessModes (.Swap q1 q2) ++ controls.map (·, .const)) →
      GateWellTyped active controls (.Swap q1 q2)
  | Ifq {controls c thenOps elseOps} :
      c ∈ active →
      (∀ op ∈ thenOps, GateWellTyped active (c :: controls) op) →
      (∀ op ∈ elseOps, GateWellTyped active (c :: controls) op) →
      GateWellTyped active controls (.Ifq c thenOps elseOps)

/-! ### Key Aliasing & No-Cloning Safety Theorems -/

theorem cnot_self_not_conflictFree (q : QId) (controls : List QId) :
    ¬ stepNoConflict (gateAccessModes (.CNOT q q) ++ controls.map (·, .const)) := by
  intro h
  have hmem : (q, AccessMode.mutable) ∈ gateAccessModes (.CNOT q q) ++ controls.map (·, .const) := by
    simp [gateAccessModes]
  have hle := h q hmem
  simp [gateAccessModes, countQId] at hle

theorem cnot_self_rejected (active controls : List QId) (q : QId) :
    ¬ GateWellTyped active controls (.CNOT q q) := by
  intro h
  cases h with
  | CNOT _ _ hcf => exact cnot_self_not_conflictFree q controls hcf

theorem swap_self_rejected (active controls : List QId) (q : QId) :
    ¬ GateWellTyped active controls (.Swap q q) := by
  intro h
  cases h with
  | Swap _ _ hcf =>
    have hmem : (q, AccessMode.mutable) ∈ gateAccessModes (.Swap q q) ++ controls.map (·, .const) := by
      simp [gateAccessModes]
    have hle := hcf q hmem
    simp [gateAccessModes, countQId] at hle

theorem ifq_control_mutate_rejected (active controls : List QId) (c : QId) :
    ¬ GateWellTyped active controls (.Ifq c [.X c] []) := by
  intro h
  cases h with
  | Ifq _ hthen _ =>
    have hx := hthen (.X c) (by simp)
    cases hx with
    | X _ hcf =>
      have hmem : (c, AccessMode.mutable) ∈ gateAccessModes (.X c) ++ (c :: controls).map (·, .const) := by
        simp [gateAccessModes]
      have hle := hcf c hmem
      simp [gateAccessModes, countQId] at hle

/-- Helper: if a qubit is accessed mutably in `op`, it cannot appear in `controls`. -/
theorem mutable_disjoint_from_controls
    {modes : List (QId × AccessMode)} {controls : List QId} {q : QId}
    (hcf : stepNoConflict (modes ++ controls.map (·, .const)))
    (hmut : (q, AccessMode.mutable) ∈ modes) :
    q ∉ controls := by
  intro hctrl
  have hmem : (q, AccessMode.mutable) ∈ modes ++ controls.map (·, .const) :=
    List.mem_append_left _ hmut
  have hle := hcf q hmem
  have h1 : 1 ≤ (modes.filter (fun p => p.1 == q)).length := by
    apply List.length_pos_of_mem (a := (q, AccessMode.mutable))
    simp [hmut]
  have h2 : 1 ≤ ((controls.map (·, AccessMode.const)).filter (fun p => p.1 == q)).length := by
    apply List.length_pos_of_mem (a := (q, AccessMode.const))
    simp [hctrl]
  unfold countQId at hle
  rw [List.filter_append, List.length_append] at hle
  omega

/-- Helper: CNOT control and target must be distinct whenever CNOT is well-typed. -/
theorem cnot_distinct {active controls : List QId} {c t : QId}
    (h : GateWellTyped active controls (.CNOT c t)) : c ≠ t := by
  intro heq
  subst heq
  exact cnot_self_rejected active controls c h

/-- Helper: Swap operands must be distinct whenever Swap is well-typed. -/
theorem swap_distinct {active controls : List QId} {q1 q2 : QId}
    (h : GateWellTyped active controls (.Swap q1 q2)) : q1 ≠ q2 := by
  intro heq
  subst heq
  exact swap_self_rejected active controls q1 h

/-! ### Linear Context & Program-Level Type Safety (Liveness & Use-After-Measure) -/

/-- Linear typing context mirroring `LinearTypeChecker`'s `active_vars`, `consumed_vars`, `classical_vars`. -/
structure LinearCtx where
  active    : List QId
  consumed  : List QId
  classical : List String
  deriving DecidableEq, Repr

def emptyCtx : LinearCtx :=
  { active := [], consumed := [], classical := [] }

/-- Single-statement typing judgment `StepStmt ctx stmt ctx'`. -/
inductive StepStmt : LinearCtx → Stmt → LinearCtx → Prop where
  | allocQ {ctx q} :
      q ∉ ctx.active →
      q ∉ ctx.consumed →
      StepStmt ctx (.allocQ q) { ctx with active := q :: ctx.active }
  | allocC {ctx c} :
      c ∉ ctx.classical →
      StepStmt ctx (.allocC c) { ctx with classical := c :: ctx.classical }
  | gate {ctx op} :
      GateWellTyped ctx.active [] op →
      StepStmt ctx (.gate op) ctx
  | measure {ctx q dest} :
      q ∈ ctx.active →
      dest ∈ ctx.classical →
      StepStmt ctx (.measure q dest)
        { ctx with
          active := ctx.active.erase q
          consumed := q :: ctx.consumed }
  | scope {ctx locals body} :
      (∀ q ∈ locals, q ∉ ctx.active ∧ q ∉ ctx.consumed) →
      (∀ op ∈ body, GateWellTyped (locals ++ ctx.active) [] op) →
      StepStmt ctx (.scope locals body) ctx

/-- Multi-statement typing judgment for a Qute program. -/
inductive CheckProg : LinearCtx → Program → LinearCtx → Prop where
  | nil {ctx} : CheckProg ctx [] ctx
  | cons {ctx1 ctx2 ctx3 s rest} :
      StepStmt ctx1 s ctx2 →
      CheckProg ctx2 rest ctx3 →
      CheckProg ctx1 (s :: rest) ctx3

/-- A complete program is valid iff it starts empty, type-checks, and leaves no dangling qubits. -/
def ValidProgram (p : Program) : Prop :=
  ∃ ctx, CheckProg emptyCtx p ctx ∧ ctx.active = []

/-- Context well-formedness invariant: active qubits are duplicate-free and disjoint from consumed qubits. -/
def CtxWF (ctx : LinearCtx) : Prop :=
  ctx.active.Nodup ∧ (∀ q, q ∈ ctx.active → q ∉ ctx.consumed)

theorem emptyCtx_wf : CtxWF emptyCtx := by
  refine ⟨List.nodup_nil, ?_⟩
  intro q h
  cases h

theorem stepStmt_preserves_wf {ctx ctx' : LinearCtx} {s : Stmt}
    (hwf : CtxWF ctx) (hstep : StepStmt ctx s ctx') : CtxWF ctx' := by
  rcases hwf with ⟨hnodup, hdisj⟩
  cases hstep with
  | allocQ hna hnc =>
    refine ⟨List.nodup_cons.mpr ⟨hna, hnodup⟩, ?_⟩
    intro q' hmem
    simp at hmem
    cases hmem with
    | inl heq => subst heq; exact hnc
    | inr htail => exact hdisj q' htail
  | allocC _ =>
    exact ⟨hnodup, hdisj⟩
  | gate _ =>
    exact ⟨hnodup, hdisj⟩
  | @measure q _ hmem _ =>
    refine ⟨hnodup.erase q, ?_⟩
    intro q' hmem'
    have hneq : q' ≠ q := by
      intro heq
      subst heq
      exact (List.Nodup.not_mem_erase hnodup) hmem'
    have hin : q' ∈ ctx.active := List.mem_of_mem_erase hmem'
    simp [hneq, hdisj q' hin]
  | scope _ _ =>
    exact ⟨hnodup, hdisj⟩

theorem checkProg_preserves_wf {ctx ctx' : LinearCtx} {p : Program}
    (hwf : CtxWF ctx) (hchk : CheckProg ctx p ctx') : CtxWF ctx' := by
  induction hchk with
  | nil => exact hwf
  | cons hstep _ ih => exact ih (stepStmt_preserves_wf hwf hstep)

/-- Consumed (measured) qubits remain consumed for the rest of execution. -/
theorem stepStmt_consumed_mono {ctx ctx' : LinearCtx} {s : Stmt} {q : QId}
    (hstep : StepStmt ctx s ctx') (hc : q ∈ ctx.consumed) : q ∈ ctx'.consumed := by
  cases hstep <;> simp_all

theorem checkProg_consumed_mono {ctx ctx' : LinearCtx} {p : Program} {q : QId}
    (hchk : CheckProg ctx p ctx') (hc : q ∈ ctx.consumed) : q ∈ ctx'.consumed := by
  induction hchk with
  | nil => exact hc
  | cons hstep _ ih => exact ih (stepStmt_consumed_mono hstep hc)

/-- Use-after-measure safety: once a qubit is consumed in a well-formed context, it cannot be measured again. -/
theorem no_double_measure {ctx ctx' : LinearCtx} {q : QId} {dest : String}
    (hwf : CtxWF ctx) (hc : q ∈ ctx.consumed) :
    ¬ StepStmt ctx (.measure q dest) ctx' := by
  intro hstep
  cases hstep with
  | measure hact _ =>
    exact hwf.2 q hact hc

/-- Use-after-measure safety: once a qubit is consumed in a well-formed context, no gate can target it. -/
theorem no_gate_after_measure_X {ctx ctx' : LinearCtx} {q : QId}
    (hwf : CtxWF ctx) (hc : q ∈ ctx.consumed) :
    ¬ StepStmt ctx (.gate (.X q)) ctx' := by
  intro hstep
  cases hstep with
  | gate hgt =>
    cases hgt with
    | X hact _ => exact hwf.2 q hact hc

/-- Liveness guarantee: every valid complete program leaves zero active (dangling) qubits. -/
theorem validProgram_no_dangling {p : Program} (h : ValidProgram p) :
    ∃ ctx, CheckProg emptyCtx p ctx ∧ CtxWF ctx ∧ ctx.active = [] := by
  rcases h with ⟨ctx, hchk, hact⟩
  exact ⟨ctx, hchk, checkProg_preserves_wf emptyCtx_wf hchk, hact⟩

end Qute
