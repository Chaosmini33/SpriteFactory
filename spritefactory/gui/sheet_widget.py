"""Spritesheet preview panel with layout controls and clickable frame selection."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..engine.evaluator import CompiledState
from ..engine.exporter import build_spritesheet
from .preview_widget import _draw_background, pil_to_qimage


class _SheetCanvas(QWidget):
    cellClicked = Signal(int, int)  # row, frame

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.qimg = None
        self.zoom = 2
        self.show_grid = True
        self.fw = 64
        self.fh = 64
        self.cols = 1
        self.rows = 1
        self.layout_mode = "auto"
        self.state_frames = 1
        self.state_rows = 1
        self.sel_row = 0
        self.sel_frame = 0
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_sheet(
        self,
        state: CompiledState,
        layout_mode: str,
        grid_cols: int | None,
    ) -> tuple[int, int]:
        sheet = build_spritesheet(state, layout=layout_mode, grid_cols=grid_cols)
        self.qimg = pil_to_qimage(sheet)
        sample = state.grid[0][0]
        self.fw = sample.width
        self.fh = sample.height
        self.cols = max(1, sheet.width // self.fw)
        self.rows = max(1, sheet.height // self.fh)
        self.layout_mode = layout_mode
        self.state_frames = state.frames
        self.state_rows = state.rows
        self._update_size()
        self.update()
        return sheet.width, sheet.height

    def set_zoom(self, zoom: int) -> None:
        self.zoom = max(1, min(6, int(zoom)))
        self._update_size()
        self.update()

    def _update_size(self) -> None:
        if self.qimg is None:
            self.setFixedSize(200, 120)
            return
        self.setFixedSize(self.qimg.width() * self.zoom + 16, self.qimg.height() * self.zoom + 16)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.qimg is None or event.button() != Qt.MouseButton.LeftButton:
            return
        x = int(event.position().x()) - 8
        y = int(event.position().y()) - 8
        if x < 0 or y < 0:
            return
        c = x // (self.fw * self.zoom)
        r = y // (self.fh * self.zoom)
        if 0 <= c < self.cols and 0 <= r < self.rows:
            if self.state_rows > 1 and self.layout_mode in ("auto", "rows", "horizontal"):
                self.cellClicked.emit(r, c)
            else:
                flat_idx = r * self.cols + c
                sr = flat_idx // max(1, self.state_frames)
                sf = flat_idx % max(1, self.state_frames)
                if sr < self.state_rows:
                    self.cellClicked.emit(sr, sf)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0d0e14"))
        if self.qimg is None:
            painter.setPen(QColor("#64748b"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No spritesheet")
            return
        ox, oy = 8, 8
        dw = self.qimg.width() * self.zoom
        dh = self.qimg.height() * self.zoom
        _draw_background(painter, ox, oy, dw, dh, "Checkerboard")
        painter.drawImage(
            ox,
            oy,
            self.qimg.scaled(dw, dh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation),
        )
        if self.show_grid:
            painter.setPen(QPen(QColor(255, 255, 255, 50), 1))
            for c in range(self.cols + 1):
                px = ox + c * self.fw * self.zoom
                painter.drawLine(px, oy, px, oy + dh)
            for r in range(self.rows + 1):
                py = oy + r * self.fh * self.zoom
                painter.drawLine(ox, py, ox + dw, py)

        # Highlight active cell
        if self.state_rows > 1 and self.layout_mode in ("auto", "rows", "horizontal"):
            hc, hr = self.sel_frame, self.sel_row
        else:
            flat = self.sel_row * self.state_frames + self.sel_frame
            hc, hr = flat % self.cols, flat // self.cols
        if 0 <= hc < self.cols and 0 <= hr < self.rows:
            painter.setPen(QPen(QColor("#f59e0b"), 2))
            painter.drawRect(
                ox + hc * self.fw * self.zoom + 1,
                oy + hr * self.fh * self.zoom + 1,
                self.fw * self.zoom - 2,
                self.fh * self.zoom - 2,
            )


class SpritesheetPanel(QWidget):
    frameSelected = Signal(int, int)  # row, frame

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.state: CompiledState | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QWidget()
        bar.setObjectName("subToolbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(8, 6, 8, 6)
        bl.setSpacing(8)

        bl.addWidget(QLabel("Layout:"))
        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Auto", "auto")
        self.layout_combo.addItem("Horizontal", "horizontal")
        self.layout_combo.addItem("Vertical", "vertical")
        self.layout_combo.addItem("Grid", "grid")
        self.layout_combo.currentIndexChanged.connect(self._rebuild)
        bl.addWidget(self.layout_combo)

        bl.addWidget(QLabel("Cols:"))
        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 64)
        self.cols_spin.setValue(4)
        self.cols_spin.setEnabled(False)
        self.cols_spin.valueChanged.connect(self._rebuild)
        bl.addWidget(self.cols_spin)

        bl.addWidget(QLabel("Zoom:"))
        self.zoom_combo = QComboBox()
        for z in (1, 2, 3, 4):
            self.zoom_combo.addItem(f"{z}×", z)
        self.zoom_combo.setCurrentIndex(1)  # 2x
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_changed)
        bl.addWidget(self.zoom_combo)

        self.grid_cb = QCheckBox("Grid Lines")
        self.grid_cb.setChecked(True)
        self.grid_cb.toggled.connect(self._on_grid_toggled)
        bl.addWidget(self.grid_cb)

        bl.addStretch(1)
        self.info_label = QLabel("—")
        bl.addWidget(self.info_label)
        layout.addWidget(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.canvas = _SheetCanvas()
        self.canvas.cellClicked.connect(self._on_cell_clicked)
        self.scroll.setWidget(self.canvas)
        layout.addWidget(self.scroll, 1)

    def current_layout(self) -> tuple[str, int | None]:
        mode = str(self.layout_combo.currentData())
        cols = self.cols_spin.value() if mode == "grid" else None
        return mode, cols

    def set_state(self, state: CompiledState, sel_row: int = 0, sel_frame: int = 0) -> None:
        self.state = state
        self.canvas.sel_row = sel_row
        self.canvas.sel_frame = sel_frame
        self._rebuild()

    def set_selection(self, row: int, frame: int) -> None:
        self.canvas.sel_row = row
        self.canvas.sel_frame = frame
        self.canvas.update()

    def _rebuild(self) -> None:
        mode = str(self.layout_combo.currentData())
        self.cols_spin.setEnabled(mode == "grid")
        if self.state is None:
            self.info_label.setText("—")
            return
        cols = self.cols_spin.value() if mode == "grid" else None
        sw, sh = self.canvas.set_sheet(self.state, mode, cols)
        self.info_label.setText(
            f"{sw} × {sh} px · {self.state.frames} frames × {self.state.rows} row(s)"
        )

    def _on_zoom_changed(self) -> None:
        z = self.zoom_combo.currentData()
        if z:
            self.canvas.set_zoom(int(z))

    def _on_grid_toggled(self, checked: bool) -> None:
        self.canvas.show_grid = checked
        self.canvas.update()

    def _on_cell_clicked(self, row: int, frame: int) -> None:
        self.canvas.sel_row = row
        self.canvas.sel_frame = frame
        self.canvas.update()
        self.frameSelected.emit(row, frame)
