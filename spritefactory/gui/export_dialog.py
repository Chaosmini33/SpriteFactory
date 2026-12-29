"""Export dialog for PNG, Spritesheet, Animated GIF, Individual Frames, and ZIP Bundles."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..engine.evaluator import CompiledProject, CompiledState
from ..engine.exporter import (
    build_spritesheet,
    export_bundle_zip,
    export_frames,
    export_gif,
    export_png,
)


class ExportDialog(QDialog):
    def __init__(
        self,
        source: str,
        project: CompiledProject,
        state: CompiledState,
        row: int,
        frame: int,
        default_layout: str = "auto",
        default_cols: int | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Export — {project.name} ({state.name})")
        self.setMinimumWidth(460)
        self.source = source
        self.project = project
        self.state = state
        self.row = row
        self.frame = frame

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.format_combo = QComboBox()
        self.format_combo.addItem("Spritesheet PNG (active state)", "sheet")
        self.format_combo.addItem("Current Frame PNG", "png")
        self.format_combo.addItem("Animated GIF (active row)", "gif")
        self.format_combo.addItem("Individual Frame PNGs (folder)", "frames")
        self.format_combo.addItem("Full Project ZIP Bundle (+ metadata.json)", "zip")
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        form.addRow("Export Format:", self.format_combo)

        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Auto", "auto")
        self.layout_combo.addItem("Horizontal", "horizontal")
        self.layout_combo.addItem("Vertical", "vertical")
        self.layout_combo.addItem("Grid", "grid")
        idx = self.layout_combo.findData(default_layout)
        if idx >= 0:
            self.layout_combo.setCurrentIndex(idx)
        self.layout_combo.currentIndexChanged.connect(self._on_layout_changed)
        form.addRow("Sheet Layout:", self.layout_combo)

        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 64)
        self.cols_spin.setValue(default_cols or 4)
        self.cols_spin.setEnabled(default_layout == "grid")
        form.addRow("Grid Columns:", self.cols_spin)

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 60)
        self.fps_spin.setValue(max(1, min(60, state.fps)))
        form.addRow("GIF FPS:", self.fps_spin)

        self.all_variants_cb = QCheckBox(
            f"Include all variants ({len(project.variants)}: {', '.join(project.variants)})"
        )
        self.all_variants_cb.setChecked(len(project.variants) > 1)
        form.addRow("Variants:", self.all_variants_cb)

        path_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self._browse)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(self.browse_btn)
        form.addRow("Output Path:", path_row)

        layout.addLayout(form)

        self.hint_label = QLabel("")
        self.hint_label.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(self.hint_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.export_btn = QPushButton("Export")
        self.export_btn.setObjectName("primaryBtn")
        self.export_btn.clicked.connect(self._run_export)
        buttons.addButton(self.export_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._on_format_changed()

    def _default_filename(self) -> str:
        fmt = str(self.format_combo.currentData())
        var = "" if self.project.active_variant == "default" else f"_{self.project.active_variant}"
        base = f"{self.project.name}{var}_{self.state.name}"
        out_dir = Path.cwd() / "output"
        if fmt == "sheet":
            return str(out_dir / f"{base}_sheet.png")
        if fmt == "png":
            return str(out_dir / f"{base}_r{self.row}_f{self.frame:02d}.png")
        if fmt == "gif":
            return str(out_dir / f"{base}.gif")
        if fmt == "frames":
            return str(out_dir / f"{base}_frames")
        return str(out_dir / f"{self.project.name}_bundle.zip")

    def _on_format_changed(self) -> None:
        fmt = str(self.format_combo.currentData())
        uses_layout = fmt in ("sheet", "zip")
        self.layout_combo.setEnabled(uses_layout)
        self.cols_spin.setEnabled(uses_layout and self.layout_combo.currentData() == "grid")
        self.fps_spin.setEnabled(fmt == "gif")
        self.all_variants_cb.setEnabled(fmt == "zip" and len(self.project.variants) > 1)
        self.path_edit.setText(self._default_filename())

        hints = {
            "sheet": "Exports a transparent RGBA PNG spritesheet for the active state and variant.",
            "png": "Exports the currently selected frame as a transparent RGBA PNG.",
            "gif": "Exports the active row as a looping animated GIF with transparency.",
            "frames": "Exports every frame as an individual RGBA PNG inside the chosen directory.",
            "zip": "Exports spritesheets + frame0 previews + metadata.json in a ZIP archive.",
        }
        self.hint_label.setText(hints.get(fmt, ""))

    def _on_layout_changed(self) -> None:
        self.cols_spin.setEnabled(self.layout_combo.currentData() == "grid")

    def _browse(self) -> None:
        fmt = str(self.format_combo.currentData())
        cur = self.path_edit.text().strip()
        if fmt == "frames":
            chosen = QFileDialog.getExistingDirectory(self, "Choose Output Directory", cur)
            if chosen:
                self.path_edit.setText(chosen)
            return
        filters = {
            "sheet": "PNG Image (*.png)",
            "png": "PNG Image (*.png)",
            "gif": "Animated GIF (*.gif)",
            "zip": "ZIP Archive (*.zip)",
        }
        chosen, _ = QFileDialog.getSaveFileName(self, "Save Export As", cur, filters[fmt])
        if chosen:
            self.path_edit.setText(chosen)

    def _run_export(self) -> None:
        out_path = self.path_edit.text().strip()
        if not out_path:
            QMessageBox.warning(self, "Missing Path", "Please choose an output path.")
            return
        fmt = str(self.format_combo.currentData())
        sheet_layout = str(self.layout_combo.currentData())
        grid_cols = self.cols_spin.value() if sheet_layout == "grid" else None

        try:
            if fmt == "sheet":
                sheet = build_spritesheet(self.state, layout=sheet_layout, grid_cols=grid_cols)
                p = export_png(sheet, out_path)
                msg = f"Exported spritesheet ({sheet.width}×{sheet.height} px):\n{p}"
            elif fmt == "png":
                img = self.state.grid[self.row][self.frame].to_pil_image()
                p = export_png(img, out_path)
                msg = f"Exported frame ({img.width}×{img.height} px):\n{p}"
            elif fmt == "gif":
                p = export_gif(self.state, out_path, row=self.row, fps=self.fps_spin.value())
                msg = f"Exported animated GIF ({self.state.frames} frames @ {self.fps_spin.value()} FPS):\n{p}"
            elif fmt == "frames":
                written = export_frames(self.state, out_path, prefix=f"{self.project.name}_{self.state.name}")
                msg = f"Exported {len(written)} PNG frame(s) to:\n{out_path}"
            else:
                p = export_bundle_zip(
                    self.source,
                    out_path,
                    all_variants=self.all_variants_cb.isChecked(),
                    layout=sheet_layout,
                    active_variant=self.project.active_variant,
                    grid_cols=grid_cols,
                )
                msg = f"Exported ZIP bundle:\n{p}"
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))
            return

        QMessageBox.information(self, "Export Complete", msg)
        self.accept()
