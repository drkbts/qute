# Qute vs. Silq: Behavioral Regression Suite & Language Comparison

This report is generated directly from the runnable benchmark suite (`python3 -m benchmarks.report --markdown`). Every benchmark verifies Qute's **linear type checker**, **gate optimizer**, **circuit visualizer**, and **exact pre-measurement quantum state / probability distribution** against the corresponding Silq semantics (`13/13` passing).

## 1. Benchmark Matrix

| Benchmark | Category | Origin | Status | Qubits | Depth | AST (raw → opt) | Silq | Qute Python DSL | Standalone `.qute` | Verification |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `qrng` | primitives | examples | **PASS** | 1 | 2 | 3 → 3 | native (spec) | native | native | Exact \|+> statevector: P(0)=0.5, P(1)=0.5 (matches examples/hello_random.qute) |
| `bell_state` | primitives | silq_examples | **PASS** | 2 | 3 | 10 → 10 | native (`silq_examples/bell.slq`) | native | native | Exact Phi+ state (\|00>+\|11>)/sqrt(2) + disentanglement matches silq_examples/bell.slq |
| `ghz_state` | primitives | silq_examples | **PASS** | 3 | 4 | 13 → 13 | native (`silq_examples/ghz.slq`) | native | partial | Exact GHZ(3) and GHZ(4) states (\|0...0>+\|1...1>)/sqrt(2) matching silq_examples/ghz.slq |
| `superdense_coding` | protocols | new | **PASS** | 2 | 7 | 17 → 17 | native (spec) | native | unsupported | All 4 two-bit messages (00, 01, 10, 11) decoded with exact probability 1.0 |
| `deutsch_jozsa` | algorithms | new | **PASS** | 4 | 6 | 16 → 16 | native (spec) | native | unsupported | Constant-0/1 -> P(0)=1.0; balanced parity oracle -> P(0)=0.0 (exact phase kickback) |
| `bernstein_vazirani` | algorithms | silq_examples | **PASS** | 5 | 7 | 21 → 21 | native (`silq_examples/bernsteinVazirani.slq`) | native | unsupported | Recovered all 5 4-bit secrets in 1 query with exact probability 1.0 |
| `qft_equivalence` | algorithms | silq_examples | **PASS** | 3 | 8 | 20 → 20 | native (`silq_examples/qft.slq`) | native | partial | Exact amplitude match (atol=1e-10) between silq_examples/qft.slq gate circuit and built-in QFT across all 8 basis states |
| `phase_estimation` | algorithms | silq_examples | **PASS** | 4 | 6 | 20 → 20 | native (`silq_examples/phaseEstimation.slq`) | native | unsupported | Exact eigenphase recovery (P=1.0) for 6 dyadic phases m/8 matching silq_examples/phaseEstimation.slq |
| `grover_search` | algorithms | silq_examples | **PASS** | 3 | 18 | 44 → 44 | native (`silq_examples/grover.slq`) | native | unsupported | n=2 exact P=1.0000 across all 4 targets; n=3 (2 iters) P=0.945312 == theoretical 0.945313 |
| `teleportation` | protocols | silq_examples | **PASS** | 3 | 8 | 30 → 30 | native (`silq_examples/teleportation.slq`) | workaround | unsupported | 100% fidelity across 5 states (\|0>, \|1>, \|+>, \|->, P(pi/3)\|+>) via deferred measurement |
| `simon` | algorithms | silq_examples | **PASS** | 6 | 5 | 10 → 10 | native (`silq_examples/simon.slq`) | hybrid | unsupported | Exact orthogonal distribution {0,1,6,7} (0.25 each) + GF(2) solver recovers s=0b110 |
| `shor_period_finding` | algorithms | silq_examples | **PASS** | 7 | 4 | 8 → 8 | native (`silq_examples/shor.slq`) | hybrid | native | Exact peaks {0,2,4,6} (P=0.25 each, 0 leakage) in DSL & .qute; continued fractions yield r=4, factors {3,5} |
| `ancilla_uncompute` | safety | new | **PASS** | 5 | 9 | 15 → 15 | native (spec) | native | native | Clean parity uncompute across all 8 inputs + superposition (5 recycled qubits); leaky ancilla rejected statically |

## 2. High-Level Pros & Cons: Qute vs. Silq

| Dimension | Qute (Current State) | Silq (ETH Zürich) |
| :--- | :--- | :--- |
| **Host Ecosystem & Hybrid Algorithms** | **Pro:** Embedded in Python, making classical post-processing (GF(2) elimination in Simon, continued fractions in Shor) effortless and zero-boilerplate. | **Con:** Unified language requires writing classical math (`gcd`, continued fractions, GF(2) arrays) inside Silq's rigid type system. |
| **Register Initializers & Built-ins** | **Pro:** Declarative `= all` / `= 5` initializers, masked register gates (`mask=0b011`), and high-level `QFT`/`mod_exp` keep circuits concise. | **Con:** Requires explicit `for` loops to Hadamard registers; no built-in masked gates or `mod_exp` primitive. |
| **Automatic Uncomputation Safety** | **Pro:** Hidden `scope` uncomputation is statically verified by `LinearTypeChecker` (`qfree` + dependency preservation, proved in Lean 4 `formal/Qute/Uncompute.lean`) with zero user annotations. | **Pro:** Static `qfree`/`lifted` effect system proves safe automatic uncomputation at compile time and supports `forget(x=y)` (requires annotations on functions). |
| **Classical Control & Feed-Forward** | **Con:** Classical variables (`Cbool`, `Cint`) are currently measurement sinks only; protocols like Teleportation need deferred-measurement workarounds. | **Pro:** First-class classical `if`/`while`, mid-circuit measurement, and feed-forward (`teleportation.slq`, `shor.slq`, `dlog.slq`). |
| **Functions, Generics & Oracles** | **Con:** No user-defined Qute functions (`def`), register-size generics, higher-order oracles, or `reverse(U)` operator in `.qute` syntax. | **Pro:** First-class parameterized functions (`QFT[n]`), `mfree` `reverse(...)`, and higher-order `lifted` oracles (`grover.slq`, `phaseEstimation.slq`). |
| **Quantum Expressions & Predicates** | **Con:** No quantum-quantum arithmetic, comparisons (`cand != 0`, `x < N`), or bare `phase(pi)` statement; Grover requires nested `ifq` + bit-flip masks. | **Pro:** High-level expressions (`if cand != 0 { phase(pi); }`, `x < N`, `r = r * x % p`) synthesize reversible logic cleanly. |
| **Standalone Language Maturity** | **Con:** Standalone `.qute` currently supports 4/13 benchmarks natively (missing `for`, `def`, `H`/`Y`/`Z`/`Phase`/`Swap`, floats, classical control). | **Pro:** Single cohesive standalone language with full CLI runner (`silq --run`). |
| **Visualization & Debugging** | **Pro:** Built-in ASCII & Mermaid circuit visualization plus deterministic `simulate_statevector` / `register_probabilities` inspection. | **Con:** No built-in circuit diagram generator; primarily a simulator/interpreter. |

## 3. Per-Benchmark Language Notes

### `qrng` (primitives)
*Single-qubit quantum random bit generator using uniform superposition initializer.*
- **Standalone Qute:** `examples/hello_random.qute`
- **Qute pro:** Declarative `= all` initializer avoids boilerplate `H(0)` calls.
- **Qute con:** Requires explicit classical destination variable declaration (`res: cbool`).
- **Silq pro:** One-liner expression `measure(H(0))` with no separate classical declaration.
- **Silq con:** No register-wide `all` initializer; requires explicit `for` loop on `uint[n]`.

### `bell_state` (primitives)
*Creates Bell state Phi+ and verifies exact entanglement and Silq's bell.slq inverse check.*
- **Silq reference:** `silq_examples/bell.slq`
- **Standalone Qute:** `examples/bell_clean.qute`
- **Qute pro:** Clean `ifq x:` syntax in both Python DSL and standalone `.qute`.
- **Qute con:** No `forget(x=y)` construct to uncompute an outer entangled variable by assertion.
- **Silq pro:** Supports explicit `forget(x=y)` to safely uncompute entangled variables.
- **Silq con:** `forget(x=y)` is unchecked at compile time and relies on programmer proof.

### `ghz_state` (primitives)
*n-qubit GHZ entangled state preparation.*
- **Silq reference:** `silq_examples/ghz.slq`
- **Qute pro:** Explicit `QInt[n]` register and `forq` entanglement make circuit structure transparent.
- **Qute con:** Standalone `.qute` cannot parse `for` loops or `Hadamard` yet.
- **Silq pro:** Remarkably terse: `rep(n, H(0))` implicitly duplicates classical/computational basis via CNOT.
- **Silq con:** Implicit quantum duplication semantics in `vector(n, x)` can surprise newcomers.

### `superdense_coding` (protocols)
*Transmits 2 classical bits using 1 qubit of a shared Bell pair.*
- **Qute pro:** Universal gate set (`Hadamard`, `XGate`, `ZGate`, `ifq`) expresses protocol directly.
- **Qute con:** Standalone `.qute` lacks `Hadamard`/`ZGate` syntax and classical `if` parameterization.
- **Silq pro:** Supports runtime classical bit parameters natively inside a single function.
- **Silq con:** Requires explicit tuple unpacking and `measure(...)` boilerplate.

### `deutsch_jozsa` (algorithms)
*Deutsch-Jozsa oracle decision algorithm verifying exact phase kickback.*
- **Qute pro:** Register-wide `QInt[3](ALL)` and `Hadamard(x)` keep algorithm concise.
- **Qute con:** No first-class `lifted` function oracle type or bare `phase(pi)` statement.
- **Silq pro:** Accepts arbitrary classical-like `lifted` oracle functions directly as arguments.
- **Silq con:** Must manually allocate & Hadamard registers via loops.

### `bernstein_vazirani` (algorithms)
*Single-query recovery of a hidden linear bitstring s via phase kickback.*
- **Silq reference:** `silq_examples/bernsteinVazirani.slq`
- **Qute pro:** Python metaprogramming + `forq` makes parameterized oracle generation straightforward.
- **Qute con:** Oracles are constructed in host Python rather than typed first-class Qute functions.
- **Silq pro:** First-class higher-order `lifted` functions (`makeF(b)`) checked by the type system.
- **Silq con:** Verbosity around fixed-length vector types (`!B^n`, `B^n`).

### `qft_equivalence` (algorithms)
*Compares direct gate-level translation of silq_examples/qft.slq against Qute built-in QFT.*
- **Silq reference:** `silq_examples/qft.slq`
- **Qute pro:** Built-in `QFT(x)` / `QFTInverse(x)` primitives are one-liners and fast via FFT.
- **Qute con:** Built-in QFT is a simulator shortcut rather than decomposed to elementary gates; `.qute` lacks `PhaseGate`/`SwapGate`.
- **Silq pro:** Expresses generic `QFT[n]` cleanly from primitives and gets `reverse(QFT[n])` for free via `mfree`.
- **Silq con:** No built-in FFT-accelerated QFT primitive in the core syntax.

### `phase_estimation` (algorithms)
*Estimates eigenphase theta of unitary U using controlled powers and inverse QFT.*
- **Silq reference:** `silq_examples/phaseEstimation.slq`
- **Qute pro:** `QInt[p](ALL)`, `forq`, `ifq`, and `QFTInverse` compose cleanly in Python DSL.
- **Qute con:** No generic `mfree` unitary parameter `U` or `reverse(...)` operator in Qute syntax.
- **Silq pro:** Generic over any `mfree` unitary `U: int[k] !->mfree int[k]` with built-in `reverse(QFT)`.
- **Silq con:** Repeated `for l in [0..2^i)` loop is naive compared to fast-forwarded powers.

### `grover_search` (algorithms)
*Grover amplitude amplification matching silq_examples/grover.slq & grover2.slq.*
- **Silq reference:** `silq_examples/grover.slq`
- **Qute pro:** Nested `ifq` naturally synthesizes multi-controlled Z without manual Toffoli decomposition.
- **Qute con:** Lacks quantum comparisons (`cand != 0`), bare `phase(pi)`, and `lifted` oracle functions.
- **Silq pro:** `if cand != 0 { phase(pi); }` and automatic uncomputation of `f(cand)` are dramatically cleaner.
- **Silq con:** Requires type annotations like `const uint[n] !-> lifted B`.

### `teleportation` (protocols)
*Quantum state teleportation (deferred-measurement equivalent of silq_examples/teleportation.slq).*
- **Silq reference:** `silq_examples/teleportation.slq`
- **Qute pro:** Deferred-measurement unitary form verifies exact teleportation fidelity easily.
- **Qute con:** No classical `if` feed-forward on `Cbool` yet, so Alice->Bob classical channel cannot be expressed natively.
- **Silq pro:** Native mid-circuit measurement + classical feed-forward (`alice` returns `!uint[n]^2`, `bob` branches on it).
- **Silq con:** No built-in deferred-measurement lowering for hardware without dynamic circuits.

### `simon` (algorithms)
*Simon's period-finding subroutine + classical GF(2) solver matching silq_examples/simon.slq.*
- **Silq reference:** `silq_examples/simon.slq`
- **Qute pro:** Python host makes classical GF(2) linear algebra trivial to combine with Qute circuits.
- **Qute con:** Cannot express classical `while` loops, arrays, or classical Gaussian elimination inside Qute itself.
- **Silq pro:** Unified language expresses both quantum queries and classical GF(2) elimination in one file.
- **Silq con:** Writing classical matrix/array code in Silq (`!uint[n][]^n`) is much clunkier than Python.

### `shor_period_finding` (algorithms)
*Shor's order-finding core for N=15, a=7 (DSL + standalone examples/shor_period.qute).*
- **Silq reference:** `silq_examples/shor.slq`
- **Standalone Qute:** `examples/shor_period.qute`
- **Qute pro:** Concise high-level `y.mod_exp(...)` + `QFTInverse(x)` runs in both Python DSL and `.qute`.
- **Qute con:** `mod_exp` is a monolithic primitive; classical continued-fraction loop must live in Python.
- **Silq pro:** Full end-to-end Shor (including `powm`, `to_cfrac`, `while` loop) written in Silq with no special `mod_exp` builtin.
- **Silq con:** Over 100 lines of boilerplate classical math (`gcd`, `to_cfrac`, `from_cfrac`) inside the quantum language.

### `ancilla_uncompute` (safety)
*Compute-copy-uncompute ancilla hygiene, qubit recycling, and static entangled-garbage rejection.*
- **Standalone Qute:** `examples/bell_state.qute`
- **Qute pro:** Implicit `scope` hides uncomputation completely while statically inferring `qfree` safety (proved in Lean 4) and recycling physical wires.
- **Qute con:** No manual `forget(x=y)` escape hatch yet for programmer-proven disentanglement of outer variables.
- **Silq pro:** Statically proves `qfree` uncomputation and supports explicit `forget(x=y)`.
- **Silq con:** Requires explicit `qfree`/`lifted`/`const` annotations on function signatures.

## 4. Running & Extending the Suite

```bash
# Run as part of the full unittest regression suite
python3 -m unittest discover -v

# Print the terminal comparison table
python3 -m benchmarks.report

# Regenerate this Markdown comparison report
python3 -m benchmarks.report --markdown --output COMPARISON_SILQ.md
```

> **Note on live Silq execution:** If the ETH Zürich `silq` binary is installed on `PATH`, `benchmarks/specs.py` automatically invokes `silq --run` on standalone runnable `.slq` files alongside the exact mathematical verification.
