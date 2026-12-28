"""Qute Language and AST Definitions.

This module defines the Abstract Syntax Tree (AST) nodes, variables, quantum gates,
control flow blocks, and arithmetic operations that comprise the Qute quantum
programming language DSL. These AST constructs are processed by the compiler passes,
statically validated by the linear type checker, and executed by the quantum simulator.

Author: Qute Developer Team
License: MIT License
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
    """Base class for all Abstract Syntax Tree (AST) nodes in Qute.

    All constructs in a Qute program (variables, gates, arithmetic operations,
    control blocks, etc.) inherit from this base class to represent a node
    in the program's Abstract Syntax Tree.
    """
    pass


class QubitReference:
    """Represents a reference to a specific physical qubit.

    A qubit reference can represent either a standalone qubit variable (e.g., 'a')
    or a specific indexed qubit within a larger register (e.g., 'x[0]').
    """
    def __init__(self, name: str, bit_idx: Optional[int] = None):
        """Initializes a new qubit reference.

        Args:
            name (str): The identifier of the qubit or qubit register.
            bit_idx (Optional[int]): The 0-based index of the qubit inside the register,
                or None if the reference represents a single standalone qubit. Defaults to None.
        """
        self.name = name
        self.bit_idx = bit_idx

    def __str__(self) -> str:
        """Returns a string representation of the qubit reference.

        Returns:
            str: The qubit reference formatted as 'name' or 'name[bit_idx]'.
        """
        if self.bit_idx is None:
            return self.name
        return f"{self.name}[{self.bit_idx}]"

    def __repr__(self) -> str:
        """Returns a representation string of the qubit reference.

        Returns:
            str: The string representation of the qubit reference.
        """
        return self.__str__()


class Qbool(ASTNode, QubitReference):
    """A quantum boolean variable representing a single qubit.

    Acts as both the AST declaration node in a program and a first-class qubit
    reference that can be passed to gates or control blocks.
    """
    def __init__(self, name: Optional[Union[str, bool, int]] = None, init: Union[bool, int, str] = 0):
        """Initializes a new Qbool (quantum boolean) variable.

        If the first argument `name` is a boolean, integer, or the string "all", it is
        treated as the initial value (`init`) and the variable's name is derived
        automatically from the caller's assignment context frame.

        Args:
            name (Optional[Union[str, bool, int]]): The explicit name of the qubit, or a
                value to initialize it. Defaults to None.
            init (Union[bool, int, str]): The initial state of the qubit. Defaults to 0 (|0>).
                Must be one of 0, 1, False, True, or "all".

        Raises:
            ValueError: If the initial value is not one of 0, 1, False, True, or 'all'.
        """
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
        """Returns the canonical string representation of the Qbool variable.

        Returns:
            str: String representation showing name and non-default init value.
        """
        if self.init != 0 and self.init is not False:
            return f"Qbool('{self.name}', init={repr(self.init)})"
        return f"Qbool('{self.name}')"


class QintBitRef(QubitReference):
    """Represents a reference to a specific bit index inside a multi-qubit Qint.

    Extends QubitReference to associate a single physical qubit with its parent
    Qint register.
    """
    def __init__(self, parent: Union[str, 'Qint'], bit_idx: int):
        """Initializes a qubit reference pointing to a specific index in a Qint register.

        Args:
            parent (Union[str, Qint]): The parent register name or the Qint object itself.
            bit_idx (int): The 0-based index of the qubit inside the register.
        """
        parent_name = parent if isinstance(parent, str) else parent.name
        super().__init__(parent_name, bit_idx)
        self.parent = parent


class Qint(ASTNode):
    """A quantum integer variable representing a multi-qubit register.

    Acts as both the AST declaration node and a container for indexing/manipulating
    multiple qubits as a numeric register.
    """
    def __init__(self, name: Optional[Union[str, int]] = None, size: int = 1, init: Union[int, str] = 0):
        """Initializes a new Qint (quantum integer) register.

        If `name` is an integer or the string "all", it is treated as the initial state
        `init` and the name is automatically derived from the assignment context.

        Args:
            name (Optional[Union[str, int]]): The explicit name of the register, or a
                value to initialize it. Defaults to None.
            size (int): The number of qubits in this register. Defaults to 1.
            init (Union[int, str]): The initial state value. Can be a non-negative integer
                representing the binary state, or "all" to represent a uniform superposition
                of all states. Defaults to 0.

        Raises:
            TypeError: If size is not an integer, or init is not an integer or 'all'.
            ValueError: If size is less than or equal to 0, or if init is out of bounds
                for the given register size.
        """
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
        """Indexes into the quantum integer register to retrieve a single qubit reference.

        Args:
            idx (int): The 0-based index of the qubit inside the register.

        Returns:
            QintBitRef: A qubit reference pointing to the specified index.

        Raises:
            IndexError: If the index is out of bounds for the register's size.
        """
        if not (0 <= idx < self.size):
            raise IndexError(
                f"Static bounds violation: Index {idx} is out of bounds for "
                f"qint<{self.size}> '{self.name}'."
            )
        return QintBitRef(self, idx)

    def __repr__(self) -> str:
        """Returns the canonical string representation of the Qint variable.

        Returns:
            str: String representation of the Qint showing name, size, and init value.
        """
        if self.init != 0:
            return f"Qint('{self.name}', size={self.size}, init={repr(self.init)})"
        return f"Qint('{self.name}', size={self.size})"

    def __add__(self, value: int) -> 'QIntAdd':
        """Enables standard addition syntax.

        Args:
            value (int): The integer operand to add.

        Returns:
            QIntAdd: An AST node representing the addition operation.
        """
        if not isinstance(value, int):
            return NotImplemented
        return QIntAdd(self, value)

    def __mul__(self, value: int) -> 'QIntMul':
        """Enables standard multiplication syntax.

        Args:
            value (int): The integer operand to multiply by.

        Returns:
            QIntMul: An AST node representing the multiplication operation.
        """
        if not isinstance(value, int):
            return NotImplemented
        return QIntMul(self, value)

    def __truediv__(self, value: int) -> 'QIntDiv':
        """Enables standard division syntax.

        Args:
            value (int): The integer divisor operand.

        Returns:
            QIntDiv: An AST node representing the division operation.
        """
        if not isinstance(value, int):
            return NotImplemented
        return QIntDiv(self, value)

    def __floordiv__(self, value: int) -> 'QIntDiv':
        """Enables standard floor division syntax.

        Args:
            value (int): The integer divisor operand.

        Returns:
            QIntDiv: An AST node representing the floor division operation.
        """
        if not isinstance(value, int):
            return NotImplemented
        return QIntDiv(self, value)

    def __mod__(self, value: int) -> 'QIntMod':
        """Enables standard modulo syntax.

        Args:
            value (int): The integer modulus operand.

        Returns:
            QIntMod: An AST node representing the modulo operation.
        """
        if not isinstance(value, int):
            return NotImplemented
        return QIntMod(self, value)

    def mod_exp(self, base: int, exponent: 'Qint', modulus: int) -> 'QModExp':
        """Enables modular exponentiation syntax.

        Args:
            base (int): The base of the exponentiation.
            exponent (Qint): The quantum integer register representing the exponent.
            modulus (int): The modulus value.

        Returns:
            QModExp: An AST node representing the modular exponentiation operation.
        """
        return QModExp(self, exponent, base, modulus)


class ClassicalVariable(ASTNode):
    """Base class for all classical variables used to store measurement results."""
    def __init__(self, name: Optional[str] = None):
        """Initializes a new classical variable.

        Args:
            name (Optional[str]): The explicit name of the variable. If None,
                the name is derived automatically from the assignment context. Defaults to None.
        """
        self.name: str = name or derive_name()

    def __repr__(self) -> str:
        """Returns the canonical string representation of the classical variable.

        Returns:
            str: String representation of the classical variable.
        """
        return f"{self.__class__.__name__}('{self.name}')"


class Cbool(ClassicalVariable):
    """A classical boolean variable to store single-qubit measurement outcomes.

    Extends ClassicalVariable to represent a single classical bit resulting from the
    measurement of a Qbool.
    """
    pass


class Cint(ClassicalVariable):
    """A classical integer variable to store multi-qubit register measurement outcomes.

    Extends ClassicalVariable to represent a multi-bit classical integer resulting from the
    measurement of a Qint.
    """
    pass


class QIntAllocationHelper:
    """Helper class to allocate a Qint with a predetermined register size.

    Enables subscription-based declaration syntax like `QInt[3]('x')` by capturing the
    register size in the subscription phase and allocating the Qint during instantiation.
    """
    def __init__(self, size: int):
        """Initializes the allocation helper with a target register size.

        Args:
            size (int): The number of qubits to allocate in the register.
        """
        self.size = size

    def __call__(self, name: Optional[Union[str, int]] = None, init: Union[int, str] = 0) -> Qint:
        """Creates a Qint instance with the pre-configured register size.

        Args:
            name (Optional[Union[str, int]]): The explicit name of the register, or a
                value to initialize it. Defaults to None.
            init (Union[int, str]): The initial state value. Defaults to 0.

        Returns:
            Qint: The allocated quantum integer register.
        """
        if isinstance(name, int) or name == "all":
            init = name
            name = None
        return Qint(name=name, size=self.size, init=init)


class QInt:
    """Factory for creating Qint instances with a clean subscript notation.

    Enables the syntax `QInt[N](name, init)` which resolves to `Qint(name, size=N, init=init)`.
    """
    def __class_getitem__(cls, size: int):
        """Retrieves a QIntAllocationHelper instance for the specified register size.

        Args:
            size (int): The size of the register.

        Returns:
            QIntAllocationHelper: A helper object to construct the Qint variable.

        Raises:
            TypeError: If size is not an integer.
            ValueError: If size is less than or equal to 0.
        """
        if not isinstance(size, int):
            raise TypeError("Qubit register size must be an integer.")
        if size <= 0:
            raise ValueError("Qubit register size must be greater than 0.")
        return QIntAllocationHelper(size)


# =====================================================================
# Refactored AST Gate Nodes
# =====================================================================

class Gate(ASTNode):
    """Base class for all quantum gate operations.

    Represents a quantum gate acting on one or more quantum registers/qubits.
    Provides standard method definitions for identifying access modes to qubits.
    """
    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        """Determines the qubit variables accessed by this gate and their mutability modes.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: A list of tuples mapping each qubit reference
                (identifier name and bit index) to its access mode (all target qubits are marked 'mutable').
        """
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        mask = getattr(self, "mask", None)
        if mask is not None and isinstance(mask, int) and mask >= 0:
            return [
                ((self.target.name, i), "mutable")
                for i in range(self.target.size)
                if (mask >> i) & 1
            ]
        return [((self.target.name, i), "mutable") for i in range(self.target.size)]


class Hadamard(Gate):
    """Hadamard Gate (H) for putting qubits into superposition.

    Acts on a qubit or a register to create superposition states. If applied to a Qint,
    the gate can be selectively broadcast to a subset of qubits using a bitmask.
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        """Initializes a Hadamard Gate node.

        Args:
            target (Union[QubitReference, Qint]): The target qubit or quantum integer register.
            mask (Optional[int]): A bitmask indicating which specific qubits in the target
                register to apply the gate to. Defaults to None (apply to all).

        Raises:
            TypeError: If the target is not a QubitReference or a Qint.
        """
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"Hadamard target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def __repr__(self) -> str:
        """Returns a string representation of the Hadamard gate.

        Returns:
            str: Representation string showing target and mask (if any).
        """
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"Hadamard({target_str}, mask={bin(self.mask)})"
        return f"Hadamard({target_str})"


class XGate(Gate):
    """Pauli-X Gate representing a quantum NOT (bit-flip) operation.

    Applies a bit-flip to the target qubit(s). If applied to a Qint, the gate can be
    selectively applied to a subset of qubits using a bitmask.
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        """Initializes an X Gate node.

        Args:
            target (Union[QubitReference, Qint]): The target qubit or quantum integer register.
            mask (Optional[int]): A bitmask indicating which specific qubits in the target
                register to apply the gate to. Defaults to None (apply to all).

        Raises:
            TypeError: If the target is not a QubitReference or a Qint.
        """
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"XGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def __repr__(self) -> str:
        """Returns a string representation of the XGate.

        Returns:
            str: Representation string showing target and mask (if any).
        """
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"XGate({target_str}, mask={bin(self.mask)})"
        return f"XGate({target_str})"


class Negate(XGate):
    """Quantum negation gate representing an alias/wrapper for XGate/Pauli-X."""
    def __repr__(self) -> str:
        """Returns a string representation of the Negate gate.

        Returns:
            str: Representation string showing target and mask (if any).
        """
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"Negate({target_str}, mask={bin(self.mask)})"
        return f"Negate({target_str})"


class YGate(Gate):
    """Pauli-Y Gate representing a rotation around the Bloch sphere Y-axis.

    Performs a rotation around the Y-axis of the Bloch sphere by pi radians.
    If applied to a Qint, the gate can be selectively applied to a subset of qubits using a bitmask.
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        """Initializes a Y Gate node.

        Args:
            target (Union[QubitReference, Qint]): The target qubit or quantum integer register.
            mask (Optional[int]): A bitmask indicating which specific qubits in the target
                register to apply the gate to. Defaults to None (apply to all).

        Raises:
            TypeError: If the target is not a QubitReference or a Qint.
        """
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"YGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def __repr__(self) -> str:
        """Returns a string representation of the YGate.

        Returns:
            str: Representation string showing target and mask (if any).
        """
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"YGate({target_str}, mask={bin(self.mask)})"
        return f"YGate({target_str})"


class ZGate(Gate):
    """Pauli-Z Gate representing a quantum phase-flip operation.

    Flips the phase of the |1> state of target qubit(s) by pi radians.
    If applied to a Qint, the gate can be selectively applied to a subset of qubits using a bitmask.
    """
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        """Initializes a Z Gate node.

        Args:
            target (Union[QubitReference, Qint]): The target qubit or quantum integer register.
            mask (Optional[int]): A bitmask indicating which specific qubits in the target
                register to apply the gate to. Defaults to None (apply to all).

        Raises:
            TypeError: If the target is not a QubitReference or a Qint.
        """
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"ZGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def __repr__(self) -> str:
        """Returns a string representation of the ZGate.

        Returns:
            str: Representation string showing target and mask (if any).
        """
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"ZGate({target_str}, mask={bin(self.mask)})"
        return f"ZGate({target_str})"


class PhaseGate(Gate):
    """Phase Shift Gate representing a parameterized phase rotation.

    Applies a phase shift of `phi` radians to the |1> state of target qubit(s).
    If applied to a Qint, the gate can be selectively applied to a subset of qubits using a bitmask.
    """
    def __init__(self, target: Union[QubitReference, Qint], phi: float, mask: Optional[int] = None):
        """Initializes a Phase Shift Gate node.

        Args:
            target (Union[QubitReference, Qint]): The target qubit or quantum integer register.
            phi (float): The rotation angle in radians.
            mask (Optional[int]): A bitmask indicating which specific qubits in the target
                register to apply the gate to. Defaults to None (apply to all).

        Raises:
            TypeError: If the target is not a QubitReference or a Qint.
        """
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"PhaseGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.phi = float(phi)
        self.mask = mask

    def __repr__(self) -> str:
        """Returns a string representation of the PhaseGate.

        Returns:
            str: Representation string showing target, phi, and mask (if any).
        """
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"PhaseGate({target_str}, phi={self.phi}, mask={bin(self.mask)})"
        return f"PhaseGate({target_str}, phi={self.phi})"


class SwapGate(Gate):
    """Swap Gate (SWAP) that exchanges states between two entities.

    Swaps the states of two qubits or two registers of matching shape/size.
    """
    def __init__(self, q1: Union[QubitReference, Qint], q2: Union[QubitReference, Qint]):
        """Initializes a Swap Gate node.

        Args:
            q1 (Union[QubitReference, Qint]): The first qubit or quantum register.
            q2 (Union[QubitReference, Qint]): The second qubit or quantum register.

        Raises:
            TypeError: If either q1 or q2 is not a QubitReference or a Qint.
        """
        if not isinstance(q1, (QubitReference, Qint)):
            raise TypeError(f"SwapGate q1 must be a QubitReference or Qint, got {type(q1)}.")
        if not isinstance(q2, (QubitReference, Qint)):
            raise TypeError(f"SwapGate q2 must be a QubitReference or Qint, got {type(q2)}.")
        self.q1 = q1
        self.q2 = q2

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        """Determines the qubit variables accessed by this swap gate and their mutability modes.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: A list of tuples mapping each qubit reference
                (identifier name and bit index) to its access mode (all are marked 'mutable').
        """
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
        """Returns a string representation of the SwapGate.

        Returns:
            str: Representation string showing the two swapped registers/qubits.
        """
        q1_str = self.q1.name if isinstance(self.q1, Qint) else str(self.q1)
        q2_str = self.q2.name if isinstance(self.q2, Qint) else str(self.q2)
        return f"SwapGate({q1_str}, {q2_str})"


class Scope(ASTNode):
    """An implicit uncompute scope encapsulating local operations.

    Encapsulates a block of operations. Qute's compiler passes analyze this scope
    to identify local scratch/ancilla allocations and automatically insert
    corresponding uncomputation steps at the scope boundary.
    """
    def __init__(self, body: List[ASTNode]):
        """Initializes a Scope block.

        Args:
            body (List[ASTNode]): The list of AST operations contained within this scope.

        Raises:
            TypeError: If the body is not a list of ASTNode instances.
        """
        if not isinstance(body, list):
            raise TypeError("Scope body must be a list of ASTNode operations.")
        self.body = body

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        """Determines access modes of variables at the Scope boundary.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: Empty list, as Scope itself does not
                access qubits directly.
        """
        return []

    def __repr__(self) -> str:
        """Returns a string representation of the Scope block.

        Returns:
            str: Representation string containing the sequence of internal statements.
        """
        body_str = ", ".join(map(repr, self.body))
        return f"scope([{body_str}])"


def scope(body: List[ASTNode]) -> Scope:
    """Helper function to construct Scope AST nodes in a clean DSL style.

    Args:
        body (List[ASTNode]): The list of operations for the scope body.

    Returns:
        Scope: A Scope AST node.
    """
    return Scope(body)


class For(ASTNode):
    """A classically-controlled loop (forq) that unrolls body operations.

    Evaluates its body block for each value of the classical iterable, unrolling
    the body operations at program construction time.
    """
    def __init__(self, iterable, body_callable):
        """Initializes a new classically-controlled For loop node and unrolls it.

        Args:
            iterable: A classical iterable object whose values control the loop.
            body_callable: A callable (function) that accepts the current loop value
                and returns a list of ASTNode operations.

        Raises:
            TypeError: If the body_callable does not return a list of ASTNode operations.
        """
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
        """Determines variable access modes at the For loop boundary.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: Empty list, as For loop execution
                is classically unrolled.
        """
        return []

    def __repr__(self) -> str:
        """Returns a string representation of the unrolled For loop.

        Returns:
            str: Representation string containing all unrolled statements.
        """
        body_str = ", ".join(map(repr, self.body))
        return f"forq([{body_str}])"


def forq(iterable, body_callable) -> For:
    """Helper function to construct For AST nodes in a clean DSL style.

    Args:
        iterable: A classical iterable control.
        body_callable: A function returning a list of ASTNode operations.

    Returns:
        For: A classically-controlled loop AST node.
    """
    return For(iterable, body_callable)


class Ifq(ASTNode):
    """A quantum-controlled IF-THEN-ELSE statement (ifq) node.

    Executes the `then_body` when the quantum control qubit is in the |1> state,
    and optionally executes the `else_body` when the control qubit is in the |0> state.
    """
    def __init__(self, cond: QubitReference, then_body: Union[List[ASTNode], Scope], else_body: Optional[Union[List[ASTNode], Scope]] = None):
        """Initializes a quantum-controlled ifq conditional block.

        Args:
            cond (QubitReference): The quantum control qubit reference.
            then_body (Union[List[ASTNode], Scope]): Operations to run if the condition is |1>.
            else_body (Optional[Union[List[ASTNode], Scope]]): Operations to run if the condition is |0>.
                Defaults to None.

        Raises:
            TypeError: If the condition is not a QubitReference.
        """
        if not isinstance(cond, QubitReference):
            raise TypeError(f"ifq condition must be a QubitReference, got {type(cond)}.")

        self.cond = cond
        self.then_body = then_body if isinstance(then_body, Scope) else Scope(then_body)
        if else_body is not None:
            self.else_body = else_body if isinstance(else_body, Scope) else Scope(else_body)
        else:
            self.else_body = Scope([])

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        """Determines variable access modes for the conditional block.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: Access modes containing the control qubit
                marked as 'const'.
        """
        return [((self.cond.name, self.cond.bit_idx), "const")]

    def __repr__(self) -> str:
        """Returns a string representation of the conditional block.

        Returns:
            str: Representation string showing the condition qubit and then/else bodies.
        """
        then_str = ", ".join(map(repr, self.then_body.body))
        if self.else_body and self.else_body.body:
            else_str = ", ".join(map(repr, self.else_body.body))
            return f"ifq({self.cond}, then_body=[{then_str}], else_body=[{else_str}])"
        return f"ifq({self.cond}, [{then_str}])"


def ifq(cond: QubitReference, then_body: Union[List[ASTNode], Scope], else_body: Optional[Union[List[ASTNode], Scope]] = None) -> Ifq:
    """Helper function to construct Ifq AST nodes in a clean DSL style.

    Args:
        cond (QubitReference): The quantum condition qubit.
        then_body (Union[List[ASTNode], Scope]): Operations to run in the then-branch.
        else_body (Optional[Union[List[ASTNode], Scope]]): Operations to run in the else-branch.
            Defaults to None.

    Returns:
        Ifq: The quantum-controlled conditional AST node.
    """
    return Ifq(cond, then_body, else_body)


class CNOT(Gate):
    """Controlled-NOT Gate representing quantum entanglement.

    This gate acts on a control qubit and a target qubit. If the control qubit is in state
    |1>, it performs a Pauli-X (NOT) operation on the target qubit.
    """
    def __init__(self, control: QubitReference, target: QubitReference):
        """Initializes a CNOT Gate node.

        Args:
            control (QubitReference): The control qubit reference.
            target (QubitReference): The target qubit reference.

        Raises:
            TypeError: If control or target is not a QubitReference.
        """
        if not isinstance(control, QubitReference):
            raise TypeError(f"CNOT control must be a QubitReference, got {type(control)}.")
        if not isinstance(target, QubitReference):
            raise TypeError(f"CNOT target must be a QubitReference, got {type(target)}.")
        self.control = control
        self.target = target

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        """Determines variable access modes for the CNOT gate.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: The control qubit marked as 'const'
                and target qubit marked as 'mutable'.
        """
        return [((self.control.name, self.control.bit_idx), "const"),
                ((self.target.name, self.target.bit_idx), "mutable")]

    def __repr__(self) -> str:
        """Returns a string representation of the CNOT Gate.

        Returns:
            str: String representation showing control and target qubits.
        """
        return f"CNOT(ctrl={self.control}, tgt={self.target})"


class QIntArithmeticOp(ASTNode):
    """Base class for high-level in-place arithmetic operations on Qint registers.

    Acts as the base class for in-place modular arithmetic operations (addition,
    multiplication, division, modulo).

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
        """Initializes an in-place arithmetic operation node.

        Args:
            target (Qint): The target quantum integer register to modify.
            value (int): The classical integer value to operate with.

        Raises:
            TypeError: If the target is not a Qint register.
        """
        ASTNode.__init__(self)
        if not isinstance(target, Qint):
            raise TypeError(f"{self.__class__.__name__} target must be a Qint register, got {type(target)}.")
        self.target = target
        self.value = value

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        """Determines variable access modes for the arithmetic operation.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: All qubits in the target register marked as 'mutable'.
        """
        return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        """Returns a string representation of the arithmetic operation.

        Returns:
            str: The operation represented in assignment format (e.g., 'x += 3').
        """
        return f"{self.target.name} {self.operator_symbol}= {self.value}"


class QIntAdd(QIntArithmeticOp):
    """High-level in-place modular addition operation on a Qint register.

    Performs the state transformation: |x> -> |(x + value) mod 2^size> on a register.
    """
    operator_symbol = "+"


class QIntMul(QIntArithmeticOp):
    """High-level in-place modular multiplication operation on a Qint register.

    Performs the state transformation: |x> -> |(x * value) mod 2^size> on a register.
    """
    operator_symbol = "*"


class QIntDiv(QIntArithmeticOp):
    """High-level in-place modular integer division operation on a Qint register.

    Performs the state transformation: |x> -> |(x // value) mod 2^size> on a register.
    Note: Division is non-unitary and cannot be mathematically inverted.
    """
    operator_symbol = "//"

    def __init__(self, target: Qint, value: int):
        """Initializes a modular division operation.

        Args:
            target (Qint): The target quantum integer register to divide.
            value (int): The non-zero classical integer divisor.

        Raises:
            ValueError: If the divisor value is zero.
        """
        super().__init__(target, value)
        if value == 0:
            raise ValueError("Division by zero.")


class QIntMod(QIntArithmeticOp):
    """High-level in-place modulo operation on a Qint register.

    Performs the state transformation: |x> -> |(x % value) mod 2^size> on a register.
    Note: Modulo is non-unitary and cannot be mathematically inverted.
    """
    operator_symbol = "%"

    def __init__(self, target: Qint, value: int):
        """Initializes a modulo operation.

        Args:
            target (Qint): The target quantum integer register to operate on.
            value (int): The non-zero classical integer modulus.

        Raises:
            ValueError: If the modulus value is zero.
        """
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
        """Initializes a new measurement operation.

        Args:
            target (Union[Qbool, Qint]): The active quantum variable to measure.
            dest_var (ClassicalVariable): The destination classical variable to store the outcome.

        Raises:
            TypeError: If target is not a Qbool or Qint, or dest_var is not a ClassicalVariable.
        """
        if not isinstance(target, (Qbool, Qint)):
            raise TypeError(f"Measure target must be a Qbool or Qint, got {type(target)}.")
        if not isinstance(dest_var, ClassicalVariable):
            raise TypeError(f"Measure destination must be a ClassicalVariable, got {type(dest_var)}.")
        self.target = target
        self.dest_var = dest_var

    def __repr__(self) -> str:
        """Returns a string representation of the Measure operation.

        Returns:
            str: Representation string in destination <- target format.
        """
        if getattr(self.target, "bit_idx", None) is not None:
            tgt_str = f"{self.target.name}[{self.target.bit_idx}]"
        else:
            tgt_str = self.target.name
        return f"Measure({self.dest_var.name} <- {tgt_str})"


class QFT(Gate):
    """Quantum Fourier Transform (QFT) node.

    Applies the Quantum Fourier Transform to a full Qint register.
    """
    def __init__(self, target: Qint):
        """Initializes a QFT Gate node.

        Args:
            target (Qint): The quantum integer register target.

        Raises:
            TypeError: If the target is not a Qint register.
        """
        if not isinstance(target, Qint):
            raise TypeError(f"QFT target must be a Qint register, got {type(target)}.")
        self.target = target

    def __repr__(self) -> str:
        """Returns a string representation of the QFT operation.

        Returns:
            str: String representation of the QFT gate with the target register name.
        """
        return f"QFT({self.target.name})"


class QFTInverse(Gate):
    """Inverse Quantum Fourier Transform (QFTInverse) node.

    Applies the Inverse Quantum Fourier Transform to a full Qint register.
    """
    def __init__(self, target: Qint):
        """Initializes a QFTInverse Gate node.

        Args:
            target (Qint): The quantum integer register target.

        Raises:
            TypeError: If the target is not a Qint register.
        """
        if not isinstance(target, Qint):
            raise TypeError(f"QFTInverse target must be a Qint register, got {type(target)}.")
        self.target = target

    def __repr__(self) -> str:
        """Returns a string representation of the QFTInverse operation.

        Returns:
            str: String representation of the QFTInverse gate with the target register name.
        """
        return f"QFTInverse({self.target.name})"


class QModExp(ASTNode):
    """Quantum Modular Exponentiation operation node.

    Performs the state transformation: |x>|y> -> |x>|(y * base^x) mod modulus>
    where |x> is the exponent register and |y> is the target register.
    """
    def __init__(self, target: Qint, exponent: Qint, base: int, modulus: int):
        """Initializes a Quantum Modular Exponentiation node.

        Args:
            target (Qint): The target quantum register (|y>).
            exponent (Qint): The exponent quantum register (|x>).
            base (int): The positive classical base value.
            modulus (int): The positive classical modulus value.

        Raises:
            TypeError: If target or exponent is not a Qint register.
            ValueError: If base or modulus is less than or equal to 0.
        """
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
        """Determines variable access modes for the modular exponentiation operation.

        Returns:
            List[Tuple[Tuple[str, Optional[int]], str]]: Exponent qubits marked as 'const'
                and target qubits marked as 'mutable'.
        """
        modes = []
        for i in range(self.exponent.size):
            modes.append(((self.exponent.name, i), "const"))
        for i in range(self.target.size):
            modes.append(((self.target.name, i), "mutable"))
        return modes

    def __repr__(self) -> str:
        """Returns a string representation of the modular exponentiation.

        Returns:
            str: Method call style representation string showing all arguments.
        """
        return f"{self.target.name}.mod_exp(base={self.base}, exponent={self.exponent.name}, modulus={self.modulus})"


class Uncompute(Scope):
    """A Silq-style automatic uncomputation block scope.

    Encapsulates a sequence of operations. The compiler will automatically generate
    and append their mathematical inverses in reverse order, allowing temporary/ancilla
    variables declared inside the block to be safely deallocated and recycled.
    """
    def __repr__(self) -> str:
        """Returns a string representation of the Uncompute block.

        Returns:
            str: Multi-line representation showing all encapsulated operations.
        """
        return "Uncompute([\n  " + ",\n  ".join(map(repr, self.body)) + "\n])"


class Program(ASTNode):
    """A complete Qute program AST node.

    Represents the top-level AST node containing the sequence of declarations,
    quantum gates, arithmetic operations, control blocks, and measurements.
    """
    def __init__(self, body: List[ASTNode]):
        """Initializes a new Qute program node.

        Args:
            body (List[ASTNode]): The list of AST node statements comprising the program.
        """
        self.body = body

    def __repr__(self) -> str:
        """Returns a string representation of the entire Program.

        Returns:
            str: Multi-line representation showing the program body statements.
        """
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
