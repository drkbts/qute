"""
Qute Circuit Visualizer: Generates ASCII art and Mermaid diagrams
representing the quantum circuit layout of a parsed Program AST.
"""

from typing import List, Dict, Tuple, Union
from language import (
    Program, Qbool, Qint, QintBitRef, Hadamard, XGate, CNOT, Ifq, Scope, Measure,
    QFT, QFTInverse, QModExp, For, QubitReference,
    YGate, ZGate, PhaseGate, SwapGate
)

class CircuitMoment:
    """Represents a single logical time slice in a quantum circuit."""
    def __init__(self):
        # Maps wire name to gate info: (gate_type, control_wires, target_wires)
        # E.g. "H", "X", "●" (control), "M" (measure), "QFT", "mod_exp"
        self.operations: Dict[str, Tuple[str, List[str], List[str]]] = {}

class CircuitVisualizer:
    """Generates ASCII and Mermaid visual representations of Qute programs."""

    @staticmethod
    def _build_wires_and_moments(program: Program) -> Tuple[List[str], List[CircuitMoment]]:
        # 1. Gather all physical wires in order of declaration
        wires: List[str] = []
        wire_to_var: Dict[str, str] = {} # Maps wire name to parent variable name
        decl_to_wires: Dict[int, List[str]] = {}
        name_to_wires: Dict[str, List[str]] = {}
        seen_names_count: Dict[str, int] = {}

        def gather_wires(nodes):
            for node in nodes:
                if isinstance(node, Qbool):
                    seen_names_count[node.name] = seen_names_count.get(node.name, 0) + 1
                    count = seen_names_count[node.name]
                    unique_name = node.name if count == 1 else f"{node.name}#{count}"
                    wires.append(unique_name)
                    wire_to_var[unique_name] = node.name
                    decl_to_wires[id(node)] = [unique_name]
                    name_to_wires[node.name] = [unique_name]
                elif isinstance(node, Qint):
                    seen_names_count[node.name] = seen_names_count.get(node.name, 0) + 1
                    count = seen_names_count[node.name]
                    base_name = node.name if count == 1 else f"{node.name}#{count}"
                    reg_wires = []
                    for i in range(node.size):
                        w_name = f"{base_name}[{i}]"
                        wires.append(w_name)
                        wire_to_var[w_name] = node.name
                        reg_wires.append(w_name)
                    decl_to_wires[id(node)] = reg_wires
                    name_to_wires[node.name] = reg_wires
                elif isinstance(node, Scope):
                    gather_wires(node.body)
                elif isinstance(node, For):
                    gather_wires(node.body)
                elif isinstance(node, Ifq):
                    gather_wires(node.then_body.body)
                    if node.else_body:
                        gather_wires(node.else_body.body)

        gather_wires(program.body)

        # 2. Sequential traverse to build moments
        moments: List[CircuitMoment] = []
        active_controls: List[str] = [] # Stack of active control wires from Ifq

        def get_target_wires(target) -> List[str]:
            if isinstance(target, QintBitRef):
                parent = getattr(target, "parent", target.name)
                if isinstance(parent, str):
                    base_wires = name_to_wires.get(parent, [])
                else:
                    base_wires = decl_to_wires.get(id(parent), [])
                if base_wires and target.bit_idx < len(base_wires):
                    return [base_wires[target.bit_idx]]
                return []
            elif isinstance(target, (Qbool, Qint)):
                return decl_to_wires.get(id(target), [])
            elif isinstance(target, str):
                if target in name_to_wires:
                    return name_to_wires[target]
                return [w for w in wires if w.split('[')[0].split('#')[0] == target]
            return []

        def add_operation(gate_type: str, targets: List[str]):
            # Find the first moment where all targets and active controls are free
            target_set = set(targets) | set(active_controls)
            selected_moment = None
            for m in moments:
                if not (set(m.operations.keys()) & target_set):
                    selected_moment = m
                    break
            if selected_moment is None:
                selected_moment = CircuitMoment()
                moments.append(selected_moment)

            # Add operations
            for t in targets:
                selected_moment.operations[t] = (gate_type, list(active_controls), list(targets))
            for ctrl in active_controls:
                selected_moment.operations[ctrl] = ("●", [], list(targets))

        def traverse(nodes):
            for node in nodes:
                if isinstance(node, (Qbool, Qint)):
                    # Declaration: prepare basis state if initialized
                    if hasattr(node, "init") and node.init != 0 and node.init is not False:
                        targets = get_target_wires(node)
                        if node.init == "all":
                            add_operation("H", targets)
                        else:
                            add_operation("X", targets)
                elif isinstance(node, Hadamard):
                    targets = get_target_wires(node.target)
                    add_operation("H", targets)
                elif isinstance(node, XGate):
                    targets = get_target_wires(node.target)
                    add_operation("X", targets)
                elif isinstance(node, YGate):
                    targets = get_target_wires(node.target)
                    add_operation("Y", targets)
                elif isinstance(node, ZGate):
                    targets = get_target_wires(node.target)
                    add_operation("Z", targets)
                elif isinstance(node, PhaseGate):
                    targets = get_target_wires(node.target)
                    add_operation("P", targets)
                elif isinstance(node, SwapGate):
                    tgts1 = get_target_wires(node.q1)
                    tgts2 = get_target_wires(node.q2)
                    add_operation("x", tgts1 + tgts2)
                elif isinstance(node, CNOT):
                    ctrls = get_target_wires(node.control)
                    tgts = get_target_wires(node.target)
                    # Treat CNOT as a target X gate with control
                    active_controls.extend(ctrls)
                    try:
                        add_operation("X", tgts)
                    finally:
                        for _ in ctrls:
                            active_controls.pop()
                elif isinstance(node, Measure):
                    targets = get_target_wires(node.target)
                    add_operation("M", targets)
                elif isinstance(node, QFT):
                    targets = get_target_wires(node.target)
                    add_operation("QFT", targets)
                elif isinstance(node, QFTInverse):
                    targets = get_target_wires(node.target)
                    add_operation("QFT†", targets)
                elif isinstance(node, QModExp):
                    targets = get_target_wires(node.target)
                    add_operation("mod_exp", targets)
                elif isinstance(node, Scope):
                    traverse(node.body)
                elif isinstance(node, For):
                    traverse(node.body)
                elif isinstance(node, Ifq):
                    ctrls = get_target_wires(node.cond)
                    active_controls.extend(ctrls)
                    try:
                        traverse(node.then_body.body)
                    finally:
                        for _ in ctrls:
                            active_controls.pop()

        traverse(program.body)
        return wires, moments

    @staticmethod
    def draw(program: Program) -> str:
        """Generates a beautiful Unicode ASCII art circuit diagram."""
        wires, moments = CircuitVisualizer._build_wires_and_moments(program)
        if not wires:
            return "Empty quantum circuit (no active qubits)."

        # Calculate padding for wire names
        max_len = max(len(w) for w in wires)

        # Grid construction: each wire has a list of string segments
        # Segment width = 9 characters
        wire_segments: Dict[str, List[str]] = {w: [] for w in wires}

        # Intermediate connection vertical tracks between rows
        # E.g. to draw vertical control lines
        v_tracks: List[List[str]] = [[] for _ in range(len(wires) - 1)]

        for m_idx, m in enumerate(moments):
            # Track which columns need vertical connector lines
            # Mapping target row to control row
            active_vert_links: List[Tuple[int, int]] = []

            for w_idx, w in enumerate(wires):
                if w in m.operations:
                    op, ctrls, tgts = m.operations[w]
                    if op == "●":
                        segment = "───●───"
                    elif op == "M":
                        segment = "──[M]──"
                    elif op in ("H", "X", "Y", "Z", "P"):
                        segment = f"──[{op}]──"
                    elif op == "x":
                        segment = "───x───"
                    else:
                        # Large multi-qubit box label (truncate if too long)
                        label = op[:5]
                        segment = f"─[{label}]─"

                    # Track control links
                    all_related = ctrls + tgts
                    related_indices = [wires.index(r) for r in all_related if r in wires]
                    if related_indices:
                        min_idx = min(related_indices)
                        max_idx = max(related_indices)
                        active_vert_links.append((min_idx, max_idx))
                else:
                    segment = "───────"
                wire_segments[w].append(segment)

            # Draw vertical connectors for intermediate rows
            for row in range(len(wires) - 1):
                has_link = False
                for mn, mx in active_vert_links:
                    if mn <= row < mx:
                        has_link = True
                        break
                v_tracks[row].append("   │   " if has_link else "       ")

        # Assemble final output
        lines: List[str] = []
        for row in range(len(wires)):
            w = wires[row]
            # Print wire name with padding
            wire_line = f"{w:<{max_len}} : " + "─".join(wire_segments[w]) + "─"
            lines.append(wire_line)

            # Print intermediate vertical lines if not last row
            if row < len(wires) - 1:
                # Vertical line track offset by wire name padding + " : " (which is max_len + 3)
                v_line = " " * max_len + "   " + " ".join(v_tracks[row])
                lines.append(v_line)

        return "\n".join(lines)

    @staticmethod
    def to_mermaid(program: Program) -> str:
        """Generates a beautiful Markdown-compatible Mermaid flowchart representing the circuit."""
        wires, moments = CircuitVisualizer._build_wires_and_moments(program)
        if not wires:
            return "%%{init: { 'flowchart': { 'curve': 'step' } } }%%\nflowchart LR\n    empty[Empty Circuit]"

        mermaid_lines = [
            "%%{init: { 'flowchart': { 'curve': 'step' } } }%%",
            "flowchart LR",
            "    %% Style declarations",
            "    classDef gate fill:#2a9d8f,stroke:#264653,stroke-width:2px,color:#fff,rx:5px;",
            "    classDef ctrl fill:#e76f51,stroke:#264653,stroke-width:2px,color:#fff,rx:20px;",
            "    classDef meas fill:#e9c46a,stroke:#264653,stroke-width:2px,color:#000,rx:5px;",
            "    classDef wire fill:none,stroke:none;"
        ]

        # Keep track of node IDs on each wire
        # Maps wire -> current node ID
        wire_nodes: Dict[str, str] = {}
        node_counter = 0

        # Declare initial wire state nodes
        for w_idx, w in enumerate(wires):
            node_id = f"w_{w_idx}_init"
            mermaid_lines.append(f'    {node_id}["{w}"]:::wire')
            wire_nodes[w] = node_id

        # Render moments
        for m_idx, m in enumerate(moments):
            # Capture active control / target pairs to draw vertical link lines at end of moment
            vert_links: List[Tuple[str, str]] = []
            moment_nodes: Dict[str, str] = {}

            for w_idx, w in enumerate(wires):
                current_id = wire_nodes[w]
                if w in m.operations:
                    node_counter += 1
                    next_id = f"node_{node_counter}"

                    op, ctrls, tgts = m.operations[w]
                    if op == "●":
                        mermaid_lines.append(f'    {next_id}(("●")):::ctrl')
                    elif op == "x":
                        mermaid_lines.append(f'    {next_id}(("x")):::ctrl')
                    elif op == "M":
                        mermaid_lines.append(f'    {next_id}["M"]:::meas')
                    else:
                        mermaid_lines.append(f'    {next_id}["{op}"]:::gate')

                    # Connect sequentially along the wire
                    mermaid_lines.append(f"    {current_id} --> {next_id}")
                    wire_nodes[w] = next_id
                    moment_nodes[w] = next_id
                else:
                    # Draw a transparent wire connector segment if no gate is present in this moment
                    node_counter += 1
                    next_id = f"wire_seg_{node_counter}"
                    mermaid_lines.append(f'    {next_id}[" "]:::wire')
                    mermaid_lines.append(f"    {current_id} --> {next_id}")
                    wire_nodes[w] = next_id
                    moment_nodes[w] = next_id

            # Now add vertical links using the newly completed moment_nodes
            for w in wires:
                if w in m.operations:
                    op, ctrls, tgts = m.operations[w]
                    next_id = moment_nodes[w]
                    if op != "●":
                        for c in ctrls:
                            if c in moment_nodes:
                                vert_links.append((moment_nodes[c], next_id))
                        if op == "x":
                            for t in tgts:
                                if t != w and wires.index(t) > wires.index(w):
                                    if t in moment_nodes:
                                        vert_links.append((next_id, moment_nodes[t]))

            # Draw vertical link lines representing entanglement / control paths
            for src, dst in vert_links:
                mermaid_lines.append(f"    {src} -. Control .- {dst}")

        # Add terminal endpoints
        for w_idx, w in enumerate(wires):
            current_id = wire_nodes[w]
            node_counter += 1
            end_id = f"w_{w_idx}_end"
            mermaid_lines.append(f'    {end_id}[" "]:::wire')
            mermaid_lines.append(f"    {current_id} --> {end_id}")

        return "\n".join(mermaid_lines)
