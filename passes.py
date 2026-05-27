"""
Compiler analysis and optimization passes for Qute.
"""
from typing import List, Dict, Union
from language import (
    ASTNode, QubitReference, Qbool, QintBitRef, Qint, ClassicalVariable,
    Cbool, Cint, Gate, Hadamard, XGate, CNOT, QIntAdd, Measure, Program,
    QFT, QFTInverse, QModExp, Uncompute, Ifq, Negate
)

class LinearTypeError(Exception):
    """Raised when a quantum variable violates substructural linear type rules."""
    pass


def get_inverse(node: ASTNode) -> ASTNode:
    if isinstance(node, Hadamard):
        return Hadamard(node.target, node.mask)
    elif isinstance(node, XGate):
        return XGate(node.target, node.mask)
    elif isinstance(node, CNOT):
        return CNOT(node.control, node.target)
    elif isinstance(node, QIntAdd):
        return QIntAdd(node.target, -node.value)
    elif isinstance(node, QFT):
        return QFTInverse(node.target)
    elif isinstance(node, QFTInverse):
        return QFT(node.target)
    elif isinstance(node, QModExp):
        try:
            inv_base = pow(node.base, -1, node.modulus)
        except ValueError:
            raise LinearTypeError(
                f"Uncomputation error: base {node.base} is not coprime to modulus {node.modulus}, "
                f"cannot mathematically invert modular exponentiation."
            )
        return QModExp(node.target, node.exponent, inv_base, node.modulus)
    elif isinstance(node, Uncompute):
        # The net effect of a self-uncomputing block is a unitary identity (U^† U = I).
        # Therefore, its inverse is mathematically itself.
        return Uncompute(node.body)
    elif isinstance(node, Ifq):
        return Ifq(
            node.cond,
            [get_inverse(n) for n in reversed(node.then_body)],
            [get_inverse(n) for n in reversed(node.else_body)]
        )
    elif isinstance(node, Measure):
        raise LinearTypeError("Uncomputation error: Measurement is non-unitary and cannot be uncomputed.")
    else:
        raise TypeError(f"Uncomputation error: operation of type {type(node).__name__} is not invertible.")


class LinearTypeChecker:
    """
    Checks that high-level quantum types are validated properly and enforces:
    - Linear variable constraints (variables cannot be cloned or double-used).
    - Register liveness guarantees (ensuring all quantum variables are measured to avoid liveness leaks).
    """
    def __init__(self):
        # Maps active variable name to its type representation (size or 'qbool')
        self.active_vars: Dict[str, Union[str, int]] = {}
        # Track measured/consumed variables
        self.consumed_vars: Dict[str, Union[str, int]] = {}
        # Track active classical variables
        self.classical_vars: Dict[str, str] = {}
        self.active_controls: List[QubitReference] = []

    def check(self, program: Program) -> None:
        for node in program.body:
            self._check_node(node)

        # Post-execution liveness checks (ensuring no dangling/unmeasured registers)
        if self.active_vars:
            dangling = ", ".join(f"'{k}'" for k in self.active_vars.keys())
            raise LinearTypeError(
                f"Liveness safety violation: Unmeasured quantum variables detected at program end. "
                f"Dangling registers: {{{dangling}}}. All quantum variables must be measured."
            )

        print("✓ Linear Type Check: Succeeded! (Type Safety, Bounds, and Liveness verified)")

    def _check_node(self, node: ASTNode) -> None:
        # 1. Statically check const vs mutable access mode conflicts (Item 2)
        if hasattr(node, "get_access_modes"):
            modes = node.get_access_modes()
            # Add all outer active controls in 'const' mode to detect conflicts!
            for ctrl in self.active_controls:
                modes.append(((ctrl.name, ctrl.bit_idx), "const"))
            qubit_accesses = {}
            for qubit, mode in modes:
                if qubit not in qubit_accesses:
                    qubit_accesses[qubit] = []
                qubit_accesses[qubit].append(mode)

            for qubit, access_list in qubit_accesses.items():
                if len(access_list) > 1:
                    if "mutable" in access_list:
                        name, bit_idx = qubit
                        bit_str = f"[{bit_idx}]" if bit_idx is not None else ""
                        raise LinearTypeError(
                            f"Linear safety violation: Physical data type '{name}{bit_str}' accessed multiple times "
                            f"in a single gate step with conflicting modes: {access_list}."
                        )

        # 2. Match AST node classes
        if isinstance(node, ClassicalVariable):
            if node.name in self.active_vars or node.name in self.consumed_vars or node.name in self.classical_vars:
                raise LinearTypeError(f"Redefinition error: Variable '{node.name}' already declared.")
            self.classical_vars[node.name] = "cbool" if isinstance(node, Cbool) else "cint"

        elif isinstance(node, Qbool):
            if node.name in self.active_vars or node.name in self.consumed_vars or node.name in self.classical_vars:
                raise LinearTypeError(f"Redefinition error: Variable '{node.name}' already declared.")
            self.active_vars[node.name] = "qbool"

        elif isinstance(node, Qint):
            if node.name in self.active_vars or node.name in self.consumed_vars or node.name in self.classical_vars:
                raise LinearTypeError(f"Redefinition error: Variable '{node.name}' already declared.")
            self.active_vars[node.name] = node.size

        elif isinstance(node, Hadamard) or isinstance(node, XGate):
            self._assert_active(node.target.name)
            v_type = self.active_vars[node.target.name]

            # Verify type matching
            if v_type == "qbool":
                if isinstance(node.target, QintBitRef):
                    raise LinearTypeError(f"Type error: Cannot index single-qubit qbool '{node.target.name}'.")
                if isinstance(node.target, Qint):
                    raise LinearTypeError(f"Type error: Cannot treat single-qubit qbool '{node.target.name}' as a Qint register.")
                if node.mask is not None:
                    raise LinearTypeError(f"Type error: Cannot specify a mask for single-qubit qbool '{node.target.name}'.")
            else: # It's a qint register
                if not isinstance(node.target, (Qint, QintBitRef)):
                    raise LinearTypeError(
                        f"Type error: Target for gate on qint register '{node.target.name}' must be the register itself or a bit index."
                    )
                if isinstance(node.target, Qint):
                    if node.mask is not None:
                        if not isinstance(node.mask, int):
                            raise TypeError(f"Mask must be an integer, got {type(node.mask)}.")
                        if node.mask < 0:
                            raise LinearTypeError("Mask must be a non-negative integer.")
                        if node.mask >= (1 << v_type):
                            raise LinearTypeError(
                                f"Static bounds violation: Mask {bin(node.mask)} is out of bounds for "
                                f"qint<{v_type}> register '{node.target.name}'."
                            )
                elif isinstance(node.target, QintBitRef):
                    if node.mask is not None:
                        raise LinearTypeError("Type error: Cannot specify a mask when targeting a specific bit index.")

        elif isinstance(node, CNOT):
            self._assert_active(node.control.name)
            self._assert_active(node.target.name)

            c_type = self.active_vars[node.control.name]
            t_type = self.active_vars[node.target.name]

            # Validate control
            if c_type == "qbool" and isinstance(node.control, QintBitRef):
                raise LinearTypeError(f"Type error: Cannot index control qbool '{node.control.name}'.")
            elif c_type != "qbool" and not isinstance(node.control, QintBitRef):
                raise LinearTypeError(f"Type error: Must specify a bit index for control qint '{node.control.name}'.")

            # Validate target
            if t_type == "qbool" and isinstance(node.target, QintBitRef):
                raise LinearTypeError(f"Type error: Cannot index target qbool '{node.target.name}'.")
            elif t_type != "qbool" and not isinstance(node.target, QintBitRef):
                raise LinearTypeError(f"Type error: Must specify a bit index for target qint '{node.target.name}'.")

            # Coherent control validation (prevent CNOT on the exact same physical qubit)
            if node.control.name == node.target.name:
                if node.control.bit_idx == node.target.bit_idx:
                    raise LinearTypeError(
                        f"Linear safety violation: CNOT control and target cannot be the same physical qubit "
                        f"'{node.control}'."
                    )

        elif isinstance(node, QIntAdd):
            self._assert_active(node.target.name)
            v_type = self.active_vars[node.target.name]
            if v_type == "qbool":
                raise LinearTypeError(
                    f"Type mismatch: High-level arithmetic operator is only defined on qint registers, "
                    f"but target '{node.target.name}' is of type qbool."
                )

        elif isinstance(node, (QFT, QFTInverse)):
            self._assert_active(node.target.name)
            v_type = self.active_vars[node.target.name]
            if v_type == "qbool":
                raise LinearTypeError(
                    f"Type mismatch: QFT / QFTInverse is only defined on qint registers, "
                    f"but target '{node.target.name}' is of type qbool."
                )

        elif isinstance(node, QModExp):
            self._assert_active(node.target.name)
            self._assert_active(node.exponent.name)
            t_type = self.active_vars[node.target.name]
            e_type = self.active_vars[node.exponent.name]
            if t_type == "qbool":
                raise LinearTypeError(
                    f"Type mismatch: QModExp target must be a qint register, "
                    f"but got qbool '{node.target.name}'."
                )
            if e_type == "qbool":
                raise LinearTypeError(
                    f"Type mismatch: QModExp exponent must be a qint register, "
                    f"but got qbool '{node.exponent.name}'."
                )
            if node.target.name == node.exponent.name:
                raise LinearTypeError(
                    f"Linear safety violation: QModExp target and exponent cannot be the same register "
                    f"'{node.target.name}'."
                )

        elif isinstance(node, Uncompute):
            # 1. Identify local declarations in body
            local_decls = set()
            for b_node in node.body:
                if isinstance(b_node, (Qbool, Qint)):
                    local_decls.add(b_node.name)

            # 2. Recursively check the forward body operations
            for b_node in node.body:
                self._check_node(b_node)

            # 3. Verify all state-changing operations are mathematically invertible
            state_nodes = [
                n for n in node.body
                if not isinstance(n, (Qbool, Qint, ClassicalVariable))
            ]
            for n in state_nodes:
                get_inverse(n)

            # 4. Safe deallocation/recycling of safe local variables:
            # Since they are mathematically guaranteed to have returned to |0>,
            # we remove them from active_vars so they don't trigger liveness exceptions.
            for decl_name in local_decls:
                if decl_name in self.active_vars:
                    self.active_vars.pop(decl_name)
                    self.consumed_vars[decl_name] = "uncomputed"

        elif isinstance(node, Ifq):
            self._assert_active(node.cond.name)

            # Validate body block contents recursively (no measurements, no classical, no free allocations)
            def validate_ifq_body(nodes, inside_uncompute=False):
                for sub_node in nodes:
                    if isinstance(sub_node, Measure):
                        raise LinearTypeError("Physical safety violation: Measurement is not allowed inside a quantum conditional block.")
                    if isinstance(sub_node, ClassicalVariable):
                        raise LinearTypeError("Physical safety violation: Classical variables cannot be declared inside a quantum conditional block.")
                    if isinstance(sub_node, (Qbool, Qint)) and not inside_uncompute:
                        raise LinearTypeError("Physical safety violation: Quantum variable allocation is only allowed inside an Uncompute block within a quantum conditional.")
                    if isinstance(sub_node, Uncompute):
                        validate_ifq_body(sub_node.body, inside_uncompute=True)
                    if isinstance(sub_node, Ifq):
                        validate_ifq_body(sub_node.then_body, inside_uncompute)
                        validate_ifq_body(sub_node.else_body, inside_uncompute)

            validate_ifq_body(node.then_body)
            validate_ifq_body(node.else_body)

            # Check both bodies with the condition active as a const control
            self.active_controls.append(node.cond)
            try:
                for b_node in node.then_body:
                    self._check_node(b_node)
                for b_node in node.else_body:
                    self._check_node(b_node)
            finally:
                self.active_controls.pop()

        elif isinstance(node, Measure):
            self._assert_active(node.target.name)
            v_type = self.active_vars[node.target.name]

            # Scope and type matching checks
            if node.dest_var.name not in self.classical_vars:
                raise LinearTypeError(f"Scope error: Classical variable '{node.dest_var.name}' must be declared before measuring into it.")

            c_type = self.classical_vars[node.dest_var.name]
            if v_type == "qbool" and c_type != "cbool":
                raise LinearTypeError(f"Type mismatch: Cannot measure qbool '{node.target.name}' into classical {c_type} '{node.dest_var.name}'.")
            if isinstance(v_type, int) and c_type != "cint":
                raise LinearTypeError(f"Type mismatch: Cannot measure qint '{node.target.name}' into classical {c_type} '{node.dest_var.name}'.")

            self.active_vars.pop(node.target.name)
            self.consumed_vars[node.target.name] = v_type

    def _assert_active(self, var_name: str) -> None:
        if var_name in self.consumed_vars:
            raise LinearTypeError(
                f"Use-after-free error: Quantum variable '{var_name}' has already been measured and collapsed!"
            )
        if var_name not in self.active_vars:
            raise LinearTypeError(
                f"Undefined reference: Quantum variable '{var_name}' has not been allocated/declared."
            )


class GateOptimizer:
    """
    Compilation pass that optimizes the instruction stream:
    - Cancels consecutive Hadamard gates on the same physical qubit.
    - Cancels consecutive Pauli-X gates on the same physical qubit.
    """
    @staticmethod
    def optimize(program: Program) -> Program:
        optimized_body: List[ASTNode] = []

        for node in program.body:
            if not optimized_body:
                optimized_body.append(node)
                continue

            prev = optimized_body[-1]

            # Hadamard cancellation: H . H = I on the exact same qubit/register location
            if isinstance(node, Hadamard) and isinstance(prev, Hadamard):
                if (
                    node.target.name == prev.target.name
                    and type(node.target) == type(prev.target)
                    and (
                        (isinstance(node.target, Qint) and node.mask == prev.mask)
                        or (not isinstance(node.target, Qint) and node.target.bit_idx == prev.target.bit_idx)
                    )
                ):
                    optimized_body.pop()
                    target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                    print(f"⚡ Optimizer: Canceled consecutive H gates on '{target_str}'")
                    continue

            # XGate cancellation: X . X = I on the exact same qubit/register location
            if isinstance(node, XGate) and isinstance(prev, XGate):
                if (
                    node.target.name == prev.target.name
                    and type(node.target) == type(prev.target)
                    and (
                        (isinstance(node.target, Qint) and node.mask == prev.mask)
                        or (not isinstance(node.target, Qint) and node.target.bit_idx == prev.target.bit_idx)
                    )
                ):
                    optimized_body.pop()
                    target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                    print(f"⚡ Optimizer: Canceled consecutive X gates on '{target_str}'")
                    continue

            optimized_body.append(node)

        return Program(optimized_body)
