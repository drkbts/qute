# Qute Language Reference Manual

Welcome to the official language reference manual for **Qute**, a pythonesque, statically checked, register-level quantum programming language. Qute is designed around a **no-qubit/no-gate philosophy**, separating high-level logical algorithms from physical qubits and gate details.

This document serves as the formal specification for standalone Qute files (`.qute`).

---

## 🎨 1. Core Principles

Qute enforces absolute physical safety through a unique design:

1. **Pythonic Indentation**: Colons and indent levels define implicit scopes.
2. **Implicit Uncomputation**: Every indented scope is structurally an uncompute boundary. Qute automatically identifies and reverses operations on local temporary variables, preserving only crossing entanglements.
3. **Linear Type System**: Statically prevents double-use or copying of active quantum variables (adhering to the *No-Cloning Theorem*).
4. **Liveness Verification**: Ensures that all allocated quantum registers are measured before program termination, preventing quantum state leaks.

---

## 🔍 2. Lexical Structure

### A. Comments

Comments start with a hash character (`#`) and continue to the end of the line:

```qute
# This is a full-line comment
x: qbool  # This is a trailing comment
```

### B. Identifiers

Identifiers name variables and methods. They start with an alphabetical character or underscore (`_`), followed by any alphanumeric characters or underscores:

```qute
ctrl, target, temp_1, _secret
```

### C. Indentation & Newlines

Indentation level is determined by the number of leading spaces or tabs.

* **NEWLINE** terminates a statement.
* **INDENT** starts a nested scope (e.g. inside `ifq` or methods).
* **DEDENT** closes a scope.
* Empty lines or comment-only lines are ignored.

---

## 💎 3. Type System

Qute divides data types into two distinct domains:

| Type | Domain | Size | Default Value | Description |
| :--- | :--- | :--- | :--- | :--- |
| `qbool` | Quantum | 1 qubit | $\vert0\rangle$ | Single qubit quantum boolean |
| `qint<N>` | Quantum | $N$ qubits | $\vert0\rangle$ | Multi-qubit quantum integer register |
| `cbool` | Classical | 1 bit | `False` | Classical destination boolean |
| `cint` | Classical | Word | `0` | Classical destination integer |

---

## 🛠️ 4. Declarations & Initializers

Variables must be declared before use. Quantum registers can be initialized directly using `=` at allocation.

### A. Classical Declarations

Declared without initializers. Used only to store final measurement outcomes:

```qute
res_c: cbool
res_val: cint
```

### B. Quantum Declarations

* **Default Initialization (State $\vert0\rangle$):**

  ```qute
  b: qbool
  x: qint<4>
  ```

* **Classical Value Initialization:** Prepares a specific basis state using automatic $X$ gate sequences:

  ```qute
  b: qbool = true        # Prepares state |1>
  x: qint<3> = 5          # Prepares state |5> (101 in binary)
  ```

* **Uniform Superposition Initialization:** Prepares a uniform superposition using Walsh-Hadamard transforms:

  ```qute
  b: qbool = all          # Prepares state (|0> + |1>)/sqrt(2)
  x: qint<3> = all        # Prepares uniform superposition of states |0> ... |7>
  ```

---

## 🎛️ 5. Operators & Instructions

### A. Quantum Negation (`!`)

The prefix operator `!` maps directly to the quantum NOT (Pauli-X) operation on a `qbool` or specific bit reference in a `qint`:

```qute
!b                      # Applies X gate to qbool 'b'
!x[0]                   # Applies X gate to bit 0 of register 'x'
```

### B. In-place Arithmetic (`+=`, `-=`)

High-level, in-place modular additions and subtractions are supported on `qint` registers:

```qute
x += 3                  # |x> -> |(x + 3) mod 2^size>
x -= 1                  # |x> -> |(x - 1) mod 2^size>
```

### C. Measurement Arrow (`<-`)

Quantum states are collapsed and sampled using the measurement arrow operator. The destination must be a classical variable, and the source must be a quantum variable or bit reference:

```qute
res_c <- b              # Measures 'b' into classical 'res_c'
res_val <- x            # Measures register 'x' into classical 'res_val'
```

---

## 🚪 6. Quantum Conditionals (`ifq` / `else`)

Conditional branches are structured using colons and indentation. Both branches are structural **implicit uncompute scopes**:

```qute
ifq ctrl:
    # Any quantum variables declared here are local to this branch scope
    temp: qbool = all
    ifq temp:
        !target
    # Qute automatically appends operations to uncompute 'temp' and recycles it!
```

---

## 💡 7. Object-Oriented Methods & Introspection

Qute supports calling method-like quantum routines using dot-notation. Within class method definitions, the **`self`** parameter is exposed.

### A. Compile-Time Introspection

Methods query physical properties dynamically without hard-coded sizes:

* `self.size`: Queries the size (number of qubits) of the active caller register.
* `exponent.size`: Queries the size of an argument register.

### B. Generic Scratch Allocation

Introspection is used to dynamically allocate size-matching temporary registers:

```qute
# Sized automatically to match 'self' at compile-time!
scratch: qint<self.size>
```

---

## 📚 8. Standard Library Reference

The Qute standard library provides several core built-in operations:

### A. `QFT` & `QFTInverse`

Applies the Quantum Fourier Transform or its inverse to a full register:

```qute
QFT(x)                  # Applies QFT to 'x'
QFTInverse(x)           # Applies inverse QFT to 'x'
```

### B. `mod_exp`

Performs generic, size-independent modular exponentiation:

```qute
# Syntax: target.mod_exp(base, exponent, modulus)
# Performs: target = (target * base^exponent) mod modulus
y.mod_exp(base=7, exponent=x, modulus=15)
```

---

## 🚀 9. Executing Standalone Code

Standalone programs are compiled and simulated using the `compiler_cli.py` script:

```bash
python3 compiler_cli.py [path/to/file.qute]
```

### Example: Bell State Creator (`bell_state.qute`)

```qute
# Allocate registers
ctrl: qbool = all
target: qbool

# Classical result registers
res_c: cbool
res_t: cbool

# Controlled NOT via ifq
ifq ctrl:
    !target

# Measure
res_c <- ctrl
res_t <- target
```
