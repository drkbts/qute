"""
Handcrafted Parser for the standalone Qute language.
Translates a stream of Qute tokens directly into Python Qute AST nodes.
"""

from typing import Dict, List, Optional, Union
from lexer import Token, TokenType
from language import (
    ASTNode, Qbool, Qint, QintBitRef, Cbool, Cint, ClassicalVariable,
    XGate, QIntAdd, Measure, QFT, QFTInverse, QModExp, Ifq, Scope, Program, ALL
)


class ParserError(SyntaxError):
    def __init__(self, message: str, token: Token):
        super().__init__(
            f"Parser Error at line {token.line}, column {token.column}: "
            f"{message} (Got token {token.type} with value {repr(token.value)})"
        )
        self.token = token


class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0
        self.symbols: Dict[str, ASTNode] = {}

    def error(self, message: str) -> ParserError:
        return ParserError(message, self.current_token())

    def current_token(self) -> Token:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return self.tokens[-1]

    def peek_token(self, offset: int = 1) -> Token:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def match(self, *types: str) -> bool:
        curr = self.current_token()
        if curr.type in types:
            self.pos += 1
            return True
        return False

    def consume(self, expected_type: str, err_msg: str) -> Token:
        curr = self.current_token()
        if curr.type == expected_type:
            self.pos += 1
            return curr
        raise self.error(err_msg)

    def parse_program(self) -> Program:
        body: List[ASTNode] = []
        while self.current_token().type != TokenType.EOF:
            # Skip empty newline tokens at global scope
            if self.match(TokenType.NEWLINE):
                continue
            stmt = self.parse_statement()
            if stmt:
                body.append(stmt)
        return Program(body)

    def parse_statement(self) -> Optional[ASTNode]:
        curr = self.current_token()

        # 1. INDENT / DEDENT check
        if curr.type in (TokenType.INDENT, TokenType.DEDENT):
            self.pos += 1
            return None

        # 2. Negation statement (!target)
        if self.match(TokenType.NEGATE):
            target = self.parse_target()
            self.consume(TokenType.NEWLINE, "Expected newline after statement")
            return XGate(target)

        # 3. Conditional execution (ifq)
        if self.match(TokenType.IFQ):
            cond = self.parse_target()
            self.consume(TokenType.COLON, "Expected ':' after ifq condition")
            self.consume(TokenType.NEWLINE, "Expected newline after ifq block header")
            then_body = self.parse_block()

            else_body = None
            # Lookahead past newlines for optional 'else:' block
            saved_pos = self.pos
            while self.current_token().type == TokenType.NEWLINE:
                self.pos += 1

            if self.match(TokenType.ELSE):
                self.consume(TokenType.COLON, "Expected ':' after else")
                self.consume(TokenType.NEWLINE, "Expected newline after else block header")
                else_body = self.parse_block()
            else:
                self.pos = saved_pos  # Restore if no else block

            return Ifq(cond, then_body, else_body)

        # 4. Built-in function calls (QFT, QFTInverse)
        if curr.type == TokenType.IDENTIFIER and curr.value in ("QFT", "QFTInverse"):
            func_name = curr.value
            self.pos += 1
            self.consume(TokenType.LPAREN, "Expected '(' after function name")
            arg_token = self.consume(TokenType.IDENTIFIER, "Expected register name in function call")
            self.consume(TokenType.RPAREN, "Expected ')' after argument")
            self.consume(TokenType.NEWLINE, "Expected newline after statement")

            reg = self.symbols.get(arg_token.value)
            if not reg or not isinstance(reg, Qint):
                raise ParserError(f"Function {func_name} expects a Qint register, got {arg_token.value}", arg_token)

            if func_name == "QFT":
                return QFT(reg)
            return QFTInverse(reg)

        # 5. Declarations, Measurements, and Inplace arithmetic
        if self.match(TokenType.IDENTIFIER):
            name_token = self.tokens[self.pos - 1]
            name = name_token.value

            # A. Declaration: name: type
            if self.match(TokenType.COLON):
                t_token = self.current_token()
                node = self.parse_declaration(name)
                self.symbols[name] = node
                self.consume(TokenType.NEWLINE, "Expected newline after declaration")
                return node

            # B. Measurement: name <- target
            if self.match(TokenType.LARROW):
                dest_var = self.symbols.get(name)
                if not dest_var or not isinstance(dest_var, ClassicalVariable):
                    raise ParserError(f"Measurement destination must be a classical variable, got {name}", name_token)

                target = self.parse_target()
                self.consume(TokenType.NEWLINE, "Expected newline after measurement")

                if isinstance(target, QintBitRef):
                    # We need a actual Qbool/Qint to measure, or we can look up parent register
                    parent_reg = self.symbols.get(target.name)
                    if not parent_reg or not isinstance(parent_reg, Qint):
                        raise ParserError(f"Cannot find parent register {target.name}", name_token)
                    # Measure parent with bit indexing handled dynamically in AST / linear checking
                    return Measure(parent_reg[target.bit_idx], dest_var)

                return Measure(target, dest_var)

            # C. Inplace Arithmetic: name += value or name -= value
            if self.match(TokenType.ADD_ASSIGN, TokenType.SUB_ASSIGN):
                op_token = self.tokens[self.pos - 1]
                val_token = self.consume(TokenType.INTEGER, "Expected integer value for inplace arithmetic")
                self.consume(TokenType.NEWLINE, "Expected newline after statement")

                reg = self.symbols.get(name)
                if not reg or not isinstance(reg, Qint):
                    raise ParserError(f"Inplace arithmetic target must be a Qint, got {name}", name_token)

                val = int(val_token.value)
                if op_token.type == TokenType.SUB_ASSIGN:
                    # In-place subtraction: |y> -> |y - val>. Represented as addition of -val!
                    val = -val

                return QIntAdd(reg, val)

            # D. Method Call: name.method(...)
            if self.match(TokenType.DOT):
                method_token = self.consume(TokenType.IDENTIFIER, "Expected method name after '.'")
                method_name = method_token.value

                self.consume(TokenType.LPAREN, "Expected '(' after method name")
                args = self.parse_arguments()
                self.consume(TokenType.RPAREN, "Expected ')' after arguments")
                self.consume(TokenType.NEWLINE, "Expected newline after method call")

                reg = self.symbols.get(name)
                if not reg or not isinstance(reg, Qint):
                    raise ParserError(f"Method target must be a Qint register, got {name}", name_token)

                if method_name == "mod_exp":
                    # Parse mod_exp arguments (supports both keyword and positional)
                    base = args.get("base", args.get("0"))
                    exponent_name = args.get("exponent", args.get("1"))
                    modulus = args.get("modulus", args.get("2"))

                    if base is None or exponent_name is None or modulus is None:
                        raise ParserError("mod_exp requires base, exponent, and modulus arguments", method_token)

                    exponent = self.symbols.get(exponent_name)
                    if not exponent or not isinstance(exponent, Qint):
                        raise ParserError(f"mod_exp exponent must be a Qint register, got {exponent_name}", method_token)

                    return QModExp(reg, exponent, int(base), int(modulus))

                raise ParserError(f"Unknown method '{method_name}' on Qint", method_token)

        raise self.error(f"Unexpected token in statement: {curr.type}")

    def parse_declaration(self, name: str) -> ASTNode:
        curr = self.current_token()
        if self.match(TokenType.QBOOL):
            init = 0
            if self.match(TokenType.ASSIGN):
                init_val = self.parse_initializer()
                if init_val == "all":
                    init = ALL
                elif init_val == "true":
                    init = True
                elif init_val == "false":
                    init = False
                else:
                    raise self.error("qbool initializer must be true, false, or all")
            return Qbool(name=name, init=init)

        elif self.match(TokenType.QINT):
            self.consume(TokenType.LBRACKET, "Expected '<' specifying qint size")
            size_token = self.consume(TokenType.INTEGER, "Expected integer for qint size")
            self.consume(TokenType.RBRACKET, "Expected '>' after qint size")

            init = 0
            if self.match(TokenType.ASSIGN):
                init_val = self.parse_initializer()
                if init_val == "all":
                    init = ALL
                else:
                    try:
                        init = int(init_val)
                    except ValueError:
                        raise self.error("qint initializer must be an integer or all")
            return Qint(name=name, size=int(size_token.value), init=init)

        elif self.match(TokenType.CBOOL):
            return Cbool(name=name)

        elif self.match(TokenType.CINT):
            return Cint(name=name)

        raise self.error("Unknown type in declaration. Expected qbool, qint, cbool, or cint")

    def parse_initializer(self) -> str:
        curr = self.current_token()
        if self.match(TokenType.BOOLEAN, TokenType.ALL, TokenType.INTEGER):
            return curr.value
        raise self.error("Expected initializer value (integer, boolean, or all)")

    def parse_target(self) -> Union[Qbool, Qint, QintBitRef]:
        name_token = self.consume(TokenType.IDENTIFIER, "Expected variable name")
        name = name_token.value

        reg = self.symbols.get(name)
        if not reg:
            raise ParserError(f"Undefined variable reference: {name}", name_token)

        if self.match(TokenType.LBRACKET):
            # Parse indexing: x[0]
            idx_token = self.consume(TokenType.INTEGER, "Expected bit index integer")
            self.consume(TokenType.RBRACKET, "Expected ']' after bit index")

            if not isinstance(reg, Qint):
                raise ParserError(f"Cannot index non-register type {type(reg)}", name_token)

            return QintBitRef(reg.name, int(idx_token.value))

        return reg

    def parse_block(self) -> Scope:
        body: List[ASTNode] = []
        self.consume(TokenType.INDENT, "Expected indentation starting block")

        while self.current_token().type != TokenType.DEDENT:
            if self.match(TokenType.NEWLINE):
                continue
            stmt = self.parse_statement()
            if stmt:
                body.append(stmt)

        self.consume(TokenType.DEDENT, "Expected dedent at end of block")
        return Scope(body)

    def parse_arguments(self) -> Dict[str, str]:
        args: Dict[str, str] = {}
        idx = 0

        while self.current_token().type != TokenType.RPAREN:
            # Skip commas
            self.match(TokenType.COMMA)

            # Check for keyword argument e.g. base=7
            if self.current_token().type == TokenType.IDENTIFIER and self.peek_token().type == TokenType.ASSIGN:
                key_token = self.consume(TokenType.IDENTIFIER, "Expected keyword argument name")
                self.consume(TokenType.ASSIGN, "Expected '='")

                curr = self.current_token()
                if self.match(TokenType.IDENTIFIER, TokenType.INTEGER):
                    args[key_token.value] = curr.value
                else:
                    raise self.error("Expected identifier or integer for keyword value")
            else:
                # Positional argument
                curr = self.current_token()
                if self.match(TokenType.IDENTIFIER, TokenType.INTEGER):
                    args[str(idx)] = curr.value
                    idx += 1
                else:
                    raise self.error("Expected identifier or integer for positional argument")

            # Skip commas
            self.match(TokenType.COMMA)

        return args
