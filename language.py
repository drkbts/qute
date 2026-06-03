"""
Language and AST node definitions for Qute.
"""

import inspect
import re
from typing import List, Union, Tuple, Optional

ALL = "all"


def derive_name() -> str:
    """Inspects the call stack to automatically derive a variable name.

    This function walks up the execution frames to find the caller context where a
    Qute AST variable (like Qbool or Qint) was assigned, and parses the source line
    using a regular expression to extract the variable's identifier.

    For example, for the line `my_qubit = Qbool()`, it will derive "my_qubit".

    Returns:
        str: The derived variable name string if found, or "unknown" if the name
             could not be parsed or the assignment frame wasn't resolved.
    """
    current = inspect.currentframe()
    frame = current.f_back if current is not None else None
    while frame:
        info = inspect.getframeinfo(frame)
        # Avoid matching lines within this helper or class __init__ functions
        if info.filename == __file__ or info.function in ["__init__", "__call__", "derive_name"]:
            frame = frame.f_back
            continue

        context = info.code_context
        if context:
            line = context[0].strip()
            # Match assignments like a = ... or a := ... or a: Qbool = ...
            match = re.search(r'\b([a-zA-Z_][a-zA-Z0-9_]*)\s*(?::\s*[^=]+)?\s*(?:=|\s*:=)', line)
            if match:
                return match.group(1)
        frame = frame.f_back
    return "unknown"



class ASTNode:
    """Base class for all Abstract Syntax Tree (AST) nodes in Qute."""
    pass


class QubitReference:
    """Represents a reference to a specific physical qubit.

    A qubit reference can represent either a standalone qubit variable (e.g., 'a')
    or a specific indexed qubit within a larger register (e.g., 'x[0]').

    Attributes:
        name (str): The identifier of the qubit or qubit register.
        bit_idx (Optional[int]): The 0-based index of the qubit inside the register,
            or None if the reference represents a single standalone qubit.
    """
    def __init__(self, name: str, bit_idx: Optional[int] = None):
        self.name = name
        self.bit_idx = bit_idx

    def __str__(self) -> str:
        if self.bit_idx is None:
            return self.name
        return f"{self.name}[{self.bit_idx}]"

    def __repr__(self) -> str:
        return self.__str__()


class Qbool(ASTNode, QubitReference):
    """A quantum boolean variable (representing a single qubit).

    Acts as both the AST declaration node in a program and a first-class qubit
    reference that can be passed to gates or control blocks.

    Args:
        name (Optional[Union[str, bool, int]]): The explicit name of the qubit, or a
            value to initialize it. If a string is provided, it is used as the name.
            If a boolean, integer, or "all" is passed as the first positional argument,
            it is treated as the `init` value instead, and the name is derived
            automatically from the assignment frame. If None, the name is derived.
        init (Union[bool, int, str]): The initial state of the qubit. Defaults to 0 (|0>).
            Can be 0, 1, False, True, or "all".
    """
    def __init__(self, name: Optional[Union[str, bool, int]] = None, init: Union[bool, int, str] = 0):
        if name is True or name is False or isinstance(name, int) or name == "all":
            init = name
            name = None
        ASTNode.__init__(self)
        final_name: str = name if isinstance(name, str) else derive_name()
        QubitReference.__init__(self, final_name, bit_idx=None)
        if init not in (False, True, 0, 1, "all"):
            raise ValueError(
                f"Invalid init value for Qbool: {init}. "
                "Must be one of 0, 1, False, True, or 'all'."
            )
        self.init = init

    def __repr__(self) -> str:
        if self.init != 0 and self.init is not False:
            return f"Qbool('{self.name}', init={repr(self.init)})"
        return f"Qbool('{self.name}')"


class QintBitRef(QubitReference):
    """Represents a reference to a specific bit index inside a multi-qubit Qint.

    Extends QubitReference to associate a single physical qubit with its parent Qint register.

    Args:
        parent (Union[str, 'Qint']): The parent register name or the Qint object itself.
        bit_idx (int): The 0-based index of the qubit inside the register.
    """
    def __init__(self, parent: Union[str, 'Qint'], bit_idx: int):
        parent_name = parent if isinstance(parent, str) else parent.name
        super().__init__(parent_name, bit_idx)
        self.parent = parent


class Qint(ASTNode):
    """A quantum integer variable (multi-qubit register).

    Acts as both the AST declaration node and a container for indexing/manipulating
    multiple qubits as a numeric register.
    """
    def __init__(self, name: Optional[Union[str, int]] = None, size: int = 1, init: Union[int, str] = 0):
        if isinstance(name, int) or name == "all":
            init = name
            name = None
        derived_name: str = name if isinstance(name, str) else derive_name()
        self.name: str = derived_name
        if not isinstance(size, int):
            raise TypeError("qint size must be an integer.")
        if size <= 0:
            raise ValueError("qint size must be greater than 0.")
        self.size = size
        if init != "all":
            if not isinstance(init, int) or isinstance(init, bool):
                raise TypeError(f"Qint init value must be an integer or 'all', got {type(init).__name__}.")
            if init < 0 or init >= (1 << size):
                raise ValueError(
                    f"Qint init value {init} is out of bounds for size {size} "
                    f"(must be between 0 and {(1 << size) - 1})."
                )
        self.init = init

    def __getitem__(self, idx: int) -> QintBitRef:
        """Enables standard indexing: x[0] -> QintBitRef (with static Python bounds check!)."""
        if not (0 <= idx < self.size):
            raise IndexError(
                f"Static bounds violation: Index {idx} is out of bounds for "
                f"qint<{self.size}> '{self.name}'."
            )
        return QintBitRef(self, idx)

    def __repr__(self) -> str:
        """Returns the canonical string representation of the Qint variable.

        Example:
            >>> x = Qint('reg', size=3, init=5)
            >>> repr(x)
            "Qint('reg', size=3, init=5)"
        """
        if self.init != 0:
            return f"Qint('{self.name}', size={self.size}, init={repr(self.init)})"
        return f"Qint('{self.name}', size={self.size})"

    def __add__(self, value: int) -> 'QIntAdd':
        """Enables standard addition syntax: x + 3 -> QIntAdd(x, 3) AST node."""
        if not isinstance(value, int):
            return NotImplemented
        return QIntAdd(self, value)

    def __mul__(self, value: int) -> 'QIntMul':
        """Enables standard multiplication syntax: x * 3 -> QIntMul(x, 3) AST node."""
        if not isinstance(value, int):
            return NotImplemented
        return QIntMul(self, value)

    def __truediv__(self, value: int) -> 'QIntDiv':
        """Enables standard division syntax: x / 3 -> QIntDiv(x, 3) AST node."""
        if not isinstance(value, int):
            return NotImplemented
        return QIntDiv(self, value)

    def __floordiv__(self, value: int) -> 'QIntDiv':
        """Enables standard floor division syntax: x // 3 -> QIntDiv(x, 3) AST node."""
        if not isinstance(value, int):
            return NotImplemented
        return QIntDiv(self, value)

    def __mod__(self, value: int) -> 'QIntMod':
        """Enables standard modulo syntax: x % 3 -> QIntMod(x, 3) AST node."""
        if not isinstance(value, int):
            return NotImplemented
        return QIntMod(self, value)

    def mod_exp(self, base: int, exponent: 'Qint', modulus: int) -> 'QModExp':
        """Enables high-level modular exponentiation: y.mod_exp(base=7, exponent=x, modulus=15)."""
        return QModExp(self, exponent, base, modulus)


class ClassicalVariable(ASTNode):
    """Base class for all classical variables used to store measurement results."""
    def __init__(self, name: Optional[str] = None):
        self.name: str = name or derive_name()

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}('{self.name}')"


class Cbool(ClassicalVariable):
    """A classical boolean variable to store single-qubit measurement outcomes."""
    pass


class Cint(ClassicalVariable):
    """A classical integer variable to store multi-qubit register measurement outcomes."""
    pass


class QIntAllocationHelper:
    """Helper class to allocate a Qint with a predetermined register size.

    Enables syntax like `QInt[3]('x')` by capturing the size in the subscription
    phase and allocating the Qint in the call phase.
    """
    def __init__(self, size: int):
        self.size = size

    def __call__(self, name: Optional[Union[str, int]] = None, init: Union[int, str] = 0) -> Qint:
        if isinstance(name, int) or name == "all":
            init = name
            name = None
        return Qint(name=name, size=self.size, init=init)


class QInt:
    """Factory for creating Qint instances with a clean subscript notation.

    Enables the syntax `QInt[N](name, init)` which resolves to `Qint(name, size=N, init=init)`.
    """
    def __class_getitem__(cls, size: int):
        if not isinstance(size, int):
            raise TypeError("Qubit register size must be an integer.")
        if size <= 0:
            raise ValueError("Qubit register size must be greater than 0.")
        return QIntAllocationHelper(size)


# =====================================================================
# Refactored AST Gate Nodes
# =====================================================================

class Gate(ASTNode):
    """Base class for all quantum gate operations."""
    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        else:
            return [((self.target.name, i), "mutable") for i in range(self.target.size)]


class Hadamard(Gate):
    """Hadamard Gate (H) for putting qubits into superposition.

    Can be applied to a single qubit (QubitReference) or broadcast to all qubits in a Qint.
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"Hadamard target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask



    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"Hadamard({target_str}, mask={bin(self.mask)})"
        return f"Hadamard({target_str})"


class XGate(Gate):
    """Pauli-X Gate (Quantum NOT / bit-flip).

    Applies a bit-flip to the target qubit(s).
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"XGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask



    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"XGate({target_str}, mask={bin(self.mask)})"
        return f"XGate({target_str})"


class Negate(XGate):
    """Quantum negation gate (alias/wrapper for XGate/Pauli-X)."""
    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"Negate({target_str}, mask={bin(self.mask)})"
        return f"Negate({target_str})"


class YGate(Gate):
    """Pauli-Y Gate.

    Performs a rotation around the Y-axis of the Bloch sphere by pi radians.
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"YGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask



    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"YGate({target_str}, mask={bin(self.mask)})"
        return f"YGate({target_str})"


class ZGate(Gate):
    """Pauli-Z Gate (phase-flip).

    Flips the phase of the |1> state of target qubit(s).
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"ZGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask



    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"ZGate({target_str}, mask={bin(self.mask)})"
        return f"ZGate({target_str})"


class PhaseGate(Gate):
    """Phase Shift Gate (P(phi)).

    Applies a phase shift of `phi` radians to the |1> state of target qubit(s).
    """
    def __init__(self, target: Union[QubitReference, Qint], phi: float, mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"PhaseGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.phi = float(phi)
        self.mask = mask



    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"PhaseGate({target_str}, phi={self.phi}, mask={bin(self.mask)})"
        return f"PhaseGate({target_str}, phi={self.phi})"


class SwapGate(Gate):
    """Swap Gate (SWAP).

    Swaps the states of two qubits or two registers.
    """
    def __init__(self, q1: Union[QubitReference, Qint], q2: Union[QubitReference, Qint]):
        if not isinstance(q1, (QubitReference, Qint)):
            raise TypeError(f"SwapGate q1 must be a QubitReference or Qint, got {type(q1)}.")
        if not isinstance(q2, (QubitReference, Qint)):
            raise TypeError(f"SwapGate q2 must be a QubitReference or Qint, got {type(q2)}.")
        self.q1 = q1
        self.q2 = q2

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        modes = []
        if isinstance(self.q1, QubitReference):
            modes.append(((self.q1.name, self.q1.bit_idx), "mutable"))
        else:
            modes.extend([((self.q1.name, i), "mutable") for i in range(self.q1.size)])

        if isinstance(self.q2, QubitReference):
            modes.append(((self.q2.name, self.q2.bit_idx), "mutable"))
        else:
            modes.extend([((self.q2.name, i), "mutable") for i in range(self.q2.size)])
        return modes

    def __repr__(self) -> str:
        q1_str = self.q1.name if isinstance(self.q1, Qint) else str(self.q1)
        q2_str = self.q2.name if isinstance(self.q2, Qint) else str(self.q2)
        return f"SwapGate({q1_str}, {q2_str})"



class Scope(ASTNode):
    """An implicit uncompute scope.

    Encapsulates a block of operations. Qute's compiler passes analyze this scope
    to identify local scratch/ancilla allocations and automatically insert
    corresponding uncomputation steps at the scope boundary.
    """
    def __init__(self, body: List[ASTNode]):
        if not isinstance(body, list):
            raise TypeError("Scope body must be a list of ASTNode operations.")
        self.body = body

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return []

    def __repr__(self) -> str:
        body_str = ", ".join(map(repr, self.body))
        return f"scope([{body_str}])"


def scope(body: List[ASTNode]) -> Scope:
    """Helper function to construct Scope AST nodes in a clean DSL style."""
    return Scope(body)


class For(ASTNode):
    """A classically-controlled loop (forq).

    Evaluates its body block for each value of the classical iterable, unrolling
    the body operations at program construction time.
    """
    def __init__(self, iterable, body_callable):
        self.iterable = list(iterable)
        self.body_callable = body_callable
        # Unroll the body operations at construction time!
        self.body: List[ASTNode] = []
        for val in self.iterable:
            res = body_callable(val)
            if not isinstance(res, list):
                raise TypeError("forq body callable must return a list of ASTNode operations.")
            self.body.extend(res)

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return []

    def __repr__(self) -> str:
        body_str = ", ".join(map(repr, self.body))
        return f"forq([{body_str}])"


def forq(iterable, body_callable) -> For:
    """Helper function to construct For AST nodes in a clean DSL style."""
    return For(iterable, body_callable)


class Ifq(ASTNode):
    """A quantum-controlled IF-THEN-ELSE statement (ifq).

    Executes the `then_body` when the quantum control qubit is in the |1> state,
    and optionally executes the `else_body` when the control qubit is in the |0> state.
    """
    def __init__(self, cond: QubitReference, then_body: Union[List[ASTNode], Scope], else_body: Optional[Union[List[ASTNode], Scope]] = None):
        if not isinstance(cond, QubitReference):
            raise TypeError(f"ifq condition must be a QubitReference, got {type(cond)}.")

        self.cond = cond
        self.then_body = then_body if isinstance(then_body, Scope) else Scope(then_body)
        if else_body is not None:
            self.else_body = else_body if isinstance(else_body, Scope) else Scope(else_body)
        else:
            self.else_body = Scope([])

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return [((self.cond.name, self.cond.bit_idx), "const")]

    def __repr__(self) -> str:
        then_str = ", ".join(map(repr, self.then_body.body))
        if self.else_body and self.else_body.body:
            else_str = ", ".join(map(repr, self.else_body.body))
            return f"ifq({self.cond}, then_body=[{then_str}], else_body=[{else_str}])"
        return f"ifq({self.cond}, [{then_str}])"


def ifq(cond: QubitReference, then_body: Union[List[ASTNode], Scope], else_body: Optional[Union[List[ASTNode], Scope]] = None) -> Ifq:
    """Helper function to construct Ifq AST nodes in a clean DSL style."""
    return Ifq(cond, then_body, else_body)


class CNOT(Gate):
    """
    Controlled-NOT Gate (Entanglement).

    This gate acts on a control qubit and a target qubit.
    If the control qubit is in state |1>, it performs a NOT operation on the
    target qubit, which swaps the standard basis states:
      e_0 = |0>  <--->  e_1 = |1>
    """
    def __init__(self, control: QubitReference, target: QubitReference):
        if not isinstance(control, QubitReference):
            raise TypeError(f"CNOT control must be a QubitReference, got {type(control)}.")
        if not isinstance(target, QubitReference):
            raise TypeError(f"CNOT target must be a QubitReference, got {type(target)}.")
        self.control = control
        self.target = target

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return [((self.control.name, self.control.bit_idx), "const"),
                ((self.target.name, self.target.bit_idx), "mutable")]

    def __repr__(self) -> str:
        return f"CNOT(ctrl={self.control}, tgt={self.target})"


class QIntArithmeticOp(ASTNode):
    """Base class for high-level in-place arithmetic operations on Qint registers.

    Note on Compile-Time vs Runtime Boundaries:
        Just like variable initial states (`init`), the operand `value` of an
        arithmetic operation must be statically defined and known at AST
        construction (compile) time.

        Dynamically computing values based on the runtime state of other quantum
        variables is not supported directly via operand parameters. Instead,
        such dynamic operations must be modeled using quantum gates and control
        constructs (e.g., conditional gates or controlled arithmetic).
    """
    operator_symbol = ""

    def __init__(self, target: Qint, value: int):
        ASTNode.__init__(self)
        if not isinstance(target, Qint):
            raise TypeError(f"{self.__class__.__name__} target must be a Qint register, got {type(target)}.")
        self.target = target
        self.value = value

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        return f"{self.target.name} {self.operator_symbol}= {self.value}"


class QIntAdd(QIntArithmeticOp):
    """High-level in-place modular arithmetic operation.

    Performs the state transformation: |x> -> |(x + value) mod 2^size> on a register.
    """
    operator_symbol = "+"


class QIntMul(QIntArithmeticOp):
    """High-level in-place modular multiplication operation.

    Performs the state transformation: |x> -> |(x * value) mod 2^size> on a register.
    """
    operator_symbol = "*"


class QIntDiv(QIntArithmeticOp):
    """High-level in-place modular division operation.

    Performs the state transformation: |x> -> |(x // value) mod 2^size> on a register.
    Note: Division is non-unitary and cannot be mathematically inverted.
    """
    operator_symbol = "//"

    def __init__(self, target: Qint, value: int):
        super().__init__(target, value)
        if value == 0:
            raise ValueError("Division by zero.")


class QIntMod(QIntArithmeticOp):
    """High-level in-place modulo operation.

    Performs the state transformation: |x> -> |(x % value) mod 2^size> on a register.
    Note: Modulo is non-unitary and cannot be mathematically inverted.
    """
    operator_symbol = "%"

    def __init__(self, target: Qint, value: int):
        super().__init__(target, value)
        if value == 0:
            raise ValueError("Modulo by zero.")


class Measure(ASTNode):
    """A measurement operation that collapses the quantum state.

    Destructively measures the target quantum variable and stores the classical
    result in the destination classical variable.

    Behavior and Linear Safety Rules:
        1. State Collapse:
           The target quantum variable's state collapses to a classical state
           (|0> or |1>) according to its probability amplitude.
        2. Deallocation & Use-After-Free:
           Once measured, the target variable is deallocated from the active quantum
           registers. The `LinearTypeChecker` enforces that no subsequent quantum
           gates or operations can be applied to it (triggers a use-after-free error).

           Note on Compiler Architecture: This use-after-free safety check is performed
           statically by `LinearTypeChecker` during the validation pass. The
           `QuantumSimulator` assumes the program is statically validated; bypassing
           the type checker and executing invalid code directly on the simulator
           will result in undefined behavior (e.g. referencing recycled qubit registers).
        3. Continued Quantum Computation:
           Quantum computation can continue on any other remaining active (unmeasured)
           quantum registers in the program.
        4. Classical Feed-Forward:
           The classical destination variable (`dest_var`) can be used in subsequent
           classical control flow to decide future quantum operations.
    """
    def __init__(self, target: Union[Qbool, Qint], dest_var: ClassicalVariable):
        if not isinstance(target, (Qbool, Qint)):
            raise TypeError(f"Measure target must be a Qbool or Qint, got {type(target)}.")
        if not isinstance(dest_var, ClassicalVariable):
            raise TypeError(f"Measure destination must be a ClassicalVariable, got {type(dest_var)}.")
        self.target = target
        self.dest_var = dest_var

    def __repr__(self) -> str:
        if getattr(self.target, "bit_idx", None) is not None:
            tgt_str = f"{self.target.name}[{self.target.bit_idx}]"
        else:
            tgt_str = self.target.name
        return f"Measure({self.dest_var.name} <- {tgt_str})"


class QFT(Gate):
    """Quantum Fourier Transform (QFT) applied to a full Qint register."""
    def __init__(self, target: Qint):
        if not isinstance(target, Qint):
            raise TypeError(f"QFT target must be a Qint register, got {type(target)}.")
        self.target = target



    def __repr__(self) -> str:
        return f"QFT({self.target.name})"


class QFTInverse(Gate):
    """Inverse Quantum Fourier Transform (QFTInverse) applied to a full Qint register."""
    def __init__(self, target: Qint):
        if not isinstance(target, Qint):
            raise TypeError(f"QFTInverse target must be a Qint register, got {type(target)}.")
        self.target = target



    def __repr__(self) -> str:
        return f"QFTInverse({self.target.name})"


class QModExp(ASTNode):
    """Quantum Modular Exponentiation operation.

    Performs the state transformation: |x>|y> -> |x>|(y * base^x) mod modulus>
    where |x> is the exponent register and |y> is the target register.
    """
    def __init__(self, target: Qint, exponent: Qint, base: int, modulus: int):
        if not isinstance(target, Qint):
            raise TypeError(f"QModExp target must be a Qint register, got {type(target)}.")
        if not isinstance(exponent, Qint):
            raise TypeError(f"QModExp exponent must be a Qint register, got {type(exponent)}.")
        if not isinstance(base, int) or base <= 0:
            raise ValueError("QModExp base must be a positive integer.")
        if not isinstance(modulus, int) or modulus <= 0:
            raise ValueError("QModExp modulus must be a positive integer.")
        self.target = target
        self.exponent = exponent
        self.base = base
        self.modulus = modulus

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        modes = []
        for i in range(self.exponent.size):
            modes.append(((self.exponent.name, i), "const"))
        for i in range(self.target.size):
            modes.append(((self.target.name, i), "mutable"))
        return modes

    def __repr__(self) -> str:
        return f"{self.target.name}.mod_exp(base={self.base}, exponent={self.exponent.name}, modulus={self.modulus})"


class Uncompute(Scope):
    """A Silq-style automatic uncomputation block.

    Encapsulates a sequence of operations. The compiler will automatically generate
    and append their mathematical inverses in reverse order, allowing temporary/ancilla
    variables declared inside the block to be safely deallocated and recycled.
    """
    def __repr__(self) -> str:
        return "Uncompute([\n  " + ",\n  ".join(map(repr, self.body)) + "\n])"


class Program(ASTNode):
    """A complete Qute program.

    Represents the top-level AST node containing the sequence of declarations,
    quantum gates, arithmetic operations, control blocks, and measurements.
    """
    def __init__(self, body: List[ASTNode]):
        self.body = body

    def __repr__(self) -> str:
        return "Program([\n  " + ",\n  ".join(map(repr, self.body)) + "\n])"


if __name__ == "__main__":
    print("=" * 70)
    print("Qute Language AST Structure Demonstration")
    print("=" * 70)

    # 1. Variable Declarations
    print("\n1. Quantum and Classical Variable Declarations:")
    # Using explicit names for AST demo printouts
    q_bool = Qbool("q_bool")
    q_reg = QInt[3]("q_reg", init=5)
    c_bool = Cbool("c_bool")
    c_int = Cint("c_int")
    
    print(f"  {q_bool!r}")
    print(f"  {q_reg!r}")
    print(f"  {c_bool!r}")
    print(f"  {c_int!r}")

    # 2. Gate Operations
    print("\n2. Quantum Gate Node Representations:")
    h_gate = Hadamard(q_bool)
    h_mask = Hadamard(q_reg, mask=0b011)
    x_gate = XGate(q_reg)
    y_gate = YGate(q_bool)
    z_gate = ZGate(q_bool)
    p_gate = PhaseGate(q_bool, phi=1.57)
    cnot_gate = CNOT(q_reg[0], q_bool)
    swap_gate = SwapGate(q_reg[0], q_reg[1])

    print(f"  Hadamard on single qubit: {h_gate}")
    print(f"  Hadamard on register with mask: {h_mask}")
    print(f"  XGate on register: {x_gate}")
    print(f"  YGate: {y_gate}")
    print(f"  ZGate: {z_gate}")
    print(f"  PhaseGate: {p_gate}")
    print(f"  CNOT: {cnot_gate}")
    print(f"  SwapGate: {swap_gate}")

    # 3. Arithmetic Operations
    print("\n3. High-Level Modular Arithmetic on Qint registers:")
    add_op = q_reg + 3
    mul_op = q_reg * 5
    div_op = q_reg // 2
    mod_op = q_reg % 3
    mod_exp_op = q_reg.mod_exp(base=7, exponent=q_reg, modulus=15)

    print(f"  Addition: {add_op}")
    print(f"  Multiplication: {mul_op}")
    print(f"  Floor Division: {div_op}")
    print(f"  Modulo: {mod_op}")
    print(f"  Modular Exponentiation: {mod_exp_op}")

    # 4. Control Blocks and Scopes
    print("\n4. Control Flow and Substructural Scopes:")
    if_node = ifq(q_bool, then_body=[XGate(q_reg)], else_body=[Hadamard(q_reg)])
    uncompute_node = Uncompute([
        temp := Qbool("temp"),
        Hadamard(temp),
        CNOT(temp, q_bool)
    ])
    scope_node = scope([
        scr := Qbool("scr"),
        Hadamard(scr)
    ])
    loop_node = forq(range(2), lambda i: [
        Hadamard(q_reg[i])
    ])

    print(f"  Ifq (quantum condition): {if_node}")
    print(f"  Uncompute: {uncompute_node}")
    print(f"  Scope: {scope_node}")
    print(f"  For Loop (classical-controlled): {loop_node}")

    # 5. Full Program Construction
    print("\n5. Constructing a complete Qute Program AST:")
    program = Program([
        q_bool,
        q_reg,
        c_bool,
        c_int,
        Hadamard(q_bool),
        CNOT(q_bool, q_reg[0]),
        q_reg + 2,
        Measure(q_bool, c_bool),
        Measure(q_reg, c_int)
    ])
    print(program)
    print("=" * 70)
