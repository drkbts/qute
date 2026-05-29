"""
Hello Random: A simple Qute example program.
Uses a single physical qubit (Qbool) repeatedly over multiple simulator runs to generate
an arbitrarily large sequence of random bits, avoiding exponential state-vector memory scaling.
"""

import sys
import os

# Ensure the parent directory is in the path so we can import the compiler
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from compiler import Program, Qbool, Cbool, ALL, Measure, LinearTypeChecker, QuantumSimulator


def sample_random_sequence(n: int):
    """
    Defines a single-qubit program, type-checks it, and simulates it n times.
    By executing the program iteratively, we reuse a single physical qubit
    (resetting it to |0> between runs) to safely generate an arbitrarily large
    sequence of random bits without exponential state-vector memory scaling.
    """
    print(f"Generating a sequence of {n} random bits by reusing a single Qbool...\n")

    # Construct the single-qubit QRNG program using uniform superposition initializer (ALL)
    bit_prog = Program([
        x := Qbool(ALL),
        res := Cbool(),

        Measure(x, res)
    ])

    # 1. Statically type-check the program once (guarantees safety & linear liveness)
    LinearTypeChecker().check(bit_prog)

    # 2. Simulate the program n times
    sequence = []
    for _ in range(n):
        sim = QuantumSimulator()
        outcomes = sim.run(bit_prog)
        sequence.append(outcomes["res"])

    print("\nGenerated Bits:")
    for i, val in enumerate(sequence):
        print(f"  Bit #{i+1:02d}: {val}")

    print(f"\nFinal Random Sequence: {sequence}")


if __name__ == "__main__":
    # Default to 10 samples if no argument is passed
    n = 10
    if len(sys.argv) > 1:
        try:
            n = int(sys.argv[1])
            if n <= 0:
                raise ValueError
        except ValueError:
            print("Usage: python3 hello_random.py [positive_integer_n]")
            sys.exit(1)

    sample_random_sequence(n)
