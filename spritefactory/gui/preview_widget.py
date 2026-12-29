"""Live animated preview canvas and playback controls for SpriteFactory."""

from __future__ import annotations

from PIL import Image
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..engine.evaluator import CompiledState


def pil_to_qimage(img: Image.Image) -> QImage:
    """Safely convert a PIL RGBA Image to an owning QImage."""
    rgba = img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()


def _draw_background(painter: QPainter, x: int, y: int, w: int, h: int, mode: str) -> None:
    if mode == "Dark":
        painter.fillRect(x, y, w, h, QColor("#12141f"))
    elif mode == "Light":
        painter.fillRect(x, y, w, h, QColor("#e2e8f0"))
    elif mode == "Grass":
        painter.fillRect(x, y, w, h, QColor("#51752e"))
    elif mode == "Endland":
        painter.fillRect(x, y, w, h, QColor("#241938"))
    else:  # Checkerboard
        cell = 8
        c1 = QColor("#1f2433")
        c2 = QColor("#151824")
        painter.save()
        painter.setClipRect(x, y, w, h)
        for cy in range(y, y + h, cell):
            row_idx = (cy - y) // cell
            for cx in range(x, x + w, cell):
                col_idx = (cx - x) // cell
                painter.fillRect(cx, cy, cell, cell, c1 if (row_idx + col_idx) % 2 == 0 else c2)
        painter.restore()


class PreviewCanvas(QWidget):
    zoomChanged = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.images: list[tuple[str, QImage]] = []
        self.zoom = 4
        self.bg_mode = "Checkerboard"
        self.show_grid = True
        self.seamless_3x3 = False
        self.all_rows = False
        self.setMinimumSize(200, 200)

    def set_frames(self, items: list[tuple[str, Image.Image]]) -> None:
        self.images = [(label, pil_to_qimage(img)) for label, img in items]
        self._update_canvas_size()
        self.update()

    def set_zoom(self, zoom: int) -> None:
        z = max(1, min(16, int(zoom)))
        if z != self.zoom:
            self.zoom = z
            self._update_canvas_size()
            self.update()

    def _update_canvas_size(self) -> None:
        if not self.images:
            self.setFixedSize(256, 256)
            return
        z = self.zoom
        fw = self.images[0][1].width()
        fh = self.images[0][1].height()
        pad = 24
        if self.all_rows and len(self.images) > 1:
            gap = 18
            total_w = len(self.images) * (fw * z) + (len(self.images) - 1) * gap + pad * 2
            total_h = fh * z + 24 + pad * 2
        elif self.seamless_3x3:
            total_w = fw * 3 * z + pad * 2
            total_h = fh * 3 * z + pad * 2
        else:
            total_w = fw * z + pad * 2
            total_h = fh * z + pad * 2
        self.setFixedSize(max(240, total_w), max(240, total_h))

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = 1 if event.angleDelta().y() > 0 else -1
            new_z = max(1, min(16, self.zoom + delta))
            if new_z != self.zoom:
                self.set_zoom(new_z)
                self.zoomChanged.emit(new_z)
            event.accept()
            return
        super().wheelEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0d0e14"))
        if not self.images:
            painter.setPen(QColor("#64748b"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No compiled sprite")
            return

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        z = self.zoom
        fw = self.images[0][1].width()
        fh = self.images[0][1].height()
        dw = fw * z
        dh = fh * z

        if self.all_rows and len(self.images) > 1:
            gap = 18
            total_w = len(self.images) * dw + (len(self.images) - 1) * gap
            start_x = (self.width() - total_w) // 2
            start_y = (self.height() - dh - 20) // 2
            for idx, (label, qimg) in enumerate(self.images):
                ox = start_x + idx * (dw + gap)
                _draw_background(painter, ox, start_y, dw, dh, self.bg_mode)
                painter.drawImage(ox, start_y, qimg.scaled(dw, dh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation))
                painter.setPen(QPen(QColor("#3b4261"), 1))
                painter.drawRect(ox, start_y, dw, dh)
                painter.setPen(QColor("#fde68a"))
                painter.drawText(ox, start_y + dh + 16, dw, 18, Qt.AlignmentFlag.AlignCenter, label)
            return

        qimg = self.images[0][1]
        if self.seamless_3x3:
            tw = dw * 3
            th = dh * 3
            ox = (self.width() - tw) // 2
            oy = (self.height() - th) // 2
            _draw_background(painter, ox, oy, tw, th, self.bg_mode)
            scaled = qimg.scaled(dw, dh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
            for ty in range(3):
                for tx in range(3):
                    painter.drawImage(ox + tx * dw, oy + ty * dh, scaled)
            # Highlight center tile
            painter.setPen(QPen(QColor(245, 158, 11, 160), 1))
            painter.drawRect(ox + dw, oy + dh, dw, dh)
            painter.setPen(QPen(QColor("#3b4261"), 1))
            painter.drawRect(ox, oy, tw, th)
            return

        ox = (self.width() - dw) // 2
        oy = (self.height() - dh) // 2
        _draw_background(painter, ox, oy, dw, dh, self.bg_mode)
        scaled = qimg.scaled(dw, dh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
        painter.drawImage(ox, oy, scaled)

        if self.show_grid and z >= 4:
            painter.setPen(QPen(QColor(255, 255, 255, 32), 1))
            for gx in range(1, fw):
                px = ox + gx * z
                painter.drawLine(px, oy, px, oy + dh)
            for gy in range(1, fh):
                py = oy + gy * z
                painter.drawLine(ox, py, ox + dw, py)

        painter.setPen(QPen(QColor("#3b4261"), 1))
        painter.drawRect(ox, oy, dw, dh)


class PreviewPanel(QWidget):
    frameChanged = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.state: CompiledState | None = None
        self.current_row = 0
        self.current_frame = 0
        self.playing = True
        self.ping_pong = False
        self._direction = 1

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top toolbar
        top_bar = QWidget()
        top_bar.setObjectName("subToolbar")
        tl = QHBoxLayout(top_bar)
        tl.setContentsMargins(8, 6, 8, 6)
        tl.setSpacing(8)

        tl.addWidget(QLabel("Zoom:"))
        self.zoom_combo = QComboBox()
        for z in (1, 2, 3, 4, 6, 8, 12, 16):
            self.zoom_combo.addItem(f"{z}×", z)
        self.zoom_combo.setCurrentIndex(3)  # 4x
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_combo)
        tl.addWidget(self.zoom_combo)

        tl.addWidget(QLabel("BG:"))
        self.bg_combo = QComboBox()
        self.bg_combo.addItems(["Checkerboard", "Dark", "Light", "Grass", "Endland"])
        self.bg_combo.currentTextChanged.connect(self._on_bg_changed)
        tl.addWidget(self.bg_combo)

        self.grid_cb = QCheckBox("Pixel Grid")
        self.grid_cb.setChecked(True)
        self.grid_cb.toggled.connect(self._on_options_changed)
        tl.addWidget(self.grid_cb)

        self.seamless_cb = QCheckBox("3×3 Seamless")
        self.seamless_cb.toggled.connect(self._on_options_changed)
        tl.addWidget(self.seamless_cb)

        self.all_rows_cb = QCheckBox("All Rows")
        self.all_rows_cb.toggled.connect(self._on_options_changed)
        tl.addWidget(self.all_rows_cb)

        tl.addStretch(1)
        layout.addWidget(top_bar)

        # Scrollable canvas
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas = PreviewCanvas()
        self.canvas.zoomChanged.connect(self._sync_zoom_combo)
        self.scroll.setWidget(self.canvas)
        layout.addWidget(self.scroll, 1)

        # Bottom playback bar
        bot_bar = QWidget()
        bot_bar.setObjectName("subToolbar")
        bl = QHBoxLayout(bot_bar)
        bl.setContentsMargins(8, 6, 8, 6)
        bl.setSpacing(8)

        self.play_btn = QPushButton("Pause")
        self.play_btn.setCheckable(True)
        self.play_btn.setChecked(True)
        self.play_btn.clicked.connect(self._toggle_play)
        bl.addWidget(self.play_btn)

        self.prev_btn = QPushButton("◀")
        self.prev_btn.setFixedWidth(30)
        self.prev_btn.clicked.connect(self._prev_frame)
        bl.addWidget(self.prev_btn)

        self.next_btn = QPushButton("▶")
        self.next_btn.setFixedWidth(30)
        self.next_btn.clicked.connect(self._next_frame)
        bl.addWidget(self.next_btn)

        self.scrubber = QSlider(Qt.Orientation.Horizontal)
        self.scrubber.setMinimum(0)
        self.scrubber.setMaximum(0)
        self.scrubber.valueChanged.connect(self._on_scrub)
        bl.addWidget(self.scrubber, 1)

        self.frame_label = QLabel("F 1/1")
        self.frame_label.setMinimumWidth(56)
        self.frame_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bl.addWidget(self.frame_label)

        bl.addWidget(QLabel("FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 60)
        self.fps_spin.setValue(8)
        self.fps_spin.valueChanged.connect(self._restart_timer)
        bl.addWidget(self.fps_spin)

        self.pingpong_cb = QCheckBox("Ping-Pong")
        self.pingpong_cb.toggled.connect(self._on_pingpong_toggled)
        bl.addWidget(self.pingpong_cb)

        layout.addWidget(bot_bar)

    def set_state(self, state: CompiledState, row: int = 0, seamless_default: bool = False) -> None:
        self.state = state
        self.current_row = max(0, min(row, state.rows - 1))
        self.current_frame = min(self.current_frame, max(0, state.frames - 1))
        self._direction = 1

        self.scrubber.blockSignals(True)
        self.scrubber.setMaximum(max(0, state.frames - 1))
        self.scrubber.setValue(self.current_frame)
        self.scrubber.blockSignals(False)

        self.fps_spin.blockSignals(True)
        self.fps_spin.setValue(max(1, min(60, state.fps)))
        self.fps_spin.blockSignals(False)

        self.seamless_cb.blockSignals(True)
        self.seamless_cb.setChecked(seamless_default)
        self.seamless_cb.blockSignals(False)
        self.canvas.seamless_3x3 = seamless_default

        self.all_rows_cb.setEnabled(state.rows > 1)
        if state.rows <= 1:
            self.canvas.all_rows = False
            self.all_rows_cb.blockSignals(True)
            self.all_rows_cb.setChecked(False)
            self.all_rows_cb.blockSignals(False)

        self._render_current()
        self._restart_timer()

    def set_row(self, row: int) -> None:
        if self.state is None:
            return
        self.current_row = max(0, min(row, self.state.rows - 1))
        self._render_current()

    def set_frame(self, frame: int) -> None:
        if self.state is None:
            return
        self.current_frame = max(0, min(frame, self.state.frames - 1))
        self.scrubber.blockSignals(True)
        self.scrubber.setValue(self.current_frame)
        self.scrubber.blockSignals(False)
        self._render_current()

    def _render_current(self) -> None:
        if self.state is None:
            self.canvas.set_frames([])
            self.frame_label.setText("F 0/0")
            return
        f = self.current_frame
        if self.canvas.all_rows and self.state.rows > 1:
            items = [
                (self.state.row_names[r], self.state.grid[r][f].to_pil_image())
                for r in range(self.state.rows)
            ]
        else:
            r = max(0, min(self.current_row, self.state.rows - 1))
            items = [(self.state.row_names[r], self.state.grid[r][f].to_pil_image())]
        self.canvas.set_frames(items)
        self.frame_label.setText(f"F {f + 1}/{self.state.frames}")

    def _restart_timer(self) -> None:
        if self.playing and self.state is not None and self.state.frames > 1:
            interval = max(16, int(round(1000.0 / max(1, self.fps_spin.value()))))
            self.timer.start(interval)
        else:
            self.timer.stop()

    def _on_tick(self) -> None:
        if self.state is None or self.state.frames <= 1:
            return
        n = self.state.frames
        if self.ping_pong:
            nxt = self.current_frame + self._direction
            if nxt >= n:
                self._direction = -1
                nxt = max(0, n - 2)
            elif nxt < 0:
                self._direction = 1
                nxt = min(n - 1, 1)
            self.current_frame = nxt
        else:
            self.current_frame = (self.current_frame + 1) % n
        self.scrubber.blockSignals(True)
        self.scrubber.setValue(self.current_frame)
        self.scrubber.blockSignals(False)
        self._render_current()
        self.frameChanged.emit(self.current_frame)

    def _toggle_play(self, checked: bool) -> None:
        self.playing = checked
        self.play_btn.setText("Pause" if checked else "Play")
        self._restart_timer()

    def _prev_frame(self) -> None:
        if self.state is None:
            return
        self.current_frame = (self.current_frame - 1) % max(1, self.state.frames)
        self.scrubber.blockSignals(True)
        self.scrubber.setValue(self.current_frame)
        self.scrubber.blockSignals(False)
        self._render_current()
        self.frameChanged.emit(self.current_frame)

    def _next_frame(self) -> None:
        if self.state is None:
            return
        self.current_frame = (self.current_frame + 1) % max(1, self.state.frames)
        self.scrubber.blockSignals(True)
        self.scrubber.setValue(self.current_frame)
        self.scrubber.blockSignals(False)
        self._render_current()
        self.frameChanged.emit(self.current_frame)

    def _on_scrub(self, val: int) -> None:
        self.current_frame = val
        self._render_current()
        self.frameChanged.emit(val)

    def _on_zoom_combo(self) -> None:
        z = self.zoom_combo.currentData()
        if z:
            self.canvas.set_zoom(int(z))

    def _sync_zoom_combo(self, z: int) -> None:
        idx = self.zoom_combo.findData(z)
        if idx >= 0:
            self.zoom_combo.blockSignals(True)
            self.zoom_combo.setCurrentIndex(idx)
            self.zoom_combo.blockSignals(False)

    def _on_bg_changed(self, text: str) -> None:
        self.canvas.bg_mode = text
        self.canvas.update()

    def _on_options_changed(self) -> None:
        self.canvas.show_grid = self.grid_cb.isChecked()
        self.canvas.seamless_3x3 = self.seamless_cb.isChecked()
        self.canvas.all_rows = self.all_rows_cb.isChecked()
        self.canvas._update_canvas_size()
        self._render_current()

    def _on_pingpong_toggled(self, checked: bool) -> None:
        self.ping_pong = checked
        self._direction = 1
