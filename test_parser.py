"""
Unit tests for the standalone Qute Lexer & Parser.
"""

import unittest
from lexer import Lexer, TokenType, LexerError
from parser import Parser, ParserError
from passes import LinearTypeChecker, GateOptimizer
from simulator import QuantumSimulator
from language import ALL


class TestParser(unittest.TestCase):
    def test_lexer_basic(self):
        source = """
# This is a comment
ctrl: qbool = all
ifq ctrl:
    !target
"""
        lexer = Lexer(source)
        # Filter out NEWLINE for easier checking of standard tokens
        tokens = [t for t in lexer.tokens if t.type != TokenType.NEWLINE]

        self.assertEqual(tokens[0].type, TokenType.IDENTIFIER)
        self.assertEqual(tokens[0].value, "ctrl")
        self.assertEqual(tokens[1].type, TokenType.COLON)
        self.assertEqual(tokens[2].type, TokenType.QBOOL)
        self.assertEqual(tokens[3].type, TokenType.ASSIGN)
        self.assertEqual(tokens[4].type, TokenType.ALL)

        # Check INDENT and DEDENT
        self.assertEqual(tokens[5].type, TokenType.IFQ)
        self.assertEqual(tokens[6].type, TokenType.IDENTIFIER)
        self.assertEqual(tokens[7].type, TokenType.COLON)

        self.assertEqual(tokens[8].type, TokenType.INDENT)
        self.assertEqual(tokens[9].type, TokenType.NEGATE)
        self.assertEqual(tokens[10].type, TokenType.IDENTIFIER)

        self.assertEqual(tokens[11].type, TokenType.DEDENT)
        self.assertEqual(tokens[12].type, TokenType.EOF)

    def test_lexer_errors(self):
        with self.assertRaises(LexerError):
            Lexer("x: qint = $invalid")

        # Indentation mismatch raises error
        source = """
ifq ctrl:
    !target
  !mismatch
"""
        with self.assertRaises(LexerError):
            Lexer(source)

    def test_parser_bell_state(self):
        source = """
ctrl: qbool = all
target: qbool

res_c: cbool
res_t: cbool

ifq ctrl:
    !target

res_c <- ctrl
res_t <- target
"""
        lexer = Lexer(source)
        parser = Parser(lexer.tokens)
        prog = parser.parse_program()

        # Statically type check the parsed program
        LinearTypeChecker().check(prog)

        # Gate Optimization
        GateOptimizer().optimize(prog)

        # Simulate execution
        results = QuantumSimulator().run(prog)
        self.assertIn("res_c", results)
        self.assertIn("res_t", results)
        # Bell state verification: c1 and c2 are identical
        self.assertEqual(results["res_c"], results["res_t"])

    def test_parser_uncompute_scope(self):
        source = """
ctrl: qbool = all
target: qbool

res_c: cbool
res_t: cbool

ifq ctrl:
    temp: qbool = all
    ifq temp:
        !target

res_c <- ctrl
res_t <- target
"""
        lexer = Lexer(source)
        parser = Parser(lexer.tokens)
        prog = parser.parse_program()

        # Verify type-checker runs without error
        LinearTypeChecker().check(prog)

        # Verify simulator executes perfectly and handles implicit uncompute of 'temp'
        results = QuantumSimulator().run(prog)
        self.assertIn(results["res_c"], (True, False))
        self.assertIn(results["res_t"], (True, False))
        if results["res_t"]:
            self.assertTrue(results["res_c"])

    def test_parser_arithmetic_and_methods(self):
        source = """
x: qint<3> = 2
x += 3
x -= 1

y: qint<4> = 1
x_exp: qint<3> = all
y.mod_exp(base=7, exponent=x_exp, modulus=15)

res_x: cint
res_y: cint
res_exp: cint

res_x <- x
res_y <- y
res_exp <- x_exp
"""
        lexer = Lexer(source)
        parser = Parser(lexer.tokens)
        prog = parser.parse_program()

        LinearTypeChecker().check(prog)

    def test_compiler_facade(self):
        from compiler import QuteCompiler
        # Compile and run our standalone example bell_state.qute
        compiler = QuteCompiler()
        compiled = compiler.compile("examples/bell_state.qute")
        self.assertEqual(compiler.compiled_program, compiled)

        outcomes = compiled.run()
        self.assertIn("res_c", outcomes)
        self.assertIn("res_t", outcomes)
        self.assertIn(outcomes["res_c"], (True, False))
        self.assertIn(outcomes["res_t"], (True, False))
        if outcomes["res_t"]:
            self.assertTrue(outcomes["res_c"])

    def test_visualizer(self):
        from compiler import QuteCompiler
        compiler = QuteCompiler()
        compiled = compiler.compile("examples/bell_state.qute")
        self.assertEqual(compiler.compiled_program, compiled)

        # Test ASCII drawing
        ascii_art = compiled.draw()
        self.assertIn("ctrl", ascii_art)
        self.assertIn("target", ascii_art)
        self.assertIn("[H]", ascii_art)
        self.assertIn("[M]", ascii_art)

        # Test Mermaid generation
        mermaid_code = compiled.to_mermaid()
        self.assertIn("flowchart LR", mermaid_code)
        self.assertIn("classDef gate", mermaid_code)
        self.assertIn("ctrl", mermaid_code)
        self.assertIn("target", mermaid_code)


if __name__ == "__main__":
    unittest.main()
