"""
Multi-qubit state-vector quantum simulator for Qute.
"""

from typing import List, Dict, Union
import numpy as np
from language import (
    Qbool, Qint, ClassicalVariable, Hadamard, XGate, CNOT, 
    QIntAdd, Measure, Program, QubitReference, QFT, QFTInverse, QModExp, Uncompute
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
                elif isinstance(node, Uncompute):
                    allocate_variables(node.body)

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
                if isinstance(node, (Qbool, Qint, ClassicalVariable)):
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

                elif isinstance(node, QIntAdd):
                    self._apply_qint_addition(node.target.name, node.value)

                elif isinstance(node, QFT):
                    self._apply_qft(node.target.name, inverse=False)

                elif isinstance(node, QFTInverse):
                    self._apply_qft(node.target.name, inverse=True)

                elif isinstance(node, QModExp):
                    self._apply_qmod_exp(node.target.name, node.exponent.name, node.base, node.modulus)

                elif isinstance(node, Uncompute):
                    # Execute forward operations
                    execute_nodes(node.body)
                    # Execute inverses of state-changing operations in reverse order
                    state_nodes = [
                        n for n in node.body 
                        if not isinstance(n, (Qbool, Qint, ClassicalVariable))
                    ]
                    for n in reversed(state_nodes):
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

    def _apply_single_qubit_gate(self, gate_matrix: np.ndarray, target_idx: int) -> None:
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        # Swap target axis to the leading dimension, apply matrix product, swap back
        reshaped = np.swapaxes(reshaped, 0, target_idx)
        transformed = np.tensordot(gate_matrix, reshaped, axes=(1, 0))
        reshaped = np.swapaxes(transformed, 0, target_idx)

        self.state = reshaped.flatten(order='F')

    def _apply_cnot(self, ctrl_idx: int, tgt_idx: int) -> None:
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        # CNOT updates state indices where control qubit is |1> (index 1 on ctrl_idx axis)
        indexer = [slice(None)] * self.num_qubits
        indexer[ctrl_idx] = 1

        target_slice = reshaped[tuple(indexer)]
        
        # Calculate relative axis position after removing control dimension
        rel_tgt_idx = tgt_idx if tgt_idx < ctrl_idx else tgt_idx - 1
        
        # Swap indices 0 and 1 along the target axis
        target_slice_swapped = np.swapaxes(target_slice, 0, rel_tgt_idx)
        target_slice_swapped[[0, 1]] = target_slice_swapped[[1, 0]]
        
        reshaped[tuple(indexer)] = np.swapaxes(target_slice_swapped, 0, rel_tgt_idx)
        self.state = reshaped.flatten(order='F')

    def _apply_qint_addition(self, target_name: str, value: int) -> None:
        """
        Simulates modular addition directly on arbitrary registers.
        Re-shapes and transposes the register qubits to the front, rolls amplitudes, 
        and transposes back. Correctly maintains entanglement with other qubits!
        """
        indices = self.var_to_indices[target_name]
        n = len(indices)
        
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        # Define axis transposition: target qubits to the front, followed by remaining qubits
        target_axes = tuple(indices)
        other_axes = tuple(i for i in range(self.num_qubits) if i not in indices)
        new_axes = target_axes + other_axes
        
        transposed = np.transpose(reshaped, new_axes)
        
        # Flatten target axes, preserving remaining qubits in the other dimensions
        reshaped_transposed = transposed.reshape((2**n, 2**(self.num_qubits - n)), order='F')
        
        # Roll state amplitudes down along the target axis to implement modular addition:
        # |x> -> |(x + value) mod 2^n>
        shifted = np.roll(reshaped_transposed, shift=value, axis=0)
        
        # Restore multidimensional dimensions
        restored = shifted.reshape([2] * self.num_qubits, order='F')
        
        # Inverse transpose to return to original global qubit index order
        inv_axes = np.argsort(new_axes)
        final_tensor = np.transpose(restored, inv_axes)
        
        self.state = final_tensor.flatten(order='F')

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
        """
        Simulates standard register-wide QFT / QFTInverse directly at the state amplitude level.
        Uses highly optimized NumPy FFT operations. Correctly handles multi-qubit entanglement!
        """
        indices = self.var_to_indices[target_name]
        n = len(indices)
        
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        # Transpose target axes to the front
        target_axes = tuple(indices)
        other_axes = tuple(i for i in range(self.num_qubits) if i not in indices)
        new_axes = target_axes + other_axes
        
        transposed = np.transpose(reshaped, new_axes)
        
        # Flatten target axes
        reshaped_transposed = transposed.reshape((2**n, 2**(self.num_qubits - n)), order='F')
        
        # Apply FFT along the first axis:
        # QFT(v) = IFFT(v) * sqrt(2^n)
        # QFTInverse(v) = FFT(v) / sqrt(2^n)
        if inverse:
            transformed = np.fft.fft(reshaped_transposed, axis=0) / np.sqrt(2**n)
        else:
            transformed = np.fft.ifft(reshaped_transposed, axis=0) * np.sqrt(2**n)
            
        # Restore shape and indices order
        restored = transformed.reshape([2] * self.num_qubits, order='F')
        inv_axes = np.argsort(new_axes)
        final_tensor = np.transpose(restored, inv_axes)
        
        self.state = final_tensor.flatten(order='F')

    def _apply_qmod_exp(self, target_name: str, exponent_name: str, base: int, modulus: int) -> None:
        """
        Simulates modular exponentiation: |x>|y> -> |x>|(y * base^x) mod modulus>
        Uses index-permutation state vector math.
        """
        indices_y = self.var_to_indices[target_name]
        indices_x = self.var_to_indices[exponent_name]
        
        n_y = len(indices_y)
        n_x = len(indices_x)
        
        shape = [2] * self.num_qubits
        reshaped = self.state.reshape(shape, order='F')

        # Transpose target y and exponent x to the front, followed by remaining axes
        target_axes = tuple(indices_y) + tuple(indices_x)
        other_axes = tuple(i for i in range(self.num_qubits) if i not in indices_y and i not in indices_x)
        new_axes = target_axes + other_axes
        
        transposed = np.transpose(reshaped, new_axes)
        
        # Reshape to (2**n_y, 2**n_x, remaining)
        T = transposed.reshape((2**n_y, 2**n_x, 2**(self.num_qubits - n_y - n_x)), order='F')
        new_T = np.zeros_like(T)
        
        # Apply permutation mapping for each exponent value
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
            
        # Restore multi-dimensional shape and axes order
        restored = new_T.reshape([2] * self.num_qubits, order='F')
        inv_axes = np.argsort(new_axes)
        final_tensor = np.transpose(restored, inv_axes)
        
        self.state = final_tensor.flatten(order='F')
