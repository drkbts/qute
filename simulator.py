"""
Multi-qubit state-vector quantum simulator for Qute.
"""

from typing import List, Dict, Union, Tuple
import numpy as np
from language import (
    Qbool, Qint, ClassicalVariable, Hadamard, XGate, CNOT,
    QIntAdd, Measure, Program, QubitReference, QFT, QFTInverse, QModExp, Ifq, Scope, For
)
from passes import get_inverse


class QuantumSimulator:
    """
    A simulator that compiles high-level AST actions to multi-dimensional
    state-vector operations. Maps high-level variables (qbool, qint) to slices
    of the underlying system qubits.
    """
    def __init__(self):
        # Maps variable name to a list of its assigned physical qubit indices
        self.var_to_indices: Dict[str, List[int]] = {}
        self.num_qubits = 0
        self.state: np.ndarray = np.array([1.0], dtype=np.complex128)
        self.active_controls: List[Tuple[int, int]] = []

    def run(self, program: Program) -> Dict[str, Union[bool, int]]:
        measurement_results: Dict[str, Union[bool, int]] = {}

        # 1. Map variables recursively to absolute qubit indexes
        def allocate_variables(nodes):
            for node in nodes:
                if isinstance(node, Qbool):
                    self.var_to_indices[node.name] = [self.num_qubits]
                    self.num_qubits += 1
                elif isinstance(node, Qint):
                    self.var_to_indices[node.name] = list(range(self.num_qubits, self.num_qubits + node.size))
                    self.num_qubits += node.size
                elif isinstance(node, Scope):
                    allocate_variables(node.body)
                elif isinstance(node, For):
                    allocate_variables(node.body)
                elif isinstance(node, Ifq):
                    allocate_variables(node.then_body.body)
                    allocate_variables(node.else_body.body)

        allocate_variables(program.body)

        # Initialize the global state vector to |00...0>
        self.state = np.zeros(2**self.num_qubits, dtype=np.complex128)
        self.state[0] = 1.0

        # Reference gate matrices
        H_matrix = np.array([[1, 1], [1, -1]], dtype=np.complex128) / np.sqrt(2)
        X_matrix = np.array([[0, 1], [1, 0]], dtype=np.complex128)

        # 2. Sequential instruction execution
        def execute_nodes(nodes):
            for node in nodes:
                if isinstance(node, (Qbool, Qint)):
                    if hasattr(node, "init") and node.init != 0 and node.init is not False:
                        if isinstance(node, Qbool):
                            idx = self.var_to_indices[node.name][0]
                            if node.init == "all":
                                self._apply_single_qubit_gate(H_matrix, idx)
                            elif node.init:
                                self._apply_single_qubit_gate(X_matrix, idx)
                        elif isinstance(node, Qint):
                            indices = self.var_to_indices[node.name]
                            if node.init == "all":
                                for idx in indices:
                                    self._apply_single_qubit_gate(H_matrix, idx)
                            elif isinstance(node.init, int):
                                for bit_pos, idx in enumerate(indices):
                                    if (node.init >> bit_pos) & 1:
                                        self._apply_single_qubit_gate(X_matrix, idx)
                    continue

                elif isinstance(node, ClassicalVariable):
                    continue

                elif isinstance(node, Hadamard):
                    for idx in self._resolve_physical_indices(node.target, node.mask):
                        self._apply_single_qubit_gate(H_matrix, idx)

                elif isinstance(node, XGate):
                    for idx in self._resolve_physical_indices(node.target, node.mask):
                        self._apply_single_qubit_gate(X_matrix, idx)

                elif isinstance(node, CNOT):
                    ctrl_idx = self._resolve_physical_index(node.control)
                    tgt_idx = self._resolve_physical_index(node.target)
                    self._apply_cnot(ctrl_idx, tgt_idx)

                elif isinstance(node, Ifq):
                    ctrl_idx = self._resolve_physical_index(node.cond)
                    # Then branch
                    self.active_controls.append((ctrl_idx, 1))
                    execute_nodes([node.then_body])
                    self.active_controls.pop()
                    # Else branch
                    if node.else_body and node.else_body.body:
                        self.active_controls.append((ctrl_idx, 0))
                        execute_nodes([node.else_body])
                        self.active_controls.pop()

                elif isinstance(node, QIntAdd):
                    self._apply_qint_addition(node.target.name, node.value)

                elif isinstance(node, QFT):
                    self._apply_qft(node.target.name, inverse=False)

                elif isinstance(node, QFTInverse):
                    self._apply_qft(node.target.name, inverse=True)

                elif isinstance(node, QModExp):
                    self._apply_qmod_exp(node.target.name, node.exponent.name, node.base, node.modulus)

                elif isinstance(node, For):
                    execute_nodes(node.body)

                elif isinstance(node, Scope):
                    # 1. Identify local declarations in body
                    local_decls = set(
                        b_node.name for b_node in node.body
                        if isinstance(b_node, (Qbool, Qint))
                    )

                    # 2. Execute forward operations
                    execute_nodes(node.body)

                    # 3. Helper to recursively identify crossing/external operations
                    def is_crossing_operation(n, local_decs):
                        if isinstance(n, (Qbool, Qint, ClassicalVariable)):
                            return False
                        if isinstance(n, Scope):
                            return any(is_crossing_operation(sub, local_decs) for sub in n.body)
                        if isinstance(n, For):
                            return any(is_crossing_operation(sub, local_decs) for sub in n.body)
                        if isinstance(n, Ifq):
                            return (
                                is_crossing_operation(n.then_body, local_decs) or
                                is_crossing_operation(n.else_body, local_decs)
                            )
                        if hasattr(n, "target"):
                            target_name = n.target.name
                            if target_name not in local_decs:
                                return True
                        return False

                    # 4. Identify non-crossing state-changing operations in reverse order
                    state_nodes = [
                        n for n in node.body
                        if not isinstance(n, (Qbool, Qint, ClassicalVariable))
                    ]
                    local_state_nodes = [
                        n for n in state_nodes
                        if not is_crossing_operation(n, local_decls)
                    ]

                    # 5. Automatically execute mathematical inverses of local computations
                    for n in reversed(local_state_nodes):
                        inv_node = get_inverse(n)
                        execute_nodes([inv_node])

                elif isinstance(node, Measure):
                    indices = self.var_to_indices[node.target.name]
                    if len(indices) == 1:
                        # Measure a single qbool
                        measurement_results[node.dest_var.name] = self._measure_qubit(indices[0])
                    else:
                        # Measure entire qint register sequentially (LSB to MSB) and compute classical integer
                        register_val = 0
                        for bit_position, qubit_idx in enumerate(indices):
                            bit_outcome = self._measure_qubit(qubit_idx)
                            if bit_outcome:
                                register_val += (2**bit_position)
                        measurement_results[node.dest_var.name] = register_val

        execute_nodes(program.body)
        return measurement_results

    def _resolve_physical_index(self, ref: QubitReference) -> int:
        indices = self.var_to_indices[ref.name]
        if ref.bit_idx is None:
            return indices[0]
        return indices[ref.bit_idx]

    def _resolve_physical_indices(self, target: Union[QubitReference, Qint], mask: int = None) -> List[int]:
        if isinstance(target, QubitReference):
            indices = self.var_to_indices[target.name]
            if target.bit_idx is None:
                return [indices[0]]
            return [indices[target.bit_idx]]
        else:
            indices = self.var_to_indices[target.name]
            if mask is None:
                return indices
            selected = []
            for i in range(target.size):
                if (mask >> i) & 1:
                    selected.append(indices[i])
            return selected

    def _apply_on_slice(self, target_indices: List[int], op_func) -> None:
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        if self.active_controls:
            indexer = [slice(None)] * self.num_qubits
            for ctrl, val in self.active_controls:
                indexer[ctrl] = val

            target_slice = reshaped[tuple(indexer)]
            control_indices = [ctrl for ctrl, _ in self.active_controls]
            rel_indices = [idx - sum(1 for ctrl in control_indices if ctrl < idx) for idx in target_indices]
            n_slice_qubits = self.num_qubits - len(self.active_controls)

            updated_slice = op_func(target_slice, rel_indices, n_slice_qubits)
            reshaped[tuple(indexer)] = updated_slice
        else:
            updated = op_func(reshaped, target_indices, self.num_qubits)
            reshaped = updated

        self.state = reshaped.flatten(order='F')

    def _apply_single_qubit_gate(self, gate_matrix: np.ndarray, target_idx: int) -> None:
        def op(tensor, rel_indices, n_qubits):
            rel_tgt = rel_indices[0]
            swapped = np.swapaxes(tensor, 0, rel_tgt)
            transformed = np.tensordot(gate_matrix, swapped, axes=(1, 0))
            return np.swapaxes(transformed, 0, rel_tgt)

        self._apply_on_slice([target_idx], op)

    def _apply_cnot(self, ctrl_idx: int, tgt_idx: int) -> None:
        # CNOT is simulated as a controlled-XGate on tgt_idx controlled by ctrl_idx
        X_matrix = np.array([[0, 1], [1, 0]], dtype=np.complex128)
        self.active_controls.append((ctrl_idx, 1))
        try:
            self._apply_single_qubit_gate(X_matrix, tgt_idx)
        finally:
            self.active_controls.pop()

    def _apply_qint_addition(self, target_name: str, value: int) -> None:
        indices = self.var_to_indices[target_name]
        n = len(indices)

        def op(tensor, rel_indices, n_qubits):
            target_axes = tuple(rel_indices)
            other_axes = tuple(i for i in range(n_qubits) if i not in rel_indices)
            new_axes = target_axes + other_axes

            transposed = np.transpose(tensor, new_axes)
            reshaped_transposed = transposed.reshape((2**n, 2**(n_qubits - n)), order='F')
            shifted = np.roll(reshaped_transposed, shift=value, axis=0)
            restored = shifted.reshape([2] * n_qubits, order='F')
            inv_axes = np.argsort(new_axes)
            return np.transpose(restored, inv_axes)

        self._apply_on_slice(indices, op)

    def _measure_qubit(self, target_idx: int) -> bool:
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        # Retrieve absolute probability of the |1> state for the target qubit
        indexer_0 = [slice(None)] * self.num_qubits
        indexer_0[target_idx] = 0
        prob_0 = np.sum(np.abs(reshaped[tuple(indexer_0)]) ** 2)

        # Draw probabilistic outcome
        outcome = np.random.rand() > prob_0

        # Collapse the state vector
        collapsed_indexer = [slice(None)] * self.num_qubits
        collapsed_indexer[target_idx] = int(outcome)

        # Zero out the non-collapsed branch
        non_collapsed_indexer = [slice(None)] * self.num_qubits
        non_collapsed_indexer[target_idx] = 1 - int(outcome)
        reshaped[tuple(non_collapsed_indexer)] = 0.0

        # Re-normalize state vector
        norm = np.linalg.norm(reshaped)
        if norm > 0:
            reshaped /= norm

        self.state = reshaped.flatten(order='F')
        return bool(outcome)

    def _apply_qft(self, target_name: str, inverse: bool) -> None:
        indices = self.var_to_indices[target_name]
        n = len(indices)

        def op(tensor, rel_indices, n_qubits):
            target_axes = tuple(rel_indices)
            other_axes = tuple(i for i in range(n_qubits) if i not in rel_indices)
            new_axes = target_axes + other_axes

            transposed = np.transpose(tensor, new_axes)
            reshaped_transposed = transposed.reshape((2**n, 2**(n_qubits - n)), order='F')

            if inverse:
                transformed = np.fft.fft(reshaped_transposed, axis=0) / np.sqrt(2**n)
            else:
                transformed = np.fft.ifft(reshaped_transposed, axis=0) * np.sqrt(2**n)

            restored = transformed.reshape([2] * n_qubits, order='F')
            inv_axes = np.argsort(new_axes)
            return np.transpose(restored, inv_axes)

        self._apply_on_slice(indices, op)

    def _apply_qmod_exp(self, target_name: str, exponent_name: str, base: int, modulus: int) -> None:
        indices_y = self.var_to_indices[target_name]
        indices_x = self.var_to_indices[exponent_name]

        n_y = len(indices_y)
        n_x = len(indices_x)

        def op(tensor, rel_indices, n_qubits):
            rel_indices_y = rel_indices[:n_y]
            rel_indices_x = rel_indices[n_y:]

            target_axes = tuple(rel_indices_y) + tuple(rel_indices_x)
            other_axes = tuple(i for i in range(n_qubits) if i not in rel_indices_y and i not in rel_indices_x)
            new_axes = target_axes + other_axes

            transposed = np.transpose(tensor, new_axes)
            T = transposed.reshape((2**n_y, 2**n_x, 2**(n_qubits - n_y - n_x)), order='F')
            new_T = np.zeros_like(T)

            for k in range(2**n_x):
                factor = pow(base, k, modulus)
                perm = list(range(2**n_y))
                mapping = {}
                used = set()
                for j in range(modulus):
                    new_j = (j * factor) % modulus
                    mapping[j] = new_j
                    used.add(new_j)

                if len(used) == modulus:
                    for j in range(2**n_y):
                        if j in mapping:
                            perm[j] = mapping[j]

                new_T[perm, k, :] = T[:, k, :]

            restored = new_T.reshape([2] * n_qubits, order='F')
            inv_axes = np.argsort(new_axes)
            return np.transpose(restored, inv_axes)

        self._apply_on_slice(indices_y + indices_x, op)
