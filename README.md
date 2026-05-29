# Qute: High-Level Substructural Quantum Programming Language

Qute is a premium, high-level, strongly-typed **Quantum Programming Language (QPL)** embedded directly in Python. Designed around a **no-qubit philosophy**, it enables developers to think and program in higher levels of abstraction using register-wide types rather than individual raw qubits.

Equipped with a compile-time static substructural **Linear Type Checker**, an **AST Gate Optimizer**, and a **State-Vector Quantum Simulator**, Qute provides a complete pipeline from code construction to simulation execution.

---

## 💡 Inspirations & Design Roots

Qute's syntax, type system, and compiler passes are heavily inspired by cutting-edge developments in quantum programming languages and classical substructural type systems:

* **🇨🇭 Silq (ETH Zürich)**: The crown jewel of Qute's safety guarantees—the declarative **`Uncompute`** blocks and **`const` vs `mutable` physical data type access modes**—is inspired directly by **Silq**. Silq pioneered the idea of hiding physical qubit layout, supporting automatic uncomputation of temporary registers to prevent decoherence, and recycling variables to simplify the developer experience.
* **⚛️ Q# (Microsoft)**: Qute's emphasis on a **no-qubit philosophy**, treating quantum variables (`Qbool`, `Qint`) as first-class high-level registers, and isolating physical wires from logical operations draws inspiration from the high-level, register-oriented style of **Q#**.
* **🦀 Rust & Classical Linear Logic**: Qute's strict compile-time **substructural linear type-checker** (which catches use-after-free, use-after-measure, and liveness leaks) is rooted in **substructural logic** and **linear type systems**, similar to the borrow checker in **Rust**.

---

## 📐 Lexical Scoping Architecture & Expressiveness

In Qute, **a program is structurally a sequence of lexical scopes**, and every nested scope (including the clauses/branches of an `ifq` quantum conditional) is an **uncompute scope**.

### ❓ Would we lose in expressiveness by doing this?

**No, absolutely not!** We do not lose any computational or physical expressiveness:

1. **Unitary Operations Are Reversible**: The laws of quantum mechanics dictate that all closed quantum evolutions are unitary (and therefore mathematically reversible). Any temporary workspace allocation must be cleanly uncomputed back to state $|0\rangle$ to prevent **entanglement leaks** and **decoherence** (decoherence occurs if we discard an entangled scratch qubit).
2. **Compute-Copy-Uncompute Pattern**: For any classical-like function $f(x)$ evaluated on a superposition, the universal pattern is:

   * Allocate local temporary scratch variables.
   * Compute the function into the scratch variables.
   * Copy the result to an external/parent target register (via CNOT/addition).
   * Uncompute the local scratch variables back to $|0\rangle$.

   Because Qute's **selective uncomputation** automatically preserves operations that modify external targets, this universal pattern is natively supported in every scope with zero boilerplate!
3. **Outer/Global Scope for Measurement**: Non-unitary operations (such as `Measure`) are restricted to the outermost/global scope of the program, where the final classical outcomes are gathered.

Consequently, any physically realizable quantum algorithm can be structured as a nested sequence of uncompute scopes followed by measurements in the global scope. By making uncomputation the *default* behavior of every lexical boundary, Qute prevents developers from accidentally writing un-physical programs, without sacrificing an ounce of universal quantum expressiveness!

---

## 🌟 Key Features

### 1. No-Qubit Design Philosophy

Developers do not deal with individual physical qubits or raw indexing workarounds. Instead, we use high-level structured quantum data types:

* **`Qbool("name")`**: Allocates a single-qubit quantum boolean variable (`Qbool`).
* **`QInt[N]("name")`**: Allocates a template-style, multi-qubit quantum integer register (`Qint`) of size `N` (for size $\ge 1$).
* **Standard Python Indexing**: Explicit bit references (e.g. `x[0]`) support integrated static Python bounds checking out-of-the-box.

### ⚡ Quantum Variable Initializers (`init=value` / `init=ALL`)

By default, newly allocated quantum variables (`Qbool`, `Qint`) are initialized to state $|0\rangle$ (or `False`). Typically, quantum registers are initialized either to a specific classical value or placed in a uniform superposition using Hadamard gates.

To eliminate allocation boilerplate, Qute supports **first-class variable initializers** directly inside the declarations via the `init` parameter:

#### A. Classical Value Initialization

Initialize a register directly to an integer or boolean value. Under the hood, the compiler automatically generates the required $X$ gate sequences to prepare the target state:

```python
# Allocated and initialized to state |5> (equivalent to y = 5)
y := QInt[3](init=5)

# Allocated and initialized to |1> (True)
b := Qbool(init=True)
```

#### B. Uniform Superposition (`ALL`)

Initialize a register directly to a uniform superposition of all basis states. Under the hood, the compiler automatically applies the Walsh-Hadamard transform (`H` gate) to all qubits in the register:

```python
from compiler import ALL

# Allocated and initialized to uniform superposition (1/sqrt(8) * (|0> + |1> + ... + |7>))
z := QInt[3](init=ALL)
```

### 2. High-Level Inplace Quantum Arithmetic

Under the **No-Cloning Theorem**, quantum states cannot be cloned out-of-place (e.g. $y = x + n$ is physically impossible). Therefore, all quantum arithmetic is fundamentally **inplace** ($|x\rangle \to |(x + n) \bmod 2^N\rangle$).

In Qute, the Python expression **`x + 3`** is used to build the AST node. The DSL explicitly renders and prints this statement as **`x += 3`** to reinforce to the programmer that this is an inplace mutation of register `x`:

```python
# Modulo-8 arithmetic in superposition: compiles to inplace modular addition
x + 3
```

Mathematical transformations are handled dynamically at the state-vector level without requiring manual qubit routing.

### 3. Register-Wide & Masked Gates

Apply gate operations to entire registers or specify selective subsets of qubits using bitwise masks:

```python
Hadamard(y)                # Walsh-Hadamard superposition on all register bits
Hadamard(x, mask=0b011)    # Superposes only bits 0 and 1 of a 3-qubit register
```

### 4. First-Class Classical Registers

No string-based variable workarounds. Classical registers (`Cbool`, `Cint`) are first-class variables. Their names are automatically derived from their Python variable names, enabling full type and scope check safety:

```python
res := Cint()
Measure(x, res)
```

### 5. Inline Declarations (Walrus Operator)

Construct self-contained AST blocks while preserving Python local-scope binding by declaring variables inline directly in the program definition using the walrus operator (`:=`). Variable names are automatically extracted from Python's call frame stack, eliminating string literal duplication:

```python
Program([
    a := Qbool(),
    c1 := Cbool(),
    Hadamard(a),
    Measure(a, c1)
])
```

---

## 🛠️ Compiler & Pipeline Architecture

```mermaid
graph TD
    A[AST Program Definition] --> B[Linear Type Checker]
    B -->|Linearity, Scope, Types Verified| C[Gate Optimizer Pass]
    C -->|Redundancy Canceled| D[Quantum Simulator Engine]
    D -->|State-Vector Evolution| E[Classical Measurement Outcomes]
```

### 1. Substructural Linear Type Checker (`passes.py`)

To prevent physical violations of quantum mechanics (such as the **No-Cloning Theorem**), Qute implements a strict linear type-checking pass:

* **Linearity Enforcement**: Ensures quantum variables cannot be cloned, double-used, or accessed after measurement (**Use-After-Free** prevention).
* **Liveness Guarantees**: Catches register leaks by requiring all allocated quantum variables to be measured before program termination.
* **Scope Validation**: Ensures classical destination variables are explicitly declared before measurement.
* **Type Matching**: Strictly validates that `Qbool` only measures into `Cbool`, and `Qint` only measures into `Cint`.

### 2. AST Gate Optimizer Pass (`passes.py`)

A compile-time optimization pass that identifies and cancels out consecutive redundant self-inverse gates:

* Identifies consecutive $H \cdot H = I$ and $X \cdot X = I$ identities.
* Matches exact registers, physical bit indices, and bitmasks to perform surgical cancellation without altering the program logic.

### 3. State-Vector Quantum Simulator Engine (`simulator.py`)

A highly optimized Fortran-ordered multi-dimensional state-vector simulator that compiles AST nodes into linear algebra transformations:

* Maps high-level variables (registers and scalars) dynamically to absolute physical qubit indices.
* Handles single-qubit rotations, multi-controlled CNOT gates, and register-level modular shifting.
* Simulates probabilistic collapse and wave-function normalization upon destructive measurements, fully preserving entanglement.

---

## 📂 Codebase Structure

The project has been split into clean, modular, logical components:

* **`language.py`**: Core AST and DSL definitions (Variables, Registers, Gates, Program structures).
* **`passes.py`**: Static analysis, type-checking rules (`LinearTypeChecker`), and optimization (`GateOptimizer`).
* **`simulator.py`**: High-fidelity multidimensional quantum execution simulator.
* **`compiler.py`**: Facade interface re-exporting the entire API to preserve backward compatibility, containing runnable verification demonstrations.
* **`test_compiler.py`**: A comprehensive test suite covering all AST representations, linear check failures, optimizer passes, and simulation assertions.

---

## 🚀 Getting Started

### 📋 Prerequisites

Ensure you have `numpy` installed:

```bash
pip install numpy
```

### 🏃 Running the Demonstrations

Execute the facade compiler script to run interactive demonstrations of entanglement (Bell States), masked arithmetic in superposition, Walsh-Hadamard registers, and compile-time static error catching:

```bash
python3 compiler.py
```

### 🧪 Running the Unit Tests

Execute the unit test suite built using Python's native `unittest` framework:

```bash
python3 test_compiler.py
```

---

## 📝 DSL Program Example (Bell State Entanglement)

Here is a complete program that entangles two quantum registers and measures their outcomes into classical registers:

```python
from compiler import Program, Qbool, Cbool, Hadamard, XGate, ifq, Measure, LinearTypeChecker, QuantumSimulator

# Define and execute the entangled circuit
bell_program = Program([
    a := Qbool(),
    b := Qbool(),
    c1 := Cbool(),
    c2 := Cbool(),

    Hadamard(a),                 # Put data type 'a' into superposition

    # Entangle data type 'b' with 'a' using a quantum conditional block
    ifq(a, then_body=[
        XGate(b)
    ]),

    Measure(a, c1),              # Measure both data types into classical booleans
    Measure(b, c2)
])

# 1. Statically type-check the program
LinearTypeChecker().check(bell_program)

# 2. Simulate the state-vector evolution
results = QuantumSimulator().run(bell_program)
print(f"Simulation Outcome: {results}")
# Verification: c1 and c2 are GUARANTEED to be identical (both True or both False)
```

---

## 🚀 Shor's Period-Finding Algorithm (Quantum Phase Estimation)

Qute natively supports **Quantum Fourier Transforms** (`QFT`, `QFTInverse`) and **Quantum Modular Exponentiation** (`y.mod_exp`), allowing full, high-level simulation of Shor's period-finding algorithm (the core quantum component of Shor's integer factorization algorithm).

Here is a complete program that simulates period-finding to factor $N = 15$ with coprime base $a = 7$ (where $r = 4$):

```python
from compiler import (
    Program, QInt, Cint, Hadamard, XGate,
    QFTInverse, Measure, LinearTypeChecker, QuantumSimulator
)

# 1. Build Shor's period-finding circuit
shor_program = Program([
    x := QInt[3](), # 3-qubit exponent register (states 0 to 7)
    y := QInt[4](), # 4-qubit target register (15 < 16)
    res_x := Cint(),
    res_y := Cint(),

    Hadamard(x),                              # Superpose exponent register
    XGate(y, mask=0b0001),                    # Initialize target register y to state |1> using mask
    y.mod_exp(base=7, exponent=x, modulus=15), # Perform modular exponentiation in superposition!
    QFTInverse(x),                            # Find phase frequencies using Inverse QFT

    Measure(x, res_x),
    Measure(y, res_y)
])

# 2. Check linear safety and liveness
LinearTypeChecker().check(shor_program)

# 3. Run phase-vector simulation
sim = QuantumSimulator()
outcomes = sim.run(shor_program)
print(f"Measured Exponent Register x: {outcomes['res_x']} (phase {outcomes['res_x']}/8)")
print(f"Measured Target Register y: {outcomes['res_y']}")

# Verification: Measured x is strictly in {0, 2, 4, 6} (multiples of 2**3 / r = 8/4 = 2),
# enabling classical continued fractions to perfectly reconstruct the period r = 4!
```

---

## 🧹 Implicit Uncompute Scopes (`Scope` / `scope`)

To compute classical functions on quantum superpositions safely, temporary variables are often allocated. However, they cannot be simply overwritten or discarded because they remain **entangled** with the primary register. Discarding them causes **decoherence and state corruption**. Instead, they must be **uncomputed** back to state $|0\rangle$ before being released.

Qute natively supports a powerful, first-class notion of **implicit uncompute scopes** (`Scope` or helper `scope`). A scope encapsulates a block of operations, automatically managing the lifecycles and uncomputation of all local allocations.

### 💡 Selective Uncomputation: The compute-copy-uncompute Pattern

A scope automatically identifies all quantum variables declared *directly* within its body as **local variables**. At the scope boundary, the compiler automatically appends the mathematical inverses of only **local computations**—preserving crossing operations on external variables (such as copying data to a parent register) intact!

Additionally, `Uncompute` is fully retained as a subclass of `Scope` for 100% backward compatibility.

```python
from compiler import Program, Qbool, Cbool, Hadamard, CNOT, scope, Measure, LinearTypeChecker

# 't' is a temporary variable that will be safely uncomputed and recycled
prog = Program([
    y := Qbool(),
    res_y := Cbool(),

    scope([
        t := Qbool(),     # Local temporary qbool (local variable)
        Hadamard(t),      # Superpose temporary (local operation -> will be uncomputed!)
        CNOT(t, y)        # Entangle with parent 'y' (crossing operation -> preserved!)
        # The compiler AUTOMATICALLY appends [Hadamard(t)] in reverse order!
    ]),

    Measure(y, res_y)     # Statically type-checks perfectly without needing to measure 't'!
])

LinearTypeChecker().check(prog)
```

---

## 🎛️ Quantum Conditional Control (`ifq`)

Qute introduces a first-class **quantum conditional block** (`ifq` / `ifq-else`) with full support for optional `else` branches and arbitrary nesting. By mapping conditional execution directly to quantum orthogonal sub-spaces, Qute allows conditional statements to execute while seamlessly maintaining superpositions and entanglement.

```python
from compiler import Program, Qbool, Cbool, Hadamard, XGate, ifq, Measure, LinearTypeChecker

prog = Program([
    ctrl := Qbool(),
    tgt := Qbool(),
    res_ctrl := Cbool(),
    res_tgt := Cbool(),

    Hadamard(ctrl),

    # Conditional execution: executes then_body on |1> state, else_body on |0> state!
    ifq(ctrl,
        then_body=[
            XGate(tgt)
        ],
        else_body=[
            Hadamard(tgt)
        ]
    ),

    Measure(ctrl, res_ctrl),
    Measure(tgt, res_tgt)
])

LinearTypeChecker().check(prog)
```

### ⚡ Direct Allocation & Implicit Uncomputation inside `ifq` Branches

Because `then_body` and `else_body` are treated as **implicit uncompute scopes**, you can allocate new temporary quantum registers directly inside `ifq` branches. The compiler will automatically manage their lifetimes, uncompute local operations, and recycle their resources at the branch boundary with zero manual wrapping:

```python
from compiler import Program, Qbool, Cbool, Hadamard, CNOT, ifq, Measure, LinearTypeChecker

prog = Program([
    ctrl := Qbool(),
    target := Qbool(),
    res_c := Cbool(),
    res_t := Cbool(),

    Hadamard(ctrl),

    # New temporary variable 'temp' is declared directly inside the 'then_body'!
    ifq(ctrl, then_body=[
        temp := Qbool(),       # Allocated locally inside the branch
        Hadamard(temp),        # Local operation (gets automatically uncomputed!)
        CNOT(temp, target)     # Crossing operation to parent register (preserved!)
        # The compiler automatically uncomputes 'temp' at the end of the branch!
    ]),

    Measure(ctrl, res_c),
    Measure(target, res_t)     # Static type checking and simulation succeed perfectly!
])

LinearTypeChecker().check(prog)
```

---

## 🔄 Bounded Classical-Controlled Loops (`For` / `forq`)

Quantum algorithms often require repeating sequences of parameterized quantum operations (such as QFT, Grover diffusions, or trotterization steps) structured over classical index ranges.

Qute introduces a first-class **classical-controlled loop** (`For` / `forq`) to encapsulate bounded loops directly inside the program AST. It takes a Python iterable (like `range(N)`) and a `body_callable` (which receives the loop index and returns a list of AST operations). The loop is automatically unrolled at construction time:

```python
from compiler import Program, QInt, Cint, Hadamard, forq, Measure, LinearTypeChecker

# Apply Walsh-Hadamard superposition on all register qubits using a forq loop!
prog = Program([
    x := QInt[3](),
    res := Cint(),

    forq(range(3), lambda i: [
        Hadamard(x[i])
    ]),

    Measure(x, res)
])

LinearTypeChecker().check(prog)
```

Additionally, `forq` loops can be embedded directly inside `Uncompute` or implicit `scope` blocks; they unroll and uncompute seamlessly in reverse order!

### 🔍 Code Block Capabilities: What is Allowed and Forbidden?

To ensure physical correctness (conforming to the unitary evolution of quantum states and preventing implicit measurement or scope mismatches), Qute defines strict compile-time boundaries on what can occur inside an `ifq` block:

#### 1. ✅ Fully Supported (Any Unitary Block)

Any operation that is physically **unitary** is completely allowed, including:

* **All Quantum Gates**: `Hadamard(x)`, `XGate(y)`, `Negate(y)`, or nested `ifq` blocks (yielding multi-controlled structures).
* **Inplace Quantum Arithmetic**: `x + 3` or `x - 1` (yielding controlled modular register addition).
* **Quantum Transforms**: `QFT(x)` or `QFTInverse(y)` (yielding controlled-QFT).
* **Modular Exponentiation**: `y.mod_exp(base, exponent, modulus)` (yielding controlled modular exponentiation).
* **Declarative Uncomputation & Lexical Scopes**: Entire nested `scope([...])` or `Uncompute([...])` blocks are **fully allowed**.
* **Direct Quantum Variable Allocations**: Since `then_body` and `else_body` are treated as **implicit uncompute scopes**, you can allocate new temporary quantum registers (like `temp := Qbool()`) **directly** inside these branches! The compiler will automatically uncompute and recycle them at the branch boundary with zero boilerplate!

#### 2. ❌ Statically Forbidden (Physical Violations)

The `LinearTypeChecker` will statically reject the following operations inside `ifq` or `ifq-else` branches:

* **Measurements (`Measure`)**: Conditional measurement under a quantum control implicitly collapses the control qubit, causing decoherence.
* **Classical Variable Declarations (`Cbool`, `Cint`)**: Classical registers cannot exist in a quantum superposition.

---

## 🛡️ Physical Data Type Access Modes (`const` vs `mutable`)

In accordance with quantum mechanics and substructural linear logic, Qute prevents conflicting accesses to the same physical data type within a single operation step. Every gate defines the **access mode** of its inputs:

* `const` (read-only): e.g. the `control` data type of a CNOT, or the `exponent` of `mod_exp`.
* `mutable` (in-place modified): e.g. the target register of CNOT or addition.

The `LinearTypeChecker` statically analyzes these modes at the **individual physical data type level**:

* Multiple concurrent `const` accesses are allowed in a single operation step.
* If a physical data type is accessed as `mutable`, **no other access** (`const` or `mutable`) to that same physical data type is allowed in the same step.

This guarantees absolute protection against cloning or write-conflict violations at compile-time:

```python
# ❌ Statically REJECTED by LinearTypeChecker (conflict: x[0] accessed as const AND mutable in same gate):
CNOT(control=x[0], target=x[0])

# ❌ Statically REJECTED (conflict: exponent and target registers overlap in QModExp):
y.mod_exp(base=3, exponent=y, modulus=8)
```
