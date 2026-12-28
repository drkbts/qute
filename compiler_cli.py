"""
CLI Interface for compiling, type-checking, optimizing, and simulating Qute standalone programs.
"""

import sys
import os
from lexer import Lexer, LexerError
from parser import Parser, ParserError
from passes import LinearTypeChecker, GateOptimizer, LinearTypeError
from simulator import QuantumSimulator


def compile_and_simulate(filepath: str):
    if not os.path.exists(filepath):
        print(f"Error: File not found: {filepath}")
        sys.exit(1)

    print("==================================================")
    print("⚡ Qute Standalone Compiler")
    print(f"📖 Reading: {os.path.basename(filepath)}")
    print("==================================================")

    with open(filepath, "r") as f:
        source = f.read()

    try:
        # 1. Lexing
        print("🔍 Step 1: Lexical Analysis...")
        lexer = Lexer(source)

        # 2. Parsing
        print("🎛️ Step 2: Syntax Parsing...")
        parser = Parser(lexer.tokens)
        prog = parser.parse_program()

        # 3. Type Checking
        print("🛡️ Step 3: Linear Type Checking...")
        LinearTypeChecker().check(prog)
        print("  ✅ Linear type safety verified!")

        # 4. Gate Optimization
        print("⚡ Step 4: Gate Optimization...")
        prog = GateOptimizer.optimize(prog)

        # 5. Simulation
        print("🚀 Step 5: Simulation Execution...")
        sim = QuantumSimulator()
        outcomes = sim.run(prog)

        print("==================================================")
        print("🎉 Simulation Successful! Outcomes:")
        print("==================================================")
        for key, val in outcomes.items():
            print(f"  {key} = {val}")
        print("==================================================")

    except (LexerError, ParserError) as e:
        print("\n❌ Syntax/Parse Error:")
        print(e)
        sys.exit(1)
    except LinearTypeError as e:
        print("\n❌ Linear Type Error:")
        print(e)
        sys.exit(1)
    except Exception as e:
        print("\n❌ Execution Error:")
        print(e)
        sys.exit(1)


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 compiler_cli.py [filepath.qute]")
        sys.exit(1)

    compile_and_simulate(sys.argv[1])


if __name__ == "__main__":
    main()
