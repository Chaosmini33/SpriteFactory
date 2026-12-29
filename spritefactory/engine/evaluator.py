"""Sandboxed AST interpreter that compiles SpriteScript (.spx) into pixel buffers."""

from __future__ import annotations

import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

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
)
from .canvas import (
    PixelBuffer,
    darken_color,
    hash2,
    lighten_color,
    mix_color,
    noise2,
    normalize_color,
    parse_hex_color,
    with_alpha,
)
from .parser import parse_script

MAX_STEPS_PER_FRAME = 5_000_000
MAX_RECURSION = 64


class SpriteRuntimeError(Exception):
    """Runtime error with 1-based line and column information."""

    def __init__(self, message: str, line: int = 1, col: int = 1) -> None:
        super().__init__(f"Line {line}, Col {col}: {message}")
        self.message = message
        self.line = line
        self.col = col


class _ReturnSignal(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value


@dataclass
class CompiledState:
    name: str
    frames: int
    rows: int
    row_names: list[str]
    fps: int
    layout: str
    grid: list[list[PixelBuffer]]  # grid[row][frame]


@dataclass
class CompiledProject:
    name: str
    width: int
    height: int
    fps: int
    seamless: bool
    supersample: int
    layout: str
    variants: list[str]
    active_variant: str
    states: dict[str, CompiledState] = field(default_factory=dict)
    compile_ms: float = 0.0
    workers_used: int = 1


class _Env:
    def __init__(self, parent: "_Env | None" = None) -> None:
        self.parent = parent
        self.vars: dict[str, Any] = {}

    def define(self, name: str, value: Any) -> None:
        self.vars[name] = value

    def assign(self, name: str, value: Any) -> None:
        env: _Env | None = self
        while env is not None:
            if name in env.vars:
                env.vars[name] = value
                return
            env = env.parent
        self.vars[name] = value

    def get(self, name: str, line: int, col: int) -> Any:
        env: _Env | None = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise SpriteRuntimeError(f"Undefined variable {name!r}", line, col)


class _Interpreter:
    def __init__(
        self,
        program: Program,
        variant: str = "default",
        workers: int | None = None,
    ) -> None:
        self.program = program
        self.variant = variant
        if workers is None:
            self.workers = min(os.cpu_count() or 4, 16)
        else:
            self.workers = max(1, int(workers))
        self.workers_used = 1
        self.steps = 0
        self.depth = 0
        self.functions: dict[str, FuncDef] = {fn.name: fn for fn in program.functions}
        self.layers: dict[str, PixelBuffer] = {}
        self.states: dict[str, CompiledState] = {}
        self.current_buf: PixelBuffer | None = None
        self.current_frame: int = 0
        self.current_row: int = 0
        self.current_context: dict[str, Any] = {}
        self.global_env = _Env()
        self._init_constants()

    def _fork_for_frame(self) -> "_Interpreter":
        """Create a thread-isolated interpreter sharing read-only program/globals/layers/states."""
        clone = _Interpreter.__new__(_Interpreter)
        clone.program = self.program
        clone.variant = self.variant
        clone.workers = 1
        clone.workers_used = 1
        clone.steps = 0
        clone.depth = 0
        clone.functions = self.functions
        clone.layers = self.layers
        clone.states = self.states
        clone.global_env = self.global_env
        clone.current_buf = None
        clone.current_frame = 0
        clone.current_row = 0
        clone.current_context = {}
        return clone

    def _init_constants(self) -> None:
        w = self.program.width
        h = self.program.height
        self.global_env.define("PI", math.pi)
        self.global_env.define("TAU", math.tau)
        self.global_env.define("width", w)
        self.global_env.define("height", h)
        self.global_env.define("W", w)
        self.global_env.define("H", h)

    def _tick(self, line: int, col: int) -> None:
        self.steps += 1
        if self.steps > MAX_STEPS_PER_FRAME:
            raise SpriteRuntimeError(
                f"Execution limit exceeded ({MAX_STEPS_PER_FRAME:,} steps/frame) — possible infinite loop",
                line,
                col,
            )

    def _require_buf(self, name: str, line: int, col: int) -> PixelBuffer:
        if self.current_buf is None:
            raise SpriteRuntimeError(
                f"Cannot call drawing function {name!r} outside a static/layer/state block",
                line,
                col,
            )
        return self.current_buf

    def _new_buf(self) -> PixelBuffer:
        return PixelBuffer(
            self.program.width,
            self.program.height,
            seamless=self.program.seamless,
            supersample=self.program.supersample,
        )

    def run(self) -> CompiledProject:
        t0 = time.perf_counter()

        # 1. Palette entries
        for name, expr, line, col in self.program.palette:
            val = self._eval_expr(expr, self.global_env)
            self.global_env.define(name, val)

        # 2. Apply variant overrides on top of palette
        variant_names = ["default"] + [v.name for v in self.program.variants if v.name != "default"]
        if self.variant != "default":
            target_var = next((v for v in self.program.variants if v.name == self.variant), None)
            if target_var is None:
                raise SpriteRuntimeError(f"Unknown variant {self.variant!r}", 1, 1)
            for name, expr, line, col in target_var.entries:
                val = self._eval_expr(expr, self.global_env)
                self.global_env.define(name, val)

        # 3. Top-level let bindings
        for stmt in self.program.globals:
            self._exec_stmt(stmt, self.global_env)

        # 4. Layers (including `static`)
        for layer_def in self.program.layers:
            self.steps = 0
            buf = self._new_buf()
            self.current_buf = buf
            self.current_frame = 0
            self.current_row = 0
            env = _Env(self.global_env)
            env.define("f", 0)
            env.define("frame", 0)
            env.define("frames", 1)
            env.define("t", 0.0)
            env.define("phase", 0.0)
            env.define("row", 0)
            env.define("rows", 1)
            env.define("dir", "default")
            self._exec_block(layer_def.body, env)
            self.layers[layer_def.name] = buf
        self.current_buf = None

        # 5. States / Animations
        for state_def in self.program.states:
            self._compile_state(state_def)

        # 6. Fallback when no states are defined
        if not self.states:
            if "static" in self.layers:
                self.states["static"] = CompiledState(
                    name="static",
                    frames=1,
                    rows=1,
                    row_names=["default"],
                    fps=self.program.fps,
                    layout=self.program.layout,
                    grid=[[self.layers["static"].copy()]],
                )
            elif self.program.top_stmts:
                buf = self._new_buf()
                self.current_buf = buf
                self.current_frame = 0
                self.current_row = 0
                env = _Env(self.global_env)
                env.define("f", 0)
                env.define("frame", 0)
                env.define("frames", 1)
                env.define("t", 0.0)
                env.define("phase", 0.0)
                env.define("row", 0)
                env.define("rows", 1)
                env.define("dir", "default")
                self._exec_block(self.program.top_stmts, env)
                self.current_buf = None
                self.states["default"] = CompiledState(
                    name="default",
                    frames=1,
                    rows=1,
                    row_names=["default"],
                    fps=self.program.fps,
                    layout=self.program.layout,
                    grid=[[buf]],
                )
            elif self.layers:
                first_name, first_buf = next(iter(self.layers.items()))
                self.states[first_name] = CompiledState(
                    name=first_name,
                    frames=1,
                    rows=1,
                    row_names=["default"],
                    fps=self.program.fps,
                    layout=self.program.layout,
                    grid=[[first_buf.copy()]],
                )
            else:
                self.states["default"] = CompiledState(
                    name="default",
                    frames=1,
                    rows=1,
                    row_names=["default"],
                    fps=self.program.fps,
                    layout=self.program.layout,
                    grid=[[self._new_buf()]],
                )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return CompiledProject(
            name=self.program.name,
            width=self.program.width,
            height=self.program.height,
            fps=self.program.fps,
            seamless=self.program.seamless,
            supersample=self.program.supersample,
            layout=self.program.layout,
            variants=variant_names,
            active_variant=self.variant,
            states=self.states,
            compile_ms=elapsed_ms,
            workers_used=self.workers_used,
        )

    def _render_single_frame(
        self,
        sdef: StateDef,
        r: int,
        f: int,
        frames: int,
        rows: int,
        row_names: list[str],
    ) -> PixelBuffer:
        interp = self._fork_for_frame()
        if sdef.base_from is not None:
            if sdef.base_from in interp.layers:
                buf = interp.layers[sdef.base_from].copy()
            elif sdef.base_from in interp.states:
                src_state = interp.states[sdef.base_from]
                src_r = min(r, src_state.rows - 1)
                src_f = f % src_state.frames
                buf = src_state.grid[src_r][src_f].copy()
            else:
                raise SpriteRuntimeError(
                    f"Unknown base layer/state {sdef.base_from!r} in state {sdef.name!r}",
                    sdef.line,
                    sdef.col,
                )
        else:
            buf = interp._new_buf()

        interp.current_buf = buf
        interp.current_frame = f
        interp.current_row = r

        t_val = f / frames if frames > 0 else 0.0
        ctx = {
            "f": f,
            "frame": f,
            "frames": frames,
            "t": t_val,
            "phase": t_val * math.tau,
            "row": r,
            "rows": rows,
            "dir": row_names[r],
        }
        interp.current_context = ctx
        env = _Env(interp.global_env)
        for k, v in ctx.items():
            env.define(k, v)

        interp._exec_block(sdef.body, env)
        return buf

    def _compile_state(self, sdef: StateDef) -> None:
        frames = sdef.frames if sdef.frames is not None else 1
        row_names = list(sdef.row_names) if sdef.row_names else []
        rows = sdef.rows if sdef.rows is not None else (len(row_names) if row_names else 1)
        if len(row_names) < rows:
            row_names.extend([f"row_{r}" for r in range(len(row_names), rows)])
        fps = sdef.fps if sdef.fps is not None else self.program.fps
        layout = sdef.layout if sdef.layout is not None else self.program.layout

        tasks = [(r, f) for r in range(rows) for f in range(frames)]
        grid: list[list[PixelBuffer]] = [[None] * frames for _ in range(rows)]  # type: ignore[list-item]

        if len(tasks) >= 2 and self.workers > 1:
            pool_size = min(self.workers, len(tasks))
            self.workers_used = max(self.workers_used, pool_size)
            with ThreadPoolExecutor(max_workers=pool_size) as ex:
                futures = [
                    (r, f, ex.submit(self._render_single_frame, sdef, r, f, frames, rows, row_names))
                    for r, f in tasks
                ]
                for r, f, fut in futures:
                    grid[r][f] = fut.result()
        else:
            for r, f in tasks:
                grid[r][f] = self._render_single_frame(sdef, r, f, frames, rows, row_names)

        self.current_buf = None
        self.current_context = {}
        self.states[sdef.name] = CompiledState(
            name=sdef.name,
            frames=frames,
            rows=rows,
            row_names=row_names[:rows],
            fps=fps,
            layout=layout,
            grid=grid,
        )

    # ------------------------------------------------------------------
    # Statements
    # ------------------------------------------------------------------

    def _exec_block(self, stmts: list[Stmt], env: _Env) -> None:
        for stmt in stmts:
            self._exec_stmt(stmt, env)

    def _exec_stmt(self, stmt: Stmt, env: _Env) -> None:
        self._tick(stmt.line, stmt.col)

        if isinstance(stmt, LetStmt):
            env.define(stmt.name, self._eval_expr(stmt.value, env))
            return

        if isinstance(stmt, AssignStmt):
            env.assign(stmt.name, self._eval_expr(stmt.value, env))
            return

        if isinstance(stmt, ExprStmt):
            self._eval_expr(stmt.expr, env)
            return

        if isinstance(stmt, ReturnStmt):
            val = self._eval_expr(stmt.value, env) if stmt.value is not None else None
            raise _ReturnSignal(val)

        if isinstance(stmt, IfStmt):
            for cond_expr, body in stmt.branches:
                if self._truthy(self._eval_expr(cond_expr, env)):
                    self._exec_block(body, _Env(env))
                    return
            if stmt.else_body:
                self._exec_block(stmt.else_body, _Env(env))
            return

        if isinstance(stmt, ForRangeStmt):
            start_v = int(self._eval_expr(stmt.start, env))
            end_v = int(self._eval_expr(stmt.end, env))
            step_v = int(self._eval_expr(stmt.step, env)) if stmt.step is not None else 1
            if step_v == 0:
                raise SpriteRuntimeError("for-range step cannot be 0", stmt.line, stmt.col)
            if stmt.inclusive:
                stop = end_v + (1 if step_v > 0 else -1)
            else:
                stop = end_v
            for val in range(start_v, stop, step_v):
                self._tick(stmt.line, stmt.col)
                loop_env = _Env(env)
                loop_env.define(stmt.var_name, val)
                self._exec_block(stmt.body, loop_env)
            return

        if isinstance(stmt, ForEachStmt):
            iterable = self._eval_expr(stmt.iterable, env)
            if not isinstance(iterable, (list, tuple, str)):
                raise SpriteRuntimeError(
                    f"Cannot iterate over {type(iterable).__name__}",
                    stmt.line,
                    stmt.col,
                )
            for item in iterable:
                self._tick(stmt.line, stmt.col)
                loop_env = _Env(env)
                loop_env.define(stmt.var_name, item)
                self._exec_block(stmt.body, loop_env)
            return

        if isinstance(stmt, OnFrameStmt):
            start_f = int(self._eval_expr(stmt.start, env))
            if stmt.end is None:
                matched = self.current_frame == start_f
            else:
                end_f = int(self._eval_expr(stmt.end, env))
                if stmt.inclusive:
                    matched = start_f <= self.current_frame <= end_f
                else:
                    matched = start_f <= self.current_frame < end_f
            if matched:
                self._exec_block(stmt.body, _Env(env))
            return

        raise SpriteRuntimeError(f"Unsupported statement {type(stmt).__name__}", stmt.line, stmt.col)

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    @staticmethod
    def _truthy(val: Any) -> bool:
        return bool(val)

    def _eval_expr(self, expr: Expr, env: _Env) -> Any:
        if isinstance(expr, LiteralExpr):
            return expr.value

        if isinstance(expr, ColorExpr):
            try:
                return parse_hex_color(expr.hex_str)
            except ValueError as exc:
                raise SpriteRuntimeError(str(exc), expr.line, expr.col) from exc

        if isinstance(expr, IdentExpr):
            return env.get(expr.name, expr.line, expr.col)

        if isinstance(expr, ListExpr):
            return [self._eval_expr(item, env) for item in expr.items]

        if isinstance(expr, IndexExpr):
            target = self._eval_expr(expr.target, env)
            index = self._eval_expr(expr.index, env)
            try:
                return target[int(index)]
            except Exception as exc:
                raise SpriteRuntimeError(f"Indexing error: {exc}", expr.line, expr.col) from exc

        if isinstance(expr, UnaryExpr):
            val = self._eval_expr(expr.operand, env)
            if expr.op == "-":
                return -val
            if expr.op == "not":
                return not self._truthy(val)
            raise SpriteRuntimeError(f"Unknown unary operator {expr.op!r}", expr.line, expr.col)

        if isinstance(expr, BinaryExpr):
            if expr.op == "and":
                left = self._eval_expr(expr.left, env)
                return self._eval_expr(expr.right, env) if self._truthy(left) else left
            if expr.op == "or":
                left = self._eval_expr(expr.left, env)
                return left if self._truthy(left) else self._eval_expr(expr.right, env)

            left = self._eval_expr(expr.left, env)
            right = self._eval_expr(expr.right, env)
            try:
                if expr.op == "+":
                    return left + right
                if expr.op == "-":
                    return left - right
                if expr.op == "*":
                    return left * right
                if expr.op == "/":
                    if right == 0:
                        raise SpriteRuntimeError("Division by zero", expr.line, expr.col)
                    return left / right
                if expr.op == "%":
                    if right == 0:
                        raise SpriteRuntimeError("Modulo by zero", expr.line, expr.col)
                    return left % right
                if expr.op == "==":
                    return left == right
                if expr.op == "!=":
                    return left != right
                if expr.op == "<":
                    return left < right
                if expr.op == "<=":
                    return left <= right
                if expr.op == ">":
                    return left > right
                if expr.op == ">=":
                    return left >= right
            except SpriteRuntimeError:
                raise
            except Exception as exc:
                raise SpriteRuntimeError(f"Operator {expr.op!r} error: {exc}", expr.line, expr.col) from exc
            raise SpriteRuntimeError(f"Unknown binary operator {expr.op!r}", expr.line, expr.col)

        if isinstance(expr, TernaryExpr):
            if self._truthy(self._eval_expr(expr.condition, env)):
                return self._eval_expr(expr.then_expr, env)
            return self._eval_expr(expr.else_expr, env)

        if isinstance(expr, CallExpr):
            args = [self._eval_expr(a, env) for a in expr.args]
            return self._call_func(expr.name, args, expr.line, expr.col)

        raise SpriteRuntimeError(f"Unsupported expression {type(expr).__name__}", expr.line, expr.col)

    # ------------------------------------------------------------------
    # Function calls (user functions + built-ins)
    # ------------------------------------------------------------------

    def _call_func(self, name: str, args: list[Any], line: int, col: int) -> Any:
        self._tick(line, col)
        # User-defined function
        if name in self.functions:
            fn = self.functions[name]
            if len(args) != len(fn.params):
                raise SpriteRuntimeError(
                    f"Function {name!r} expects {len(fn.params)} argument(s), got {len(args)}",
                    line,
                    col,
                )
            if self.depth >= MAX_RECURSION:
                raise SpriteRuntimeError(f"Maximum recursion depth ({MAX_RECURSION}) exceeded", line, col)
            self.depth += 1
            fn_env = _Env(self.global_env)
            # Inherit current frame context variables for convenience (params override)
            if self.current_buf is not None:
                for k, v in self.current_context.items():
                    fn_env.define(k, v)
            for p, a in zip(fn.params, args):
                fn_env.define(p, a)
            try:
                self._exec_block(fn.body, fn_env)
                return None
            except _ReturnSignal as sig:
                return sig.value
            finally:
                self.depth -= 1

        # Built-in functions
        try:
            return self._call_builtin(name, args, line, col)
        except SpriteRuntimeError:
            raise
        except Exception as exc:
            raise SpriteRuntimeError(f"Error in {name}(): {exc}", line, col) from exc

    def _call_builtin(self, name: str, args: list[Any], line: int, col: int) -> Any:
        def check_args(expected_min: int, expected_max: int | None = None) -> None:
            mx = expected_min if expected_max is None else expected_max
            if not (expected_min <= len(args) <= mx):
                if expected_min == mx:
                    raise SpriteRuntimeError(
                        f"{name}() expects {expected_min} argument(s), got {len(args)}",
                        line,
                        col,
                    )
                raise SpriteRuntimeError(
                    f"{name}() expects {expected_min}..{mx} arguments, got {len(args)}",
                    line,
                    col,
                )

        # ---- Drawing ----
        if name in ("pixel", "set"):
            check_args(3)
            self._require_buf(name, line, col).set_pixel(args[0], args[1], args[2])
            return None
        if name == "clear":
            check_args(0, 1)
            self._require_buf(name, line, col).clear(args[0] if args else (0, 0, 0, 0))
            return None
        if name == "clear_rect":
            check_args(4)
            self._require_buf(name, line, col).clear_rect(args[0], args[1], args[2], args[3])
            return None
        if name == "rect":
            check_args(5)
            self._require_buf(name, line, col).rect(args[0], args[1], args[2], args[3], args[4])
            return None
        if name == "rect_outline":
            check_args(5)
            self._require_buf(name, line, col).rect_outline(args[0], args[1], args[2], args[3], args[4])
            return None
        if name == "hline":
            check_args(4)
            self._require_buf(name, line, col).hline(args[0], args[1], args[2], args[3])
            return None
        if name == "vline":
            check_args(4)
            self._require_buf(name, line, col).vline(args[0], args[1], args[2], args[3])
            return None
        if name == "line":
            check_args(5, 6)
            th = int(args[5]) if len(args) == 6 else 1
            self._require_buf(name, line, col).line(args[0], args[1], args[2], args[3], args[4], th)
            return None
        if name == "circle":
            check_args(4)
            self._require_buf(name, line, col).circle(args[0], args[1], args[2], args[3])
            return None
        if name == "circle_outline":
            check_args(4)
            self._require_buf(name, line, col).circle_outline(args[0], args[1], args[2], args[3])
            return None
        if name == "ellipse":
            check_args(5)
            self._require_buf(name, line, col).ellipse(args[0], args[1], args[2], args[3], args[4])
            return None
        if name == "ellipse_outline":
            check_args(5)
            self._require_buf(name, line, col).ellipse_outline(args[0], args[1], args[2], args[3], args[4])
            return None
        if name == "poly":
            check_args(2)
            self._require_buf(name, line, col).poly(args[0], args[1])
            return None
        if name == "gradient_rect":
            check_args(6, 7)
            direction = str(args[6]) if len(args) == 7 else "v"
            self._require_buf(name, line, col).gradient_rect(args[0], args[1], args[2], args[3], args[4], args[5], direction)
            return None
        if name == "radial_glow":
            check_args(4)
            self._require_buf(name, line, col).radial_glow(args[0], args[1], args[2], args[3])
            return None
        if name == "outline":
            check_args(1)
            self._require_buf(name, line, col).outline(args[0])
            return None
        if name == "shadow":
            check_args(2, 3)
            col_val = args[2] if len(args) == 3 else (6, 5, 12, 120)
            self._require_buf(name, line, col).shadow(args[0], args[1], col_val)
            return None
        if name == "shift":
            check_args(2)
            self._require_buf(name, line, col).shift(args[0], args[1])
            return None
        if name == "flip_x":
            check_args(0)
            self._require_buf(name, line, col).flip_x()
            return None
        if name == "flip_y":
            check_args(0)
            self._require_buf(name, line, col).flip_y()
            return None
        if name == "replace_color":
            check_args(2)
            self._require_buf(name, line, col).replace_color(args[0], args[1])
            return None
        if name == "blit":
            check_args(1, 3)
            layer_name = str(args[0])
            dx = args[1] if len(args) >= 2 else 0
            dy = args[2] if len(args) >= 3 else 0
            if layer_name in self.layers:
                src = self.layers[layer_name]
            elif layer_name in self.states:
                src = self.states[layer_name].grid[0][0]
            else:
                raise SpriteRuntimeError(f"Unknown layer/state {layer_name!r} in blit()", line, col)
            self._require_buf(name, line, col).blit(src, dx, dy)
            return None

        # ---- Colors ----
        if name == "rgb":
            check_args(3)
            return normalize_color((args[0], args[1], args[2], 255))
        if name == "rgba":
            check_args(4)
            return normalize_color((args[0], args[1], args[2], args[3]))
        if name == "alpha":
            check_args(2)
            return with_alpha(args[0], args[1])
        if name == "mix":
            check_args(3)
            return mix_color(args[0], args[1], args[2])
        if name == "darken":
            check_args(1, 2)
            return darken_color(args[0], args[1] if len(args) == 2 else 0.2)
        if name == "lighten":
            check_args(1, 2)
            return lighten_color(args[0], args[1] if len(args) == 2 else 0.2)

        # ---- Math & Procedural ----
        if name == "sin":
            check_args(1)
            return math.sin(float(args[0]))
        if name == "cos":
            check_args(1)
            return math.cos(float(args[0]))
        if name == "tan":
            check_args(1)
            return math.tan(float(args[0]))
        if name == "sqrt":
            check_args(1)
            return math.sqrt(max(0.0, float(args[0])))
        if name == "abs":
            check_args(1)
            return abs(args[0])
        if name == "floor":
            check_args(1)
            return math.floor(float(args[0]))
        if name == "ceil":
            check_args(1)
            return math.ceil(float(args[0]))
        if name == "round":
            check_args(1, 2)
            return round(args[0]) if len(args) == 1 else round(args[0], int(args[1]))
        if name == "min":
            check_args(1, 64)
            return min(args[0]) if len(args) == 1 and isinstance(args[0], (list, tuple)) else min(args)
        if name == "max":
            check_args(1, 64)
            return max(args[0]) if len(args) == 1 and isinstance(args[0], (list, tuple)) else max(args)
        if name == "clamp":
            check_args(3)
            return max(args[1], min(args[2], args[0]))
        if name == "lerp":
            check_args(3)
            return args[0] + (args[1] - args[0]) * args[2]
        if name == "hypot":
            check_args(2)
            return math.hypot(float(args[0]), float(args[1]))
        if name == "hash2":
            check_args(2, 3)
            return hash2(args[0], args[1], args[2] if len(args) == 3 else 0)
        if name == "noise2":
            check_args(2, 3)
            return noise2(args[0], args[1], args[2] if len(args) == 3 else 0)
        if name == "len":
            check_args(1)
            return len(args[0])
        if name == "int":
            check_args(1)
            return int(args[0])
        if name == "float":
            check_args(1)
            return float(args[0])

        raise SpriteRuntimeError(f"Unknown function {name!r}", line, col)


def compile_script(source: str, variant: str = "default", workers: int | None = None) -> CompiledProject:
    """Parse and evaluate a SpriteScript source string into a CompiledProject."""
    program = parse_script(source)
    return _Interpreter(program, variant=variant, workers=workers).run()
