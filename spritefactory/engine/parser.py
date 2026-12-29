"""Recursive-descent parser for SpriteScript (.spx)."""

from __future__ import annotations

from .ast_nodes import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    ColorExpr,
    Expr,
    ExprStmt,
    ForEachStmt,
    ForRangeStmt,
    FuncDef,
    IdentExpr,
    IfStmt,
    IndexExpr,
    LayerDef,
    LetStmt,
    ListExpr,
    LiteralExpr,
    OnFrameStmt,
    Program,
    ReturnStmt,
    StateDef,
    Stmt,
    TernaryExpr,
    UnaryExpr,
    VariantDef,
)
from .lexer import SpriteSyntaxError, Token, tokenize


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def advance(self) -> Token:
        tok = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def match(self, kind: str, value: object | None = None) -> Token | None:
        tok = self.peek()
        if tok.kind == kind and (value is None or tok.value == value):
            return self.advance()
        return None

    def expect(self, kind: str, value: object | None = None, msg: str | None = None) -> Token:
        tok = self.peek()
        if tok.kind == kind and (value is None or tok.value == value):
            return self.advance()
        expected = msg or (f"{value!r}" if value is not None else kind)
        raise SpriteSyntaxError(f"Expected {expected}, got {tok.value!r}", tok.line, tok.col)

    def skip_semis(self) -> None:
        while self.match("SEMI"):
            pass

    def parse_program(self) -> Program:
        prog = Program()
        while self.peek().kind != "EOF":
            self.skip_semis()
            if self.peek().kind == "EOF":
                break
            tok = self.peek()

            if tok.kind == "KW" and tok.value == "sprite":
                self._parse_sprite_block(prog)
            elif tok.kind == "KW" and tok.value in ("size", "fps", "seamless", "supersample", "layout"):
                self._parse_directive(prog)
            elif tok.kind == "KW" and tok.value == "palette":
                self._parse_palette_block(prog)
            elif tok.kind == "KW" and tok.value == "variant":
                prog.variants.append(self._parse_variant_block())
            elif tok.kind == "KW" and tok.value == "color":
                self.advance()
                name_tok = self.expect("IDENT", msg="color name")
                self.expect("EQ", msg="'='")
                val = self.parse_expr()
                prog.palette.append((str(name_tok.value), val, name_tok.line, name_tok.col))
            elif tok.kind == "KW" and tok.value == "fn":
                prog.functions.append(self._parse_fn_def())
            elif tok.kind == "KW" and tok.value == "static":
                st = self.advance()
                body = self._parse_block()
                prog.layers.append(LayerDef(name="static", body=body, line=st.line, col=st.col))
            elif tok.kind == "KW" and tok.value == "layer":
                st = self.advance()
                name = str(self.expect("STRING", msg="layer name string").value)
                body = self._parse_block()
                prog.layers.append(LayerDef(name=name, body=body, line=st.line, col=st.col))
            elif tok.kind == "KW" and tok.value in ("state", "anim"):
                prog.states.append(self._parse_state_def())
            elif tok.kind == "KW" and tok.value == "let":
                stmt = self._parse_let_stmt()
                prog.globals.append(stmt)
            else:
                prog.top_stmts.append(self.parse_stmt())
            self.skip_semis()
        return prog

    def _parse_sprite_block(self, prog: Program) -> None:
        self.expect("KW", "sprite")
        if self.peek().kind == "STRING":
            prog.name = str(self.advance().value)
        elif self.peek().kind == "IDENT":
            prog.name = str(self.advance().value)
        self.expect("LBRACE", msg="'{'")
        while not self.match("RBRACE"):
            self.skip_semis()
            if self.peek().kind == "EOF":
                raise SpriteSyntaxError("Unterminated sprite block", self.peek().line, self.peek().col)
            tok = self.peek()
            if tok.kind == "KW" and tok.value in ("size", "fps", "seamless", "supersample", "layout"):
                self._parse_directive(prog)
            else:
                raise SpriteSyntaxError(
                    f"Unknown directive {tok.value!r} in sprite block",
                    tok.line,
                    tok.col,
                )
            self.skip_semis()

    def _parse_directive(self, prog: Program) -> None:
        kw = self.advance()
        if kw.value == "size":
            w_tok = self.expect("NUMBER", msg="width")
            self.match("COMMA")
            h_tok = self.expect("NUMBER", msg="height")
            prog.width = int(w_tok.value)
            prog.height = int(h_tok.value)
            if prog.width <= 0 or prog.height <= 0:
                raise SpriteSyntaxError("Sprite size must be positive", kw.line, kw.col)
        elif kw.value == "fps":
            val = self.expect("NUMBER", msg="fps number")
            prog.fps = max(1, int(val.value))
        elif kw.value == "seamless":
            b = self.expect("BOOL", msg="true or false")
            prog.seamless = bool(b.value)
        elif kw.value == "supersample":
            val = self.expect("NUMBER", msg="supersample integer")
            ss = int(val.value)
            if ss < 1 or ss > 4:
                raise SpriteSyntaxError("supersample must be between 1 and 4", kw.line, kw.col)
            prog.supersample = ss
        elif kw.value == "layout":
            val = self.expect("STRING", msg="layout string")
            prog.layout = str(val.value).lower()

    def _parse_palette_block(self, prog: Program) -> None:
        self.expect("KW", "palette")
        self.expect("LBRACE", msg="'{'")
        while not self.match("RBRACE"):
            self.skip_semis()
            if self.peek().kind == "EOF":
                raise SpriteSyntaxError("Unterminated palette block", self.peek().line, self.peek().col)
            name_tok = self._expect_binding_name("palette color name")
            self.match("EQ") or self.match("COLON")
            val = self.parse_expr()
            prog.palette.append((str(name_tok.value), val, name_tok.line, name_tok.col))
            self.match("COMMA")
            self.skip_semis()

    def _parse_variant_block(self) -> VariantDef:
        start = self.expect("KW", "variant")
        name = str(self.expect("STRING", msg="variant name string").value)
        self.expect("LBRACE", msg="'{'")
        entries: list[tuple[str, Expr, int, int]] = []
        while not self.match("RBRACE"):
            self.skip_semis()
            if self.peek().kind == "EOF":
                raise SpriteSyntaxError("Unterminated variant block", self.peek().line, self.peek().col)
            name_tok = self._expect_binding_name("variant color/value name")
            self.match("EQ") or self.match("COLON")
            val = self.parse_expr()
            entries.append((str(name_tok.value), val, name_tok.line, name_tok.col))
            self.match("COMMA")
            self.skip_semis()
        return VariantDef(name=name, entries=entries, line=start.line, col=start.col)

    def _expect_binding_name(self, msg: str) -> Token:
        tok = self.peek()
        if tok.kind in ("IDENT", "KW"):
            return self.advance()
        raise SpriteSyntaxError(f"Expected {msg}, got {tok.value!r}", tok.line, tok.col)

    def _parse_fn_def(self) -> FuncDef:
        start = self.expect("KW", "fn")
        name_tok = self.expect("IDENT", msg="function name")
        self.expect("LPAREN", msg="'('")
        params: list[str] = []
        if not self.match("RPAREN"):
            while True:
                p_tok = self._expect_binding_name("parameter name")
                params.append(str(p_tok.value))
                if not self.match("COMMA"):
                    break
            self.expect("RPAREN", msg="')'")
        body = self._parse_block()
        return FuncDef(name=str(name_tok.value), params=params, body=body, line=start.line, col=start.col)

    def _parse_state_def(self) -> StateDef:
        start = self.advance()  # state | anim
        name = str(self.expect("STRING", msg="state name string").value)
        self.expect("LBRACE", msg="'{'")
        frames: int | None = None
        fps: int | None = None
        rows: int | None = None
        row_names: list[str] | None = None
        base_from: str | None = None
        layout: str | None = None
        body: list[Stmt] = []

        while not self.match("RBRACE"):
            self.skip_semis()
            if self.peek().kind == "EOF":
                raise SpriteSyntaxError(f"Unterminated state {name!r}", self.peek().line, self.peek().col)
            tok = self.peek()
            if tok.kind == "KW" and tok.value == "frames" and self.peek(1).kind == "NUMBER":
                self.advance()
                frames = max(1, int(self.advance().value))
            elif tok.kind == "KW" and tok.value == "fps" and self.peek(1).kind == "NUMBER":
                self.advance()
                fps = max(1, int(self.advance().value))
            elif tok.kind == "KW" and tok.value == "rows" and self.peek(1).kind == "NUMBER":
                self.advance()
                rows = max(1, int(self.advance().value))
            elif tok.kind == "KW" and tok.value == "row_names":
                self.advance()
                self.expect("LBRACKET", msg="'['")
                row_names = []
                if not self.match("RBRACKET"):
                    while True:
                        rn = self.expect("STRING", msg="row name string")
                        row_names.append(str(rn.value))
                        if not self.match("COMMA"):
                            break
                    self.expect("RBRACKET", msg="']'")
                if rows is None:
                    rows = len(row_names)
            elif tok.kind == "KW" and tok.value == "from":
                self.advance()
                base_from = str(self.expect("STRING", msg="layer/state name string").value)
            elif tok.kind == "KW" and tok.value == "layout":
                self.advance()
                layout = str(self.expect("STRING", msg="layout string").value).lower()
            else:
                body.append(self.parse_stmt())
            self.skip_semis()

        return StateDef(
            name=name,
            frames=frames,
            fps=fps,
            rows=rows,
            row_names=row_names,
            base_from=base_from,
            layout=layout,
            body=body,
            line=start.line,
            col=start.col,
        )

    def _parse_block(self) -> list[Stmt]:
        self.expect("LBRACE", msg="'{'")
        stmts: list[Stmt] = []
        while not self.match("RBRACE"):
            self.skip_semis()
            if self.peek().kind == "EOF":
                raise SpriteSyntaxError("Unterminated block '{'", self.peek().line, self.peek().col)
            stmts.append(self.parse_stmt())
            self.skip_semis()
        return stmts

    def _parse_let_stmt(self) -> LetStmt:
        st = self.expect("KW", "let")
        name_tok = self.expect("IDENT", msg="variable name")
        self.expect("EQ", msg="'='")
        val = self.parse_expr()
        return LetStmt(name=str(name_tok.value), value=val, line=st.line, col=st.col)

    def parse_stmt(self) -> Stmt:
        tok = self.peek()

        if tok.kind == "KW" and tok.value == "let":
            return self._parse_let_stmt()

        if tok.kind == "KW" and tok.value == "return":
            st = self.advance()
            if self.peek().kind in ("RBRACE", "SEMI", "EOF"):
                return ReturnStmt(value=None, line=st.line, col=st.col)
            return ReturnStmt(value=self.parse_expr(), line=st.line, col=st.col)

        if tok.kind == "KW" and tok.value == "if":
            return self._parse_if_stmt()

        if tok.kind == "KW" and tok.value == "for":
            return self._parse_for_stmt()

        if tok.kind == "KW" and tok.value == "on":
            return self._parse_on_frame_stmt()

        # Assignment: ident = expr
        if tok.kind == "IDENT" and self.peek(1).kind == "EQ":
            name_tok = self.advance()
            self.advance()
            val = self.parse_expr()
            return AssignStmt(name=str(name_tok.value), value=val, line=name_tok.line, col=name_tok.col)

        expr = self.parse_expr()
        return ExprStmt(expr=expr, line=expr.line, col=expr.col)

    def _parse_if_stmt(self) -> IfStmt:
        start = self.expect("KW", "if")
        cond = self.parse_expr()
        body = self._parse_block()
        branches: list[tuple[Expr, list[Stmt]]] = [(cond, body)]
        while self.match("KW", "elif"):
            econd = self.parse_expr()
            ebody = self._parse_block()
            branches.append((econd, ebody))
        else_body: list[Stmt] = []
        if self.match("KW", "else"):
            if self.peek().kind == "KW" and self.peek().value == "if":
                nested = self._parse_if_stmt()
                else_body = [nested]
            else:
                else_body = self._parse_block()
        return IfStmt(branches=branches, else_body=else_body, line=start.line, col=start.col)

    def _parse_for_stmt(self) -> ForRangeStmt | ForEachStmt:
        start = self.expect("KW", "for")
        var_tok = self.expect("IDENT", msg="loop variable name")
        self.expect("KW", "in", msg="'in'")
        first = self.parse_expr()
        if self.match("DOTDOT"):
            end_expr = self.parse_expr()
            step_expr = self.parse_expr() if self.match("KW", "step") else None
            body = self._parse_block()
            return ForRangeStmt(
                var_name=str(var_tok.value),
                start=first,
                end=end_expr,
                inclusive=False,
                step=step_expr,
                body=body,
                line=start.line,
                col=start.col,
            )
        if self.match("DOTDOTEQ"):
            end_expr = self.parse_expr()
            step_expr = self.parse_expr() if self.match("KW", "step") else None
            body = self._parse_block()
            return ForRangeStmt(
                var_name=str(var_tok.value),
                start=first,
                end=end_expr,
                inclusive=True,
                step=step_expr,
                body=body,
                line=start.line,
                col=start.col,
            )
        body = self._parse_block()
        return ForEachStmt(
            var_name=str(var_tok.value),
            iterable=first,
            body=body,
            line=start.line,
            col=start.col,
        )

    def _parse_on_frame_stmt(self) -> OnFrameStmt:
        start = self.expect("KW", "on")
        self.expect("KW", "frame", msg="'frame'")
        first = self.parse_expr()
        end: Expr | None = None
        inclusive = True
        if self.match("DOTDOT"):
            end = self.parse_expr()
            inclusive = False
        elif self.match("DOTDOTEQ"):
            end = self.parse_expr()
            inclusive = True
        body = self._parse_block()
        return OnFrameStmt(start=first, end=end, inclusive=inclusive, body=body, line=start.line, col=start.col)

    # ------------------------------------------------------------------
    # Expressions (precedence climbing)
    # ------------------------------------------------------------------

    def parse_expr(self) -> Expr:
        return self._parse_ternary()

    def _parse_ternary(self) -> Expr:
        expr = self._parse_or()
        if self.match("QUESTION"):
            then_e = self.parse_expr()
            self.expect("COLON", msg="':' in ternary expression")
            else_e = self.parse_expr()
            return TernaryExpr(condition=expr, then_expr=then_e, else_expr=else_e, line=expr.line, col=expr.col)
        return expr

    def _parse_or(self) -> Expr:
        left = self._parse_and()
        while self.match("KW", "or"):
            right = self._parse_and()
            left = BinaryExpr(op="or", left=left, right=right, line=left.line, col=left.col)
        return left

    def _parse_and(self) -> Expr:
        left = self._parse_equality()
        while self.match("KW", "and"):
            right = self._parse_equality()
            left = BinaryExpr(op="and", left=left, right=right, line=left.line, col=left.col)
        return left

    def _parse_equality(self) -> Expr:
        left = self._parse_comparison()
        while True:
            if self.match("EQEQ"):
                right = self._parse_comparison()
                left = BinaryExpr(op="==", left=left, right=right, line=left.line, col=left.col)
            elif self.match("NEQ"):
                right = self._parse_comparison()
                left = BinaryExpr(op="!=", left=left, right=right, line=left.line, col=left.col)
            else:
                break
        return left

    def _parse_comparison(self) -> Expr:
        left = self._parse_additive()
        while True:
            if self.match("LT"):
                right = self._parse_additive()
                left = BinaryExpr(op="<", left=left, right=right, line=left.line, col=left.col)
            elif self.match("LTE"):
                right = self._parse_additive()
                left = BinaryExpr(op="<=", left=left, right=right, line=left.line, col=left.col)
            elif self.match("GT"):
                right = self._parse_additive()
                left = BinaryExpr(op=">", left=left, right=right, line=left.line, col=left.col)
            elif self.match("GTE"):
                right = self._parse_additive()
                left = BinaryExpr(op=">=", left=left, right=right, line=left.line, col=left.col)
            else:
                break
        return left

    def _parse_additive(self) -> Expr:
        left = self._parse_multiplicative()
        while True:
            if self.match("PLUS"):
                right = self._parse_multiplicative()
                left = BinaryExpr(op="+", left=left, right=right, line=left.line, col=left.col)
            elif self.match("MINUS"):
                right = self._parse_multiplicative()
                left = BinaryExpr(op="-", left=left, right=right, line=left.line, col=left.col)
            else:
                break
        return left

    def _parse_multiplicative(self) -> Expr:
        left = self._parse_unary()
        while True:
            if self.match("STAR"):
                right = self._parse_unary()
                left = BinaryExpr(op="*", left=left, right=right, line=left.line, col=left.col)
            elif self.match("SLASH"):
                right = self._parse_unary()
                left = BinaryExpr(op="/", left=left, right=right, line=left.line, col=left.col)
            elif self.match("PERCENT"):
                right = self._parse_unary()
                left = BinaryExpr(op="%", left=left, right=right, line=left.line, col=left.col)
            else:
                break
        return left

    def _parse_unary(self) -> Expr:
        tok = self.peek()
        if tok.kind == "MINUS":
            self.advance()
            return UnaryExpr(op="-", operand=self._parse_unary(), line=tok.line, col=tok.col)
        if tok.kind == "PLUS":
            self.advance()
            return self._parse_unary()
        if tok.kind == "KW" and tok.value == "not":
            self.advance()
            return UnaryExpr(op="not", operand=self._parse_unary(), line=tok.line, col=tok.col)
        return self._parse_postfix()

    def _parse_postfix(self) -> Expr:
        expr = self._parse_primary()
        while self.match("LBRACKET"):
            idx = self.parse_expr()
            self.expect("RBRACKET", msg="']'")
            expr = IndexExpr(target=expr, index=idx, line=expr.line, col=expr.col)
        return expr

    def _parse_primary(self) -> Expr:
        tok = self.peek()

        if tok.kind == "NUMBER":
            self.advance()
            return LiteralExpr(value=tok.value, line=tok.line, col=tok.col)
        if tok.kind == "STRING":
            self.advance()
            return LiteralExpr(value=tok.value, line=tok.line, col=tok.col)
        if tok.kind == "BOOL":
            self.advance()
            return LiteralExpr(value=tok.value, line=tok.line, col=tok.col)
        if tok.kind == "COLOR":
            self.advance()
            return ColorExpr(hex_str=str(tok.value), line=tok.line, col=tok.col)

        if tok.kind == "IDENT" or (tok.kind == "KW" and tok.value in ("frame", "frames", "rows")):
            self.advance()
            if self.match("LPAREN"):
                args: list[Expr] = []
                if not self.match("RPAREN"):
                    while True:
                        args.append(self.parse_expr())
                        if not self.match("COMMA"):
                            break
                    self.expect("RPAREN", msg="')'")
                return CallExpr(name=str(tok.value), args=args, line=tok.line, col=tok.col)
            return IdentExpr(name=str(tok.value), line=tok.line, col=tok.col)

        if self.match("LPAREN"):
            expr = self.parse_expr()
            self.expect("RPAREN", msg="')'")
            return expr

        if tok.kind == "LBRACKET":
            self.advance()
            items: list[Expr] = []
            if not self.match("RBRACKET"):
                while True:
                    items.append(self.parse_expr())
                    if not self.match("COMMA"):
                        break
                    if self.peek().kind == "RBRACKET":
                        break
                self.expect("RBRACKET", msg="']'")
            return ListExpr(items=items, line=tok.line, col=tok.col)

        raise SpriteSyntaxError(f"Unexpected token {tok.value!r}", tok.line, tok.col)


def parse_script(source: str) -> Program:
    tokens = tokenize(source)
    return Parser(tokens).parse_program()
