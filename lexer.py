"""
Handcrafted Lexer for the standalone Qute language.
"""

from typing import List, NamedTuple, Optional


class TokenType:
    IDENTIFIER = "IDENTIFIER"
    INTEGER = "INTEGER"
    BOOLEAN = "BOOLEAN"
    ALL = "ALL"
    QBOOL = "QBOOL"
    QINT = "QINT"
    CBOOL = "CBOOL"
    CINT = "CINT"
    IFQ = "IFQ"
    ELSE = "ELSE"
    DEF = "DEF"
    FOR = "FOR"
    IN = "IN"
    RANGE = "RANGE"
    COLON = "COLON"
    ASSIGN = "ASSIGN"
    LARROW = "LARROW"
    NEGATE = "NEGATE"
    ADD_ASSIGN = "ADD_ASSIGN"
    SUB_ASSIGN = "SUB_ASSIGN"
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    LBRACKET = "LBRACKET"  # <
    RBRACKET = "RBRACKET"  # >
    LSQUARE = "LSQUARE"    # [
    RSQUARE = "RSQUARE"    # ]
    DOT = "DOT"
    COMMA = "COMMA"
    NEWLINE = "NEWLINE"
    INDENT = "INDENT"
    DEDENT = "DEDENT"
    EOF = "EOF"


class Token(NamedTuple):
    type: str
    value: str
    line: int
    column: int

    def __repr__(self) -> str:
        return f"Token({self.type}, {repr(self.value)}, line={self.line}, col={self.column})"


class LexerError(SyntaxError):
    def __init__(self, message: str, line: int, column: int):
        super().__init__(f"Lexical Error at line {line}, column {column}: {message}")
        self.line = line
        self.column = column


class Lexer:
    KEYWORDS = {
        "ifq": TokenType.IFQ,
        "else": TokenType.ELSE,
        "def": TokenType.DEF,
        "for": TokenType.FOR,
        "in": TokenType.IN,
        "range": TokenType.RANGE,
        "qbool": TokenType.QBOOL,
        "qint": TokenType.QINT,
        "cbool": TokenType.CBOOL,
        "cint": TokenType.CINT,
        "true": TokenType.BOOLEAN,
        "false": TokenType.BOOLEAN,
        "all": TokenType.ALL,
    }

    def __init__(self, source: str):
        self.source = source
        self.tokens: List[Token] = []
        self.indent_stack = [0]
        self.tokenize()

    def tokenize(self):
        lines = self.source.splitlines()

        for line_num, raw_line in enumerate(lines, 1):
            stripped = raw_line.strip()
            # Skip empty lines and comment-only lines
            if not stripped or stripped.startswith("#"):
                continue

            # Calculate leading spaces/tabs
            leading_whitespace = 0
            for char in raw_line:
                if char == " ":
                    leading_whitespace += 1
                elif char == "\t":
                    leading_whitespace += 4
                else:
                    break

            # Handle indentations
            if leading_whitespace > self.indent_stack[-1]:
                self.indent_stack.append(leading_whitespace)
                self.tokens.append(Token(TokenType.INDENT, " " * leading_whitespace, line_num, 1))
            elif leading_whitespace < self.indent_stack[-1]:
                while leading_whitespace < self.indent_stack[-1]:
                    self.indent_stack.pop()
                    self.tokens.append(Token(TokenType.DEDENT, "", line_num, 1))
                if leading_whitespace != self.indent_stack[-1]:
                    raise LexerError("Indentation mismatch", line_num, leading_whitespace + 1)

            # Tokenize the line content
            self._lex_line(raw_line, leading_whitespace, line_num)

        # Clear remaining indentations at EOF
        while len(self.indent_stack) > 1:
            self.indent_stack.pop()
            self.tokens.append(Token(TokenType.DEDENT, "", len(lines) + 1, 1))

        self.tokens.append(Token(TokenType.EOF, "", len(lines) + 1, 1))

    def _lex_line(self, line: str, start_col: int, line_num: int):
        i = start_col
        n = len(line)

        while i < n:
            char = line[i]

            # Skip spaces
            if char.isspace():
                i += 1
                continue

            # Stop scanning if comment starts mid-line
            if char == "#":
                break

            # Two-character operators
            if i + 1 < n:
                two_chars = line[i : i + 2]
                if two_chars == "<-":
                    self.tokens.append(Token(TokenType.LARROW, "<-", line_num, i + 1))
                    i += 2
                    continue
                elif two_chars == "+=":
                    self.tokens.append(Token(TokenType.ADD_ASSIGN, "+=", line_num, i + 1))
                    i += 2
                    continue
                elif two_chars == "-=":
                    self.tokens.append(Token(TokenType.SUB_ASSIGN, "-=", line_num, i + 1))
                    i += 2
                    continue

            # Single-character operators/delimiters
            if char == "=":
                self.tokens.append(Token(TokenType.ASSIGN, "=", line_num, i + 1))
                i += 1
                continue
            elif char == "!":
                self.tokens.append(Token(TokenType.NEGATE, "!", line_num, i + 1))
                i += 1
                continue
            elif char == ":":
                self.tokens.append(Token(TokenType.COLON, ":", line_num, i + 1))
                i += 1
                continue
            elif char == "(":
                self.tokens.append(Token(TokenType.LPAREN, "(", line_num, i + 1))
                i += 1
                continue
            elif char == ")":
                self.tokens.append(Token(TokenType.RPAREN, ")", line_num, i + 1))
                i += 1
                continue
            elif char == "<":
                self.tokens.append(Token(TokenType.LBRACKET, "<", line_num, i + 1))
                i += 1
                continue
            elif char == ">":
                self.tokens.append(Token(TokenType.RBRACKET, ">", line_num, i + 1))
                i += 1
                continue
            elif char == "[":
                self.tokens.append(Token(TokenType.LSQUARE, "[", line_num, i + 1))
                i += 1
                continue
            elif char == "]":
                self.tokens.append(Token(TokenType.RSQUARE, "]", line_num, i + 1))
                i += 1
                continue
            elif char == ".":
                self.tokens.append(Token(TokenType.DOT, ".", line_num, i + 1))
                i += 1
                continue
            elif char == ",":
                self.tokens.append(Token(TokenType.COMMA, ",", line_num, i + 1))
                i += 1
                continue

            # Identifiers and keywords
            if char.isalpha() or char == "_":
                start = i
                while i < n and (line[i].isalnum() or line[i] == "_"):
                    i += 1
                val = line[start:i]
                t_type = self.KEYWORDS.get(val, TokenType.IDENTIFIER)
                self.tokens.append(Token(t_type, val, line_num, start + 1))
                continue

            # Number literals
            if char.isdigit():
                start = i
                while i < n and line[i].isdigit():
                    i += 1
                val = line[start:i]
                self.tokens.append(Token(TokenType.INTEGER, val, line_num, start + 1))
                continue

            raise LexerError(f"Unexpected character: '{char}'", line_num, i + 1)

        # Append NEWLINE at end of content line
        self.tokens.append(Token(TokenType.NEWLINE, "\n", line_num, n + 1))
