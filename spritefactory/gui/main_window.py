"""Main PySide6 Studio window for SpriteFactory."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..engine.evaluator import CompiledProject, CompiledState, SpriteRuntimeError, compile_script
from ..engine.lexer import SpriteSyntaxError
from .code_editor import CodeEditor
from .export_dialog import ExportDialog
from .preview_widget import PreviewPanel
from .sheet_widget import SpritesheetPanel

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0d0e14;
    color: #eceff7;
    font-family: "Segoe UI", Inter, sans-serif;
    font-size: 12px;
}
QWidget#topToolbar, QWidget#subToolbar {
    background-color: #151722;
    border-bottom: 1px solid #272b3f;
}
QLabel {
    color: #cbd5e1;
}
QPlainTextEdit {
    background-color: #0f111a;
    color: #e2e8f0;
    border: 1px solid #272b3f;
    selection-background-color: #3b4261;
}
QTextBrowser {
    background-color: #11131d;
    color: #e2e8f0;
    border: 1px solid #272b3f;
    padding: 8px;
}
QPushButton {
    background-color: #1d2030;
    color: #eceff7;
    border: 1px solid #2e344e;
    border-radius: 5px;
    padding: 5px 10px;
}
QPushButton:hover {
    background-color: #272c42;
    border-color: #465078;
}
QPushButton:checked {
    background-color: rgba(245, 158, 11, 0.2);
    border-color: #f59e0b;
    color: #fde68a;
}
QPushButton#primaryBtn {
    background-color: #10b981;
    border-color: #059669;
    color: #062118;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #34d399;
}
QPushButton#amberBtn {
    background-color: #f59e0b;
    border-color: #d97706;
    color: #1f1402;
    font-weight: 600;
}
QPushButton#amberBtn:hover {
    background-color: #fbbf24;
}
QComboBox, QSpinBox, QLineEdit {
    background-color: #151722;
    color: #eceff7;
    border: 1px solid #2e344e;
    border-radius: 4px;
    padding: 4px 7px;
}
QComboBox QAbstractItemView {
    background-color: #151722;
    color: #eceff7;
    selection-background-color: #2e344e;
}
QTabWidget::pane {
    border: 1px solid #272b3f;
    background-color: #0d0e14;
}
QTabBar::tab {
    background-color: #151722;
    color: #8e96b0;
    border: 1px solid #272b3f;
    padding: 6px 14px;
    margin-right: 2px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
}
QTabBar::tab:selected {
    background-color: #1d2030;
    color: #fde68a;
    border-bottom-color: #1d2030;
}
QScrollArea {
    background-color: #0d0e14;
    border: none;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #1d2030;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 14px;
    margin: -4px 0;
    background: #f59e0b;
    border-radius: 7px;
}
QSplitter::handle {
    background-color: #272b3f;
    width: 2px;
}
QMenu {
    background-color: #151722;
    color: #eceff7;
    border: 1px solid #3b4261;
}
QMenu::item:selected {
    background-color: #272c42;
}
"""

AI_PROMPT_TEMPLATE = """Write a SpriteScript (.spx) file for SpriteFactory.
Follow these rules strictly:
- Header block:
  sprite "name" {
      size W, H
      fps 10
      seamless false      // true wraps all drawing across edges
      supersample 1       // 1=pixel art, 2-4=higher-detail anti-aliased downscale
  }
- Colors & Variants:
  palette { body = #2f3354  accent = #38e5f5  glow = #38e5f580 }
  variant "alt" { accent = #f547bc }
- Base layer + Delta animation states:
  static {
      // Base sprite drawn once per state copy
  }
  state "working" {
      from "static"
      frames 12
      // Loop vars: f, frame, frames, t (0..1), phase (0..TAU), row, rows, dir, W, H, PI, TAU
      // Draw only changes on top of the static copy!
  }
  // Multi-direction example:
  state "drive" {
      from "drone_east"
      frames 6
      rows 4
      row_names ["east", "west", "south", "north"]
      if row == 1 { flip_x() }
  }
- Control flow: let x = 0, fn helper(a, b) { ... return ... }, for i in 0..10 { ... }, for p in [1,2] { ... }, if/elif/else, on frame 2..5 { ... }, cond ? a : b.
- Built-in drawing: pixel(x,y,c), clear(c), clear_rect(x,y,w,h), rect(x,y,w,h,c), rect_outline(x,y,w,h,c), hline(x,y,len,c), vline(x,y,len,c), line(x0,y0,x1,y1,c[,th]), circle(cx,cy,r,c), circle_outline(cx,cy,r,c), ellipse(cx,cy,rx,ry,c), ellipse_outline(cx,cy,rx,ry,c), poly([[x,y],...],c), gradient_rect(x,y,w,h,c1,c2,"v"|"h"), radial_glow(cx,cy,r,c), outline(c), shadow(dx,dy,c), shift(dx,dy), flip_x(), flip_y(), replace_color(old,new), blit("layer",dx,dy).
- Colors/Math: rgb(r,g,b), rgba(r,g,b,a), alpha(c,a), mix(c1,c2,t), darken(c,t), lighten(c,t), sin, cos, sqrt, abs, floor, ceil, round, min, max, clamp, lerp, hypot, hash2(x,y,seed), noise2(x,y,seed).
Output ONLY valid SpriteScript (.spx) code.
"""

QUICK_REF_HTML = """
<h2 style="color:#fde68a;margin-top:0;">SpriteScript (.spx) — Quick Reference</h2>
<p style="color:#94a3b8;">A declarative + procedural DSL designed so humans and AIs can build and edit animated sprites and seamless tiles in code.</p>

<h3 style="color:#38bdf8;">1. Structure &amp; Directives</h3>
<pre style="background:#0d0e14;padding:8px;border:1px solid #272b3f;">sprite "hero" {
    size 64, 64        // pixel size
    fps 10             // default animation FPS
    seamless false     // true wraps all pixels across edges
    supersample 1      // 1 = crisp pixel art, 2-4 = smooth downscale
}</pre>

<h3 style="color:#38bdf8;">2. Palette &amp; Variants</h3>
<pre style="background:#0d0e14;padding:8px;border:1px solid #272b3f;">palette {
    hull = #2f3354
    glow = #38e5f5
}
variant "plasma" { glow = #f547bc }</pre>

<h3 style="color:#38bdf8;">3. Static Base + Delta States</h3>
<pre style="background:#0d0e14;padding:8px;border:1px solid #272b3f;">static {
    rect(16, 20, 32, 24, hull)
    outline(#0b0912)
}
state "working" {
    from "static"      // starts from an untouched copy!
    frames 12
    let p = sin(phase) * 0.5 + 0.5
    circle(32, 32, 4 + p * 2, glow)
    on frame 0..3 { hline(24, 18, 16, #fff) }
}</pre>
<p style="color:#94a3b8;"><b>Loop variables:</b> <code>f</code>, <code>frame</code>, <code>frames</code>, <code>t</code> (0..1), <code>phase</code> (0..2π), <code>row</code>, <code>rows</code>, <code>dir</code>, <code>W</code>/<code>width</code>, <code>H</code>/<code>height</code>, <code>PI</code>, <code>TAU</code>.</p>

<h3 style="color:#38bdf8;">4. Drawing Functions</h3>
<ul style="color:#cbd5e1;line-height:1.5;">
  <li><code>pixel(x, y, c)</code> / <code>set(x, y, c)</code>, <code>clear([c])</code>, <code>clear_rect(x, y, w, h)</code></li>
  <li><code>rect(x, y, w, h, c)</code>, <code>rect_outline(x, y, w, h, c)</code>, <code>hline</code>, <code>vline</code>, <code>line(x0, y0, x1, y1, c[, th])</code></li>
  <li><code>circle(cx, cy, r, c)</code>, <code>circle_outline</code>, <code>ellipse(cx, cy, rx, ry, c)</code>, <code>ellipse_outline</code></li>
  <li><code>poly([[x,y], ...], c)</code>, <code>gradient_rect(x, y, w, h, c1, c2, "v"|"h")</code>, <code>radial_glow(cx, cy, r, c)</code></li>
  <li><code>outline(c)</code>, <code>shadow(dx, dy, c)</code>, <code>shift(dx, dy)</code>, <code>flip_x()</code>, <code>flip_y()</code>, <code>replace_color(old, new)</code>, <code>blit("layer", dx, dy)</code></li>
</ul>

<h3 style="color:#38bdf8;">5. Colors, Math &amp; Procedural</h3>
<p style="color:#cbd5e1;line-height:1.5;">
  <code>rgb(r,g,b)</code>, <code>rgba(r,g,b,a)</code>, <code>alpha(c,a)</code>, <code>mix(c1,c2,t)</code>, <code>darken(c,t)</code>, <code>lighten(c,t)</code><br>
  <code>sin</code>, <code>cos</code>, <code>tan</code>, <code>sqrt</code>, <code>abs</code>, <code>floor</code>, <code>ceil</code>, <code>round</code>, <code>min</code>, <code>max</code>, <code>clamp</code>, <code>lerp</code>, <code>hypot</code><br>
  <code>hash2(x, y, seed)</code>, <code>noise2(x, y, seed)</code>
</p>

<h3 style="color:#38bdf8;">6. Headless CLI</h3>
<pre style="background:#0d0e14;padding:8px;border:1px solid #272b3f;">python main.py build examples/01_hover_drone.spx -o out.zip --format zip --variant all</pre>
"""


class _CompileWorker(QThread):
    finishedProject = Signal(int, object)
    failedCompile = Signal(int, str, object, int)

    def __init__(self, gen: int, source: str, variant: str) -> None:
        super().__init__()
        self.gen = gen
        self.source = source
        self.variant = variant

    def run(self) -> None:
        try:
            proj = compile_script(self.source, variant=self.variant)
        except SpriteRuntimeError as exc:
            if "Unknown variant" in exc.message and self.variant != "default":
                try:
                    proj = compile_script(self.source, variant="default")
                except (SpriteSyntaxError, SpriteRuntimeError) as inner:
                    self.failedCompile.emit(self.gen, str(inner), inner.line, inner.col)
                    return
                except Exception as inner:
                    self.failedCompile.emit(self.gen, str(inner), None, 1)
                    return
            else:
                self.failedCompile.emit(self.gen, str(exc), exc.line, exc.col)
                return
        except SpriteSyntaxError as exc:
            self.failedCompile.emit(self.gen, str(exc), exc.line, exc.col)
            return
        except Exception as exc:
            self.failedCompile.emit(self.gen, str(exc), None, 1)
            return
        self.finishedProject.emit(self.gen, proj)


class MainWindow(QMainWindow):
    def __init__(self, initial_file: str | Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("SpriteFactory — SpriteScript Studio")
        self.resize(1380, 860)
        self.setStyleSheet(DARK_STYLESHEET)

        self.current_path: Path | None = None
        self.project: CompiledProject | None = None
        self._last_error: tuple[int, int] | None = None
        self._compile_gen = 0
        self._worker: _CompileWorker | None = None
        self._pending_recompile = False

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(400)
        self._debounce.timeout.connect(self.compile_current)

        self._build_ui()
        self._setup_shortcuts()

        if initial_file is not None:
            self.load_file(Path(initial_file))
        else:
            default_ex = self._examples_dir() / "01_hover_drone.spx"
            if default_ex.exists():
                self.load_file(default_ex)
            else:
                self.editor.setPlainText(
                    'sprite "starter" {\n    size 32, 32\n    fps 8\n}\n\nstatic {\n    circle(16, 16, 10, #38e5f5)\n    outline(#0b0912)\n}\n'
                )
                self.compile_current()

    @staticmethod
    def _examples_dir() -> Path:
        return Path(__file__).resolve().parents[2] / "examples"

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Top Toolbar ----
        toolbar = QWidget()
        toolbar.setObjectName("topToolbar")
        tl = QHBoxLayout(toolbar)
        tl.setContentsMargins(10, 7, 10, 7)
        tl.setSpacing(6)

        brand = QLabel("<b>SpriteFactory</b>")
        brand.setStyleSheet("color: #f5d0fe; font-size: 14px; margin-right: 6px;")
        tl.addWidget(brand)

        self.open_btn = QPushButton("Open")
        self.open_btn.clicked.connect(self.open_file_dialog)
        tl.addWidget(self.open_btn)

        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save_file)
        tl.addWidget(self.save_btn)

        self.save_as_btn = QPushButton("Save As")
        self.save_as_btn.clicked.connect(self.save_file_as)
        tl.addWidget(self.save_as_btn)

        self.examples_btn = QPushButton("Examples ▾")
        self.examples_menu = QMenu(self)
        self._populate_examples_menu()
        self.examples_btn.setMenu(self.examples_menu)
        tl.addWidget(self.examples_btn)

        self.compile_btn = QPushButton("Compile (F5)")
        self.compile_btn.setObjectName("amberBtn")
        self.compile_btn.clicked.connect(self.compile_current)
        tl.addWidget(self.compile_btn)

        self.auto_cb = QCheckBox("Auto")
        self.auto_cb.setChecked(True)
        tl.addWidget(self.auto_cb)

        tl.addSpacing(8)
        tl.addWidget(QLabel("State:"))
        self.state_combo = QComboBox()
        self.state_combo.setMinimumWidth(110)
        self.state_combo.currentTextChanged.connect(self._on_state_changed)
        tl.addWidget(self.state_combo)

        tl.addWidget(QLabel("Variant:"))
        self.variant_combo = QComboBox()
        self.variant_combo.setMinimumWidth(90)
        self.variant_combo.currentTextChanged.connect(self._on_variant_changed)
        tl.addWidget(self.variant_combo)

        tl.addWidget(QLabel("Row:"))
        self.row_combo = QComboBox()
        self.row_combo.setMinimumWidth(82)
        self.row_combo.currentIndexChanged.connect(self._on_row_changed)
        tl.addWidget(self.row_combo)

        tl.addStretch(1)

        self.ai_prompt_btn = QPushButton("Copy AI Prompt")
        self.ai_prompt_btn.clicked.connect(self._copy_ai_prompt)
        tl.addWidget(self.ai_prompt_btn)

        self.export_btn = QPushButton("Export (Ctrl+E)")
        self.export_btn.setObjectName("primaryBtn")
        self.export_btn.clicked.connect(self.open_export_dialog)
        tl.addWidget(self.export_btn)

        root.addWidget(toolbar)

        # ---- Main Split View ----
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: Editor + clickable status console
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 4, 6)
        ll.setSpacing(5)

        self.editor = CodeEditor()
        self.editor.textChanged.connect(self._on_text_changed)
        ll.addWidget(self.editor, 1)

        self.status_bar = QPushButton("Ready")
        self.status_bar.setStyleSheet(
            "text-align: left; padding: 6px 10px; background: #151722; "
            "border: 1px solid #272b3f; color: #10b981; font-family: Consolas, monospace; font-size: 11px;"
        )
        self.status_bar.clicked.connect(self._jump_to_last_error)
        ll.addWidget(self.status_bar)

        splitter.addWidget(left)

        # Right: Tabs (Live Preview, Spritesheet, Reference)
        self.tabs = QTabWidget()
        self.preview_panel = PreviewPanel()
        self.sheet_panel = SpritesheetPanel()
        self.ref_browser = QTextBrowser()
        self.ref_browser.setHtml(QUICK_REF_HTML)

        self.preview_panel.frameChanged.connect(self._on_preview_frame_changed)
        self.sheet_panel.frameSelected.connect(self._on_sheet_frame_selected)

        self.tabs.addTab(self.preview_panel, "Live Preview")
        self.tabs.addTab(self.sheet_panel, "Spritesheet")
        self.tabs.addTab(self.ref_browser, "Language Reference")
        splitter.addWidget(self.tabs)

        splitter.setSizes([640, 720])
        root.addWidget(splitter, 1)

    def _setup_shortcuts(self) -> None:
        compile_act = QAction(self)
        compile_act.setShortcut(QKeySequence("F5"))
        compile_act.triggered.connect(self.compile_current)
        self.addAction(compile_act)

        save_act = QAction(self)
        save_act.setShortcut(QKeySequence.StandardKey.Save)
        save_act.triggered.connect(self.save_file)
        self.addAction(save_act)

        open_act = QAction(self)
        open_act.setShortcut(QKeySequence.StandardKey.Open)
        open_act.triggered.connect(self.open_file_dialog)
        self.addAction(open_act)

        exp_act = QAction(self)
        exp_act.setShortcut(QKeySequence("Ctrl+E"))
        exp_act.triggered.connect(self.open_export_dialog)
        self.addAction(exp_act)

    def _populate_examples_menu(self) -> None:
        self.examples_menu.clear()
        ex_dir = self._examples_dir()
        if not ex_dir.exists():
            return
        for p in sorted(ex_dir.glob("*.spx")):
            act = QAction(p.name, self)
            act.triggered.connect(lambda _chk=False, path=p: self.load_file(path))
            self.examples_menu.addAction(act)

    def load_file(self, path: Path) -> None:
        try:
            text = path.read_text(encoding="utf-8")
        except Exception as exc:
            QMessageBox.critical(self, "Open Failed", str(exc))
            return
        self.current_path = path
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self.setWindowTitle(f"SpriteFactory — {path.name}")
        self.compile_current()

    def open_file_dialog(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Open SpriteScript",
            str(self.current_path.parent if self.current_path else self._examples_dir()),
            "SpriteScript (*.spx);;All Files (*)",
        )
        if chosen:
            self.load_file(Path(chosen))

    def save_file(self) -> None:
        if self.current_path is None:
            self.save_file_as()
            return
        try:
            self.current_path.write_text(self.editor.toPlainText(), encoding="utf-8")
            self._set_status_ok(f"Saved: {self.current_path.name}")
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))

    def save_file_as(self) -> None:
        default_dir = str(self.current_path if self.current_path else Path.cwd() / "sprite.spx")
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Save SpriteScript As",
            default_dir,
            "SpriteScript (*.spx);;All Files (*)",
        )
        if not chosen:
            return
        self.current_path = Path(chosen)
        self.setWindowTitle(f"SpriteFactory — {self.current_path.name}")
        self.save_file()

    def _on_text_changed(self) -> None:
        if self.auto_cb.isChecked():
            self._debounce.start()

    def _active_state(self) -> CompiledState | None:
        if self.project is None:
            return None
        name = self.state_combo.currentText()
        if name in self.project.states:
            return self.project.states[name]
        return next(iter(self.project.states.values()), None)

    def _set_status_ok(self, msg: str) -> None:
        self._last_error = None
        self.editor.set_error_line(None)
        self.status_bar.setText(f"OK  |  {msg}")
        self.status_bar.setStyleSheet(
            "text-align: left; padding: 6px 10px; background: #151722; "
            "border: 1px solid #059669; color: #6ee7b7; font-family: Consolas, monospace; font-size: 11px;"
        )

    def _set_status_err(self, msg: str, line: int | None = None, col: int = 1) -> None:
        self._last_error = (line, col) if line is not None else None
        self.editor.set_error_line(line)
        self.status_bar.setText(f"ERR |  {msg}  (click to jump)")
        self.status_bar.setStyleSheet(
            "text-align: left; padding: 6px 10px; background: #261418; "
            "border: 1px solid #ef4444; color: #fca5a5; font-family: Consolas, monospace; font-size: 11px;"
        )

    def _set_status_compiling(self) -> None:
        self.status_bar.setText("RUN |  Compiling in background…")
        self.status_bar.setStyleSheet(
            "text-align: left; padding: 6px 10px; background: #261e0f; "
            "border: 1px solid #f59e0b; color: #fde68a; font-family: Consolas, monospace; font-size: 11px;"
        )

    def _jump_to_last_error(self) -> None:
        if self._last_error is not None:
            self.editor.jump_to_line(self._last_error[0], self._last_error[1])

    def _apply_compiled_project(self, proj: CompiledProject, prev_state: str, prev_row: int) -> None:
        self.project = proj

        # Update variant dropdown
        self.variant_combo.blockSignals(True)
        self.variant_combo.clear()
        self.variant_combo.addItems(proj.variants)
        v_idx = self.variant_combo.findText(proj.active_variant)
        self.variant_combo.setCurrentIndex(max(0, v_idx))
        self.variant_combo.blockSignals(False)

        # Update state dropdown
        self.state_combo.blockSignals(True)
        self.state_combo.clear()
        self.state_combo.addItems(list(proj.states.keys()))
        s_idx = self.state_combo.findText(prev_state)
        self.state_combo.setCurrentIndex(max(0, s_idx))
        self.state_combo.blockSignals(False)

        st = self._active_state()
        if st is not None:
            self._sync_rows(st, prev_row)
            self.preview_panel.set_state(st, row=max(0, self.row_combo.currentIndex()), seamless_default=proj.seamless)
            self.sheet_panel.set_state(st, sel_row=max(0, self.row_combo.currentIndex()), sel_frame=self.preview_panel.current_frame)

        ss_info = f" · {proj.supersample}× SS" if proj.supersample > 1 else ""
        seam_info = " · seamless" if proj.seamless else ""
        th_info = f" · {proj.workers_used} threads" if proj.workers_used > 1 else ""
        self._set_status_ok(
            f"{proj.name} · {proj.width}×{proj.height}{ss_info}{seam_info} · "
            f"{len(proj.states)} state(s) · {len(proj.variants)} variant(s){th_info} · {proj.compile_ms:.1f} ms"
        )

    def _on_worker_finished(self, gen: int, proj: object) -> None:
        if gen == self._compile_gen and isinstance(proj, CompiledProject):
            self._apply_compiled_project(
                proj,
                self.state_combo.currentText(),
                max(0, self.row_combo.currentIndex()),
            )
        self._worker = None
        if self._pending_recompile:
            self._pending_recompile = False
            self.compile_current(sync=False)

    def _on_worker_failed(self, gen: int, msg: str, line: object, col: int) -> None:
        if gen == self._compile_gen:
            err_line = int(line) if isinstance(line, int) else None
            self._set_status_err(msg, err_line, col)
        self._worker = None
        if self._pending_recompile:
            self._pending_recompile = False
            self.compile_current(sync=False)

    def compile_current(self, sync: bool = False) -> None:
        source = self.editor.toPlainText()
        prev_variant = self.variant_combo.currentText() or "default"
        prev_state = self.state_combo.currentText()
        prev_row = max(0, self.row_combo.currentIndex())

        if sync:
            try:
                proj = compile_script(source, variant=prev_variant)
            except SpriteRuntimeError as exc:
                if "Unknown variant" in exc.message and prev_variant != "default":
                    try:
                        proj = compile_script(source, variant="default")
                    except (SpriteSyntaxError, SpriteRuntimeError) as inner:
                        self._set_status_err(str(inner), inner.line, inner.col)
                        return
                else:
                    self._set_status_err(str(exc), exc.line, exc.col)
                    return
            except SpriteSyntaxError as exc:
                self._set_status_err(str(exc), exc.line, exc.col)
                return
            except Exception as exc:
                self._set_status_err(str(exc))
                return
            self._apply_compiled_project(proj, prev_state, prev_row)
            return

        if self._worker is not None and self._worker.isRunning():
            self._pending_recompile = True
            return

        self._compile_gen += 1
        self._set_status_compiling()
        worker = _CompileWorker(self._compile_gen, source, prev_variant)
        worker.finishedProject.connect(self._on_worker_finished)
        worker.failedCompile.connect(self._on_worker_failed)
        self._worker = worker
        worker.start()

    def _sync_rows(self, st: CompiledState, desired_row: int = 0) -> None:
        self.row_combo.blockSignals(True)
        self.row_combo.clear()
        self.row_combo.addItems(st.row_names)
        self.row_combo.setCurrentIndex(max(0, min(desired_row, st.rows - 1)))
        self.row_combo.setEnabled(st.rows > 1)
        self.row_combo.blockSignals(False)

    def _on_state_changed(self, _name: str) -> None:
        st = self._active_state()
        if st is None or self.project is None:
            return
        self._sync_rows(st, 0)
        self.preview_panel.set_state(st, row=0, seamless_default=self.project.seamless)
        self.sheet_panel.set_state(st, sel_row=0, sel_frame=self.preview_panel.current_frame)

    def _on_variant_changed(self, _name: str) -> None:
        if self.project is not None:
            self.compile_current()

    def _on_row_changed(self, row: int) -> None:
        if row < 0:
            return
        self.preview_panel.set_row(row)
        self.sheet_panel.set_selection(row, self.preview_panel.current_frame)

    def _on_preview_frame_changed(self, frame: int) -> None:
        self.sheet_panel.set_selection(max(0, self.row_combo.currentIndex()), frame)

    def _on_sheet_frame_selected(self, row: int, frame: int) -> None:
        self.row_combo.blockSignals(True)
        self.row_combo.setCurrentIndex(row)
        self.row_combo.blockSignals(False)
        self.preview_panel.set_row(row)
        self.preview_panel.set_frame(frame)
        self.tabs.setCurrentIndex(0)

    def _copy_ai_prompt(self) -> None:
        QApplication.clipboard().setText(AI_PROMPT_TEMPLATE)
        self._set_status_ok("AI SpriteScript prompt copied to clipboard")

    def open_export_dialog(self) -> None:
        st = self._active_state()
        if self.project is None or st is None:
            QMessageBox.information(self, "Nothing to Export", "Compile a valid SpriteScript first.")
            return
        mode, cols = self.sheet_panel.current_layout()
        dlg = ExportDialog(
            source=self.editor.toPlainText(),
            project=self.project,
            state=st,
            row=max(0, self.row_combo.currentIndex()),
            frame=self.preview_panel.current_frame,
            default_layout=mode,
            default_cols=cols,
            parent=self,
        )
        dlg.exec()
