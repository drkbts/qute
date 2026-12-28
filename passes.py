"""
Compiler analysis and optimization passes for Qute.
"""
import math
from typing import List, Dict, Optional, Set, Tuple, Union
from language import (
    ASTNode, QubitReference, Qbool, QintBitRef, Qint, ClassicalVariable,
    Cbool, Hadamard, XGate, CNOT, QIntAdd, QIntMul, QIntDiv, QIntMod, QIntArithmeticOp, Measure, Program,
    QFT, QFTInverse, QModExp, Ifq, Scope, For,
    YGate, ZGate, PhaseGate, SwapGate
)


class LinearTypeError(Exception):
    """Raised when a quantum variable violates substructural linear type rules."""
    pass


def collect_access_modes(node: ASTNode) -> List[Tuple[Tuple[str, Optional[int]], str]]:
    """Recursively collects all (qubit, access_mode) pairs touched by an AST node.

    Mirrors `allAccessModes` in `formal/Qute/Uncompute.lean`. For nested `Scope` nodes,
    variables declared locally inside the inner scope are filtered out.
    """
    if isinstance(node, (Qbool, Qint, ClassicalVariable)):
        return []
    if isinstance(node, Scope):
        inner_locals = {b.name for b in node.body if isinstance(b, (Qbool, Qint))}
        modes: List[Tuple[Tuple[str, Optional[int]], str]] = []
        for sub in node.body:
            for q, m in collect_access_modes(sub):
                if q[0] not in inner_locals:
                    modes.append((q, m))
        return modes
    if isinstance(node, For):
        modes = []
        for sub in node.body:
            modes.extend(collect_access_modes(sub))
        return modes
    if isinstance(node, Ifq):
        modes = [((node.cond.name, node.cond.bit_idx), "const")]
        modes.extend(collect_access_modes(node.then_body))
        modes.extend(collect_access_modes(node.else_body))
        return modes
    if hasattr(node, "get_access_modes"):
        return list(node.get_access_modes())
    return []


def is_crossing_operation(node: ASTNode, local_decls: Set[str]) -> bool:
    """Returns True if an AST operation mutates any quantum variable outside local_decls."""
    return any(
        mode == "mutable" and var_name not in local_decls
        for (var_name, _), mode in collect_access_modes(node)
    )


def is_qfree_op(node: ASTNode) -> bool:
    """Returns True iff an AST operation is basis-preserving (`qfree`), creating no superposition.

    Mirrors `IsQFree` in `formal/Qute/Semantics.lean`, extended to Qute's classical-permutation
    register operations (`QIntAdd`, coprime `QIntMul`, `QModExp`).
    """
    if isinstance(node, (Qbool, Qint)):
        return getattr(node, "init", 0) != "all"
    if isinstance(node, ClassicalVariable):
        return True
    if isinstance(node, (XGate, CNOT, SwapGate, QIntAdd, QIntMul, QModExp)):
        return True
    if isinstance(node, (Hadamard, YGate, ZGate, PhaseGate, QFT, QFTInverse, QIntDiv, QIntMod, Measure)):
        return False
    if isinstance(node, For):
        return all(is_qfree_op(sub) for sub in node.body)
    if isinstance(node, Ifq):
        return is_qfree_op(node.then_body) and is_qfree_op(node.else_body)
    if isinstance(node, Scope):
        inner_locals = {b.name for b in node.body if isinstance(b, (Qbool, Qint))}
        inner_state = [
            n for n in node.body
            if not isinstance(n, (Qbool, Qint, ClassicalVariable))
        ]
        # An isolated inner scope cancels to identity I, which is qfree
        if not any(is_crossing_operation(n, inner_locals) for n in inner_state):
            return True
        return all(is_qfree_op(sub) for sub in node.body)
    return False


def get_inverse(node: ASTNode) -> ASTNode:
    if isinstance(node, Hadamard):
        return Hadamard(node.target, node.mask)
    elif isinstance(node, XGate):
        return XGate(node.target, node.mask)
    elif isinstance(node, YGate):
        return YGate(node.target, node.mask)
    elif isinstance(node, ZGate):
        return ZGate(node.target, node.mask)
    elif isinstance(node, PhaseGate):
        return PhaseGate(node.target, -node.phi, node.mask)
    elif isinstance(node, SwapGate):
        return SwapGate(node.q1, node.q2)
    elif isinstance(node, CNOT):
        return CNOT(node.control, node.target)
    elif isinstance(node, QIntAdd):
        return QIntAdd(node.target, -node.value)
    elif isinstance(node, QIntMul):
        modulus = 2 ** node.target.size
        try:
            inv_val = pow(node.value, -1, modulus)
        except ValueError:
            raise LinearTypeError(
                f"Uncomputation error: value {node.value} is not coprime to modulus {modulus}, "
                f"cannot mathematically invert modular multiplication."
            )
        return QIntMul(node.target, inv_val)
    elif isinstance(node, (QIntDiv, QIntMod)):
        raise LinearTypeError(
            f"Uncomputation error: operation of type {type(node).__name__} is non-unitary "
            f"and cannot be mathematically inverted."
        )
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
    elif isinstance(node, Scope):
        decls = [n for n in node.body if isinstance(n, (Qbool, Qint))]
        local_decls = {n.name for n in decls}
        state_nodes = [
            n for n in node.body
            if not isinstance(n, (Qbool, Qint, ClassicalVariable))
        ]
        # Validate every operation in the scope is invertible and compute reverse inverses
        inv_state_nodes = [get_inverse(n) for n in reversed(state_nodes)]

        if not local_decls:
            return type(node)(inv_state_nodes)

        crossing_nodes = [
            n for n in state_nodes if is_crossing_operation(n, local_decls)
        ]
        if not crossing_nodes:
            # Purely local self-uncomputing scope has net unitary I; its inverse is I.
            return type(node)([])

        local_nodes = [
            n for n in state_nodes if not is_crossing_operation(n, local_decls)
        ]
        return type(node)(decls + local_nodes + inv_state_nodes)
    elif isinstance(node, Ifq):
        return Ifq(
            node.cond,
            get_inverse(node.then_body),
            get_inverse(node.else_body)
        )
    elif isinstance(node, For):
        inv_body = [get_inverse(n) for n in reversed(node.body)]
        return Scope(inv_body)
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

        elif isinstance(node, (Hadamard, XGate, YGate, ZGate, PhaseGate)):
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

        elif isinstance(node, SwapGate):
            self._assert_active(node.q1.name)
            self._assert_active(node.q2.name)

            q1_type = self.active_vars[node.q1.name]
            q2_type = self.active_vars[node.q2.name]

            # Enforce single vs register indexing bounds
            if q1_type == "qbool" and isinstance(node.q1, QintBitRef):
                raise LinearTypeError(f"Type error: Cannot index q1 qbool '{node.q1.name}'.")
            if q2_type == "qbool" and isinstance(node.q2, QintBitRef):
                raise LinearTypeError(f"Type error: Cannot index q2 qbool '{node.q2.name}'.")

            # Calculate size for comparison
            size1 = 1 if (isinstance(node.q1, QintBitRef) or q1_type == "qbool") else q1_type
            size2 = 1 if (isinstance(node.q2, QintBitRef) or q2_type == "qbool") else q2_type

            if size1 != size2:
                raise LinearTypeError(
                    f"Type mismatch: SwapGate operands must have the same size, "
                    f"got {size1} vs {size2}."
                )

            # Prevent swapping a qubit with itself
            if node.q1.name == node.q2.name:
                bit1 = getattr(node.q1, "bit_idx", None)
                bit2 = getattr(node.q2, "bit_idx", None)
                if bit1 == bit2:
                    raise LinearTypeError(
                        f"Linear safety violation: SwapGate operands cannot be the same physical qubit/register "
                        f"'{node.q1}'."
                    )

        elif isinstance(node, QIntArithmeticOp):
            self._assert_active(node.target.name)
            v_type = self.active_vars[node.target.name]
            if v_type == "qbool":
                raise LinearTypeError(
                    f"Type mismatch: High-level arithmetic operator is only defined on qint registers, "
                    f"but target '{node.target.name}' is of type qbool."
                )
            if isinstance(node, QIntMul):
                modulus = 1 << v_type
                if math.gcd(node.value, modulus) != 1:
                    raise LinearTypeError(
                        f"Linear safety violation: Multiplication by {node.value} is not invertible "
                        f"modulo {modulus} (multiplier must be coprime to 2^{v_type})."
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

        elif isinstance(node, Scope):
            # 1. Identify local declarations in body
            local_decl_nodes = [
                b_node for b_node in node.body
                if isinstance(b_node, (Qbool, Qint))
            ]
            local_decls = {b_node.name for b_node in local_decl_nodes}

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

            # 4. Static hidden-uncomputation safety check (mirrors `ScopeUncomputeSafe` in formal/Qute/Uncompute.lean)
            if local_decls:
                crossing_ops = [n for n in state_nodes if is_crossing_operation(n, local_decls)]
                local_ops = [n for n in state_nodes if not is_crossing_operation(n, local_decls)]

                crossing_mutates_local = {
                    q for cop in crossing_ops
                    for q, mode in collect_access_modes(cop)
                    if mode == "mutable" and q[0] in local_decls
                }
                if crossing_mutates_local:
                    bad_names = ", ".join(sorted({q[0] for q in crossing_mutates_local}))
                    raise LinearTypeError(
                        f"Uncomputation safety violation: crossing operation mutates local variable(s) "
                        f"{{{bad_names}}}, which cannot be safely uncomputed at scope exit."
                    )

                local_reads_ext = {
                    q for lop in local_ops
                    for q, mode in collect_access_modes(lop)
                    if mode == "const" and q[0] not in local_decls
                }
                crossing_mutates_ext = {
                    q for cop in crossing_ops
                    for q, mode in collect_access_modes(cop)
                    if mode == "mutable" and q[0] not in local_decls
                }
                clobbered = local_reads_ext & crossing_mutates_ext
                if clobbered:
                    fmt = ", ".join(
                        f"{name}[{bit}]" if bit is not None else name
                        for name, bit in sorted(clobbered, key=lambda t: (t[0], -1 if t[1] is None else t[1]))
                    )
                    raise LinearTypeError(
                        f"Uncomputation safety violation: crossing operation mutates external qubit(s) "
                        f"{{{fmt}}} that local uncomputation depends on."
                    )

                crossing_touches_local = any(
                    q[0] in local_decls
                    for cop in crossing_ops
                    for q, _ in collect_access_modes(cop)
                )
                if crossing_touches_local:
                    for decl in local_decl_nodes:
                        if getattr(decl, "init", 0) == "all":
                            raise LinearTypeError(
                                f"Uncomputation safety violation: local variable '{decl.name}' initialized in "
                                f"superposition ('all') interacts with external variables and cannot be "
                                f"automatically uncomputed (non-qfree)."
                            )
                    for lop in local_ops:
                        if not is_qfree_op(lop):
                            raise LinearTypeError(
                                f"Uncomputation safety violation: non-qfree local operation '{lop}' interacts "
                                f"with external variables and cannot be automatically uncomputed."
                            )

            # 5. Safe deallocation/recycling of safe local variables:
            # Since they are mathematically guaranteed to have returned to |0>,
            # we remove them from active_vars so they don't trigger liveness exceptions.
            # We also clean up local declarations completely so they do not leak globally.
            for decl_name in local_decls:
                if decl_name in self.active_vars:
                    self.active_vars.pop(decl_name)
                if decl_name in self.consumed_vars:
                    self.consumed_vars.pop(decl_name)

            local_classicals = set(
                b_node.name for b_node in node.body
                if isinstance(b_node, ClassicalVariable)
            )
            for decl_name in local_classicals:
                if decl_name in self.classical_vars:
                    self.classical_vars.pop(decl_name)

        elif isinstance(node, For):
            for b_node in node.body:
                self._check_node(b_node)

        elif isinstance(node, Ifq):
            self._assert_active(node.cond.name)

            # Validate body block contents recursively (no measurements, no classical, no non-unitary ops)
            def validate_ifq_body(nodes):
                for sub_node in nodes:
                    if isinstance(sub_node, Measure):
                        raise LinearTypeError("Physical safety violation: Measurement is not allowed inside a quantum conditional block.")
                    if isinstance(sub_node, ClassicalVariable):
                        raise LinearTypeError("Physical safety violation: Classical variables cannot be declared inside a quantum conditional block.")
                    if isinstance(sub_node, (QIntDiv, QIntMod)):
                        raise LinearTypeError(
                            f"Physical safety violation: Non-unitary operation {type(sub_node).__name__} "
                            f"is not allowed inside a quantum conditional block."
                        )
                    if isinstance(sub_node, Scope):
                        validate_ifq_body(sub_node.body)
                    if isinstance(sub_node, For):
                        validate_ifq_body(sub_node.body)
                    if isinstance(sub_node, Ifq):
                        validate_ifq_body(sub_node.then_body.body)
                        validate_ifq_body(sub_node.else_body.body)

            validate_ifq_body(node.then_body.body)
            validate_ifq_body(node.else_body.body)

            # Check both bodies with the condition active as a const control
            self.active_controls.append(node.cond)
            try:
                self._check_node(node.then_body)
                self._check_node(node.else_body)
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


def is_same_target(t1, t2) -> bool:
    if isinstance(t1, QintBitRef) and isinstance(t2, QintBitRef):
        parent1 = getattr(t1, "parent", t1.name)
        parent2 = getattr(t2, "parent", t2.name)
        parent_match = (parent1 is parent2) if not (isinstance(parent1, str) or isinstance(parent2, str)) else (parent1 == parent2)
        return parent_match and t1.bit_idx == t2.bit_idx
    if type(t1) is type(t2):
        return t1 is t2
    return False


def optimize_list(nodes: List[ASTNode]) -> List[ASTNode]:
    optimized_body: List[ASTNode] = []

    for node in nodes:
        if isinstance(node, Scope):
            optimized_body.append(type(node)(optimize_list(node.body)))
            continue
        elif isinstance(node, For):
            cloned_for = object.__new__(type(node))
            cloned_for.iterable = list(node.iterable)
            cloned_for.body_callable = node.body_callable
            cloned_for.body = optimize_list(node.body)
            optimized_body.append(cloned_for)
            continue
        elif isinstance(node, Ifq):
            optimized_body.append(
                Ifq(
                    node.cond,
                    type(node.then_body)(optimize_list(node.then_body.body)),
                    type(node.else_body)(optimize_list(node.else_body.body)),
                )
            )
            continue

        if not optimized_body:
            optimized_body.append(node)
            continue

        prev = optimized_body[-1]

        # Hadamard cancellation: H . H = I on the exact same qubit/register location
        if isinstance(node, Hadamard) and isinstance(prev, Hadamard):
            if is_same_target(node.target, prev.target) and node.mask == prev.mask:
                optimized_body.pop()
                target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                print(f"⚡ Optimizer: Canceled consecutive H gates on '{target_str}'")
                continue

        # XGate cancellation: X . X = I on the exact same qubit/register location
        if isinstance(node, XGate) and isinstance(prev, XGate):
            if is_same_target(node.target, prev.target) and node.mask == prev.mask:
                optimized_body.pop()
                target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                print(f"⚡ Optimizer: Canceled consecutive X gates on '{target_str}'")
                continue

        # YGate cancellation: Y . Y = I
        if isinstance(node, YGate) and isinstance(prev, YGate):
            if is_same_target(node.target, prev.target) and node.mask == prev.mask:
                optimized_body.pop()
                target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                print(f"⚡ Optimizer: Canceled consecutive Y gates on '{target_str}'")
                continue

        # ZGate cancellation: Z . Z = I
        if isinstance(node, ZGate) and isinstance(prev, ZGate):
            if is_same_target(node.target, prev.target) and node.mask == prev.mask:
                optimized_body.pop()
                target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                print(f"⚡ Optimizer: Canceled consecutive Z gates on '{target_str}'")
                continue

        # PhaseGate merging and cancellation
        if isinstance(node, PhaseGate) and isinstance(prev, PhaseGate):
            if is_same_target(node.target, prev.target) and node.mask == prev.mask:
                optimized_body.pop()
                new_phi = prev.phi + node.phi
                if abs(new_phi) < 1e-9:
                    target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                    print(f"⚡ Optimizer: Canceled consecutive Phase gates on '{target_str}' (total rotation angle ~ 0)")
                else:
                    merged_node = PhaseGate(node.target, new_phi, node.mask)
                    optimized_body.append(merged_node)
                    target_str = f"{node.target}" if node.mask is None else f"{node.target} with mask {bin(node.mask)}"
                    print(f"⚡ Optimizer: Merged consecutive Phase gates on '{target_str}' into a single PhaseGate of angle {new_phi}")
                continue

        # SwapGate cancellation: SWAP . SWAP = I
        if isinstance(node, SwapGate) and isinstance(prev, SwapGate):
            match1 = (is_same_target(node.q1, prev.q1) and is_same_target(node.q2, prev.q2))
            match2 = (is_same_target(node.q1, prev.q2) and is_same_target(node.q2, prev.q1))
            if match1 or match2:
                optimized_body.pop()
                print(f"⚡ Optimizer: Canceled consecutive SWAP gates between '{node.q1}' and '{node.q2}'")
                continue

        optimized_body.append(node)

    return optimized_body


class GateOptimizer:
    """
    Compilation pass that optimizes the instruction stream:
    - Cancels consecutive Hadamard gates on the same physical qubit.
    - Cancels consecutive Pauli-X gates on the same physical qubit.
    """
    @staticmethod
    def optimize(program: Program) -> Program:
        return Program(optimize_list(program.body))
