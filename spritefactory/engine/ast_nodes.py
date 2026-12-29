"""AST node definitions for SpriteScript (.spx)."""

from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

@dataclass
class Expr:
    line: int
    col: int


@dataclass
class LiteralExpr(Expr):
    value: object


@dataclass
class ColorExpr(Expr):
    hex_str: str


@dataclass
class IdentExpr(Expr):
    name: str


@dataclass
class ListExpr(Expr):
    items: list[Expr]


@dataclass
class IndexExpr(Expr):
    target: Expr
    index: Expr


@dataclass
class UnaryExpr(Expr):
    op: str
    operand: Expr


@dataclass
class BinaryExpr(Expr):
    op: str
    left: Expr
    right: Expr


@dataclass
class TernaryExpr(Expr):
    condition: Expr
    then_expr: Expr
    else_expr: Expr


@dataclass
class CallExpr(Expr):
    name: str
    args: list[Expr]


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

@dataclass
class Stmt:
    line: int
    col: int


@dataclass
class LetStmt(Stmt):
    name: str
    value: Expr


@dataclass
class AssignStmt(Stmt):
    name: str
    value: Expr


@dataclass
class ExprStmt(Stmt):
    expr: Expr


@dataclass
class IfStmt(Stmt):
    branches: list[tuple[Expr, list[Stmt]]]
    else_body: list[Stmt]


@dataclass
class ForRangeStmt(Stmt):
    var_name: str
    start: Expr
    end: Expr
    inclusive: bool
    step: Expr | None
    body: list[Stmt]


@dataclass
class ForEachStmt(Stmt):
    var_name: str
    iterable: Expr
    body: list[Stmt]


@dataclass
class ReturnStmt(Stmt):
    value: Expr | None


@dataclass
class OnFrameStmt(Stmt):
    start: Expr
    end: Expr | None
    inclusive: bool
    body: list[Stmt]


# ---------------------------------------------------------------------------
# Top-level program structures
# ---------------------------------------------------------------------------

@dataclass
class FuncDef:
    name: str
    params: list[str]
    body: list[Stmt]
    line: int
    col: int


@dataclass
class LayerDef:
    name: str
    body: list[Stmt]
    line: int
    col: int


@dataclass
class StateDef:
    name: str
    frames: int | None
    fps: int | None
    rows: int | None
    row_names: list[str] | None
    base_from: str | None
    layout: str | None
    body: list[Stmt]
    line: int
    col: int


@dataclass
class VariantDef:
    name: str
    entries: list[tuple[str, Expr, int, int]]
    line: int
    col: int


@dataclass
class Program:
    name: str = "sprite"
    width: int = 32
    height: int = 32
    fps: int = 8
    seamless: bool = False
    supersample: int = 1
    layout: str = "auto"
    palette: list[tuple[str, Expr, int, int]] = field(default_factory=list)
    variants: list[VariantDef] = field(default_factory=list)
    globals: list[LetStmt] = field(default_factory=list)
    functions: list[FuncDef] = field(default_factory=list)
    layers: list[LayerDef] = field(default_factory=list)
    states: list[StateDef] = field(default_factory=list)
    top_stmts: list[Stmt] = field(default_factory=list)
