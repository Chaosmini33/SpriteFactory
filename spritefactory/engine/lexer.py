"""Tokenizer for the SpriteScript (.spx) procedural sprite language."""

from __future__ import annotations

from dataclasses import dataclass


class SpriteSyntaxError(Exception):
    """Syntax error with 1-based line and column information."""

    def __init__(self, message: str, line: int = 1, col: int = 1) -> None:
        super().__init__(f"Line {line}, Col {col}: {message}")
        self.message = message
        self.line = line
        self.col = col


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    line: int
    col: int


KEYWORDS = frozenset({
    "sprite",
    "size",
    "fps",
    "seamless",
    "supersample",
    "layout",
    "palette",
    "variant",
    "color",
    "static",
    "layer",
    "state",
    "anim",
    "from",
    "frames",
    "rows",
    "row_names",
    "let",
    "fn",
    "return",
    "for",
    "in",
    "step",
    "if",
    "elif",
    "else",
    "and",
    "or",
    "not",
    "on",
    "frame",
    "true",
    "false",
})

HEX_CHARS = frozenset("0123456789abcdefABCDEF")

TWO_CHAR_TOKENS = {
    "==": "EQEQ",
    "!=": "NEQ",
    "<=": "LTE",
    ">=": "GTE",
    "//": "FLOORDIV",
    "..": "DOTDOT",
}

ONE_CHAR_TOKENS = {
    "{": "LBRACE",
    "}": "RBRACE",
    "(": "LPAREN",
    ")": "RPAREN",
    "[": "LBRACKET",
    "]": "RBRACKET",
    ",": "COMMA",
    ":": "COLON",
    ";": "SEMI",
    "?": "QUESTION",
    "<": "LT",
    ">": "GT",
    "=": "EQ",
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "/": "SLASH",
    "%": "PERCENT",
}


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    n = len(source)
    i = 0
    line = 1
    col = 1

    def advance(count: int = 1) -> None:
        nonlocal i, line, col
        for _ in range(count):
            if i >= n:
                return
            if source[i] == "\n":
                line += 1
                col = 1
            else:
                col += 1
            i += 1

    while i < n:
        ch = source[i]

        # Skip whitespace (track newlines only as separators, grammar ignores them)
        if ch in " \t\r\n":
            advance()
            continue

        # Line comment: // ...
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            while i < n and source[i] != "\n":
                advance()
            continue

        # Hex color literal (#rgb, #rgba, #rrggbb, #rrggbbaa) OR line comment (# ...)
        if ch == "#":
            start_line, start_col = line, col
            j = i + 1
            while j < n and source[j] in HEX_CHARS:
                j += 1
            hex_len = j - (i + 1)
            next_is_ident = j < n and (source[j].isalnum() or source[j] == "_")
            if hex_len in (3, 4, 6, 8) and not next_is_ident:
                literal = source[i:j]
                tokens.append(Token("COLOR", literal, start_line, start_col))
                advance(j - i)
                continue
            # Otherwise treat as line comment
            while i < n and source[i] != "\n":
                advance()
            continue

        # String literal
        if ch in ('"', "'"):
            quote = ch
            start_line, start_col = line, col
            advance()
            buf: list[str] = []
            while i < n and source[i] != quote:
                if source[i] == "\\":
                    advance()
                    if i >= n:
                        raise SpriteSyntaxError("Unterminated string escape", start_line, start_col)
                    esc = source[i]
                    buf.append({
                        "n": "\n",
                        "t": "\t",
                        "r": "\r",
                        "\\": "\\",
                        '"': '"',
                        "'": "'",
                    }.get(esc, esc))
                    advance()
                elif source[i] == "\n":
                    raise SpriteSyntaxError("Unterminated string literal", start_line, start_col)
                else:
                    buf.append(source[i])
                    advance()
            if i >= n:
                raise SpriteSyntaxError("Unterminated string literal", start_line, start_col)
            advance()  # closing quote
            tokens.append(Token("STRING", "".join(buf), start_line, start_col))
            continue

        # Number literal (int or float)
        if ch.isdigit() or (ch == "." and i + 1 < n and source[i + 1].isdigit()):
            start_line, start_col = line, col
            start = i
            has_dot = False
            while i < n and source[i].isdigit():
                advance()
            if i < n and source[i] == "." and not (i + 1 < n and source[i + 1] == "."):
                has_dot = True
                advance()
                while i < n and source[i].isdigit():
                    advance()
            raw = source[start:i]
            val: int | float = float(raw) if has_dot else int(raw)
            tokens.append(Token("NUMBER", val, start_line, start_col))
            continue

        # Three-char operator: ..=
        if source[i : i + 3] == "..=":
            tokens.append(Token("DOTDOTEQ", "..=", line, col))
            advance(3)
            continue

        # Two-char operators (note: // was already handled as comment above; treat single / as div,
        # keep FLOORDIV disabled since // is line comment in SpriteScript)
        two = source[i : i + 2]
        if two in TWO_CHAR_TOKENS and two != "//":
            tokens.append(Token(TWO_CHAR_TOKENS[two], two, line, col))
            advance(2)
            continue

        # Single-char operators & punctuation
        if ch in ONE_CHAR_TOKENS:
            tokens.append(Token(ONE_CHAR_TOKENS[ch], ch, line, col))
            advance()
            continue

        # Identifiers and keywords
        if ch.isalpha() or ch == "_":
            start_line, start_col = line, col
            start = i
            while i < n and (source[i].isalnum() or source[i] == "_"):
                advance()
            word = source[start:i]
            if word == "true":
                tokens.append(Token("BOOL", True, start_line, start_col))
            elif word == "false":
                tokens.append(Token("BOOL", False, start_line, start_col))
            elif word in KEYWORDS:
                tokens.append(Token("KW", word, start_line, start_col))
            else:
                tokens.append(Token("IDENT", word, start_line, start_col))
            continue

        raise SpriteSyntaxError(f"Unexpected character {ch!r}", line, col)

    tokens.append(Token("EOF", None, line, col))
    return tokens
