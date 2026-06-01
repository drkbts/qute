"""
Language and AST node definitions for Qute.
"""

import inspect
import re
from typing import List, Union, Tuple, Optional

ALL = "all"


def derive_name() -> str:
    """Derives variable name from assignment source frame (inspect) when name is not specified."""
    current = inspect.currentframe()
    frame = current.f_back if current is not None else None
    while frame:
        info = inspect.getframeinfo(frame)
        # Avoid matching lines within this helper or class __init__ functions
        if info.filename.endswith("language.py") or info.function in ["__init__", "__call__", "derive_name"]:
            frame = frame.f_back
            continue

        context = info.code_context
        if context:
            line = context[0].strip()
            # Match assignments like a = ... or a := ...
            match = re.search(r'\b([a-zA-Z_][a-zA-Z0-9_]*)\s*(:=|=)', line)
            if match:
                return match.group(1)
        frame = frame.f_back
    return "unknown"


class ASTNode:
    """Base class for all AST nodes."""
    pass


class QubitReference:
    """Represents a reference to a single physical qubit (e.g. 'a' or 'x[0]')."""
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
    """
    A quantum boolean variable.
    Acts as BOTH the declaration node in a Program and a first-class qubit reference.
    """
    def __init__(self, name: Optional[Union[str, bool, int]] = None, init: Union[bool, int, str] = 0):
        if name is True or name is False or isinstance(name, int) or name == "all":
            init = name
            name = None
        ASTNode.__init__(self)
        final_name: str = name if isinstance(name, str) else derive_name()
        QubitReference.__init__(self, final_name, bit_idx=None)
        self.init = init

    def __repr__(self) -> str:
        if self.init != 0 and self.init is not False:
            return f"Qbool('{self.name}', init={repr(self.init)})"
        return f"Qbool('{self.name}')"


class QintBitRef(QubitReference):
    """Represents a reference to a specific bit index inside a qint."""
    def __init__(self, parent: Union[str, 'Qint'], bit_idx: int):
        parent_name = parent if isinstance(parent, str) else parent.name
        super().__init__(parent_name, bit_idx)
        self.parent = parent


class Qint(ASTNode):
    """
    A quantum integer variable.
    Acts as the declaration node and a multi-qubit register container.
    """
    def __init__(self, name: Optional[Union[str, int]] = None, size: int = 1, init: Union[int, str] = 0):
        if isinstance(name, int) or name == "all":
            init = name
            name = None
        derived_name: str = name if isinstance(name, str) else derive_name()
        self.name: str = derived_name
        if size <= 0:
            raise ValueError("qint size must be greater than 0.")
        self.size = size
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
        if self.init != 0:
            return f"Qint('{self.name}', size={self.size}, init={repr(self.init)})"
        return f"Qint('{self.name}', size={self.size})"

    def __add__(self, value: int) -> 'QIntAdd':
        """Enables standard addition syntax: x + 3 -> QIntAdd(x, 3) AST node."""
        if not isinstance(value, int):
            return NotImplemented
        return QIntAdd(self, value)

    def mod_exp(self, base: int, exponent: 'Qint', modulus: int) -> 'QModExp':
        """Enables high-level modular exponentiation: y.mod_exp(base=7, exponent=x, modulus=15)."""
        return QModExp(self, exponent, base, modulus)


class ClassicalVariable(ASTNode):
    """Base class for all classical variables (e.g. Cbool, Cint)."""
    def __init__(self, name: Optional[str] = None):
        self.name: str = name or derive_name()

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}('{self.name}')"


class Cbool(ClassicalVariable):
    """A classical boolean variable."""
    pass


class Cint(ClassicalVariable):
    """A classical integer variable."""
    pass


class QIntAllocationHelper:
    def __init__(self, size: int):
        self.size = size

    def __call__(self, name: Optional[Union[str, int]] = None, init: Union[int, str] = 0) -> Qint:
        if isinstance(name, int) or name == "all":
            init = name
            name = None
        return Qint(name=name, size=self.size, init=init)


class QInt:
    """Enables generic template-style allocation syntax: QInt[3]('x') -> Qint('x', size=3)."""
    def __class_getitem__(cls, size: int):
        if size <= 0:
            raise ValueError("Qubit register size must be greater than 0.")
        return QIntAllocationHelper(size)


# =====================================================================
# Refactored AST Gate Nodes
# =====================================================================

class Gate(ASTNode):
    """Base class for all quantum gates."""
    pass


class Hadamard(Gate):
    """Hadamard Gate (Superposition)."""
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"Hadamard target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        else:
            return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"Hadamard({target_str}, mask={bin(self.mask)})"
        return f"Hadamard({target_str})"


class XGate(Gate):
    """Pauli-X Gate (Quantum NOT)."""
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"XGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        else:
            return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"XGate({target_str}, mask={bin(self.mask)})"
        return f"XGate({target_str})"


class Negate(XGate):
    """Negate gate (alias of XGate/Pauli-X)."""
    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"Negate({target_str}, mask={bin(self.mask)})"
        return f"Negate({target_str})"


class YGate(Gate):
    """Pauli-Y Gate."""
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"YGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        else:
            return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"YGate({target_str}, mask={bin(self.mask)})"
        return f"YGate({target_str})"


class ZGate(Gate):
    """Pauli-Z Gate."""
    def __init__(self, target: Union[QubitReference, Qint], mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"ZGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.mask = mask

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        else:
            return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"ZGate({target_str}, mask={bin(self.mask)})"
        return f"ZGate({target_str})"


class PhaseGate(Gate):
    """Phase Shift Gate (P(phi))."""
    def __init__(self, target: Union[QubitReference, Qint], phi: float, mask: Optional[int] = None):
        if not isinstance(target, (QubitReference, Qint)):
            raise TypeError(f"PhaseGate target must be a QubitReference or Qint, got {type(target)}.")
        self.target = target
        self.phi = float(phi)
        self.mask = mask

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        if isinstance(self.target, QubitReference):
            return [((self.target.name, self.target.bit_idx), "mutable")]
        else:
            return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        target_str = self.target.name if isinstance(self.target, Qint) else str(self.target)
        if self.mask is not None:
            return f"PhaseGate({target_str}, phi={self.phi}, mask={bin(self.mask)})"
        return f"PhaseGate({target_str}, phi={self.phi})"


class SwapGate(Gate):
    """Swap Gate (SWAP)."""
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
    """
    An implicit uncompute scope.
    Encapsulates a block of operations, automatically identifying local allocations
    and uncomputing them at the scope boundary.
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
    """Helper alias to construct Scope AST nodes."""
    return Scope(body)


class For(ASTNode):
    """
    Classical-controlled loop in Qute (forq).
    Binds a loop index over an iterable and evaluates the body function for each value,
    internally representing a sequence of unrolled operations.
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
    """Helper alias function to construct For AST nodes."""
    return For(iterable, body_callable)


class Ifq(ASTNode):
    """
    Quantum IF-THEN-ELSE statement (ifq).
    Executes 'then_body' conditionally when the control is |1>,
    and optional 'else_body' when the control is |0>.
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
    """Helper alias function to construct Ifq AST nodes."""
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


class QIntAdd(ASTNode):
    """High-level in-place modular arithmetic: |x> -> |(x + value) mod 2^size>."""
    def __init__(self, target: Qint, value: int):
        if not isinstance(target, Qint):
            raise TypeError(f"QIntAdd target must be a Qint register, got {type(target)}.")
        self.target = target
        self.value = value

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        return f"{self.target.name} += {self.value}"


class Measure(ASTNode):
    """Destructively measures a quantum variable, collapsing its state."""
    def __init__(self, target: Union[Qbool, Qint], dest_var: ClassicalVariable):
        if not isinstance(target, (Qbool, Qint)):
            raise TypeError(f"Measure target must be a Qbool or Qint, got {type(target)}.")
        if not isinstance(dest_var, ClassicalVariable):
            raise TypeError(f"Measure destination must be a ClassicalVariable, got {type(dest_var)}.")
        self.target = target
        self.dest_var = dest_var

    def __repr__(self) -> str:
        return f"Measure({self.target.name} -> {self.dest_var.name})"


class QFT(Gate):
    """Quantum Fourier Transform (QFT) applied to a full register."""
    def __init__(self, target: Qint):
        if not isinstance(target, Qint):
            raise TypeError(f"QFT target must be a Qint register, got {type(target)}.")
        self.target = target

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        return f"QFT({self.target.name})"


class QFTInverse(Gate):
    """Inverse Quantum Fourier Transform (QFTInverse) applied to a full register."""
    def __init__(self, target: Qint):
        if not isinstance(target, Qint):
            raise TypeError(f"QFTInverse target must be a Qint register, got {type(target)}.")
        self.target = target

    def get_access_modes(self) -> List[Tuple[Tuple[str, Optional[int]], str]]:
        return [((self.target.name, i), "mutable") for i in range(self.target.size)]

    def __repr__(self) -> str:
        return f"QFTInverse({self.target.name})"


class QModExp(ASTNode):
    """Quantum Modular Exponentiation: |x>|y> -> |x>|(y * base^x) mod modulus>."""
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
    """
    Silq-style automatic uncomputation block.
    Encapsulates a sequence of operations, executing them and then
    automatically appending their mathematical inverses in reverse order.
    Allows temporary variables declared inside to be safely deallocated/recycled.
    """
    def __repr__(self) -> str:
        return "Uncompute([\n  " + ",\n  ".join(map(repr, self.body)) + "\n])"


class Program(ASTNode):
    """A full sequence of declarations, arithmetic operations, gates, and measurements."""
    def __init__(self, body: List[ASTNode]):
        self.body = body

    def __repr__(self) -> str:
        return "Program([\n  " + ",\n  ".join(map(repr, self.body)) + "\n])"
