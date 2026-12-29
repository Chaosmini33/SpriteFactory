"""SpriteScript code editor with line numbers, current-line highlight, and syntax highlighting."""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

KEYWORDS = (
    "sprite", "size", "fps", "seamless", "supersample", "layout",
    "palette", "variant", "color", "static", "layer", "state", "anim",
    "from", "frames", "rows", "row_names", "let", "fn", "return",
    "for", "in", "step", "if", "elif", "else", "and", "or", "not",
    "on", "frame", "true", "false",
)

BUILTINS = (
    "pixel", "set", "clear", "clear_rect", "rect", "rect_outline",
    "hline", "vline", "line", "circle", "circle_outline",
    "ellipse", "ellipse_outline", "poly", "gradient_rect", "radial_glow",
    "outline", "shadow", "shift", "flip_x", "flip_y", "replace_color", "blit",
    "rgb", "rgba", "alpha", "mix", "darken", "lighten",
    "sin", "cos", "tan", "sqrt", "abs", "floor", "ceil", "round",
    "min", "max", "clamp", "lerp", "hypot", "hash2", "noise2", "len", "int", "float",
)


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    if italic:
        f.setFontItalic(True)
    return f


class SpriteScriptHighlighter(QSyntaxHighlighter):
    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []

        kw_pattern = r"\b(" + "|".join(KEYWORDS) + r")\b"
        self.rules.append((re.compile(kw_pattern), _fmt("#f59e0b", bold=True)))

        bi_pattern = r"\b(" + "|".join(BUILTINS) + r")\b(?=\s*\()"
        self.rules.append((re.compile(bi_pattern), _fmt("#38bdf8")))

        self.rules.append((re.compile(r"\b\d+(?:\.\d+)?\b"), _fmt("#d946ef")))
        self.rules.append((re.compile(r"#[0-9a-fA-F]{3,8}\b"), _fmt("#f472b6", bold=True)))
        self.rules.append((re.compile(r'"(?:\\.|[^"\\])*"'), _fmt("#10b981")))
        self.rules.append((re.compile(r"'(?:\\.|[^'\\])*'"), _fmt("#10b981")))
        self.comment_slash = re.compile(r"//.*$")
        self.comment_hash = re.compile(r"#(?![0-9a-fA-F]{3,8}\b).*$")

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self.rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)
        # Apply color swatch background highlight for hex literals when valid
        for match in re.finditer(r"#[0-9a-fA-F]{3,8}\b", text):
            raw = match.group(0)[1:]
            if len(raw) in (3, 4, 6, 8):
                try:
                    hex6 = raw
                    if len(raw) in (3, 4):
                        hex6 = raw[0] * 2 + raw[1] * 2 + raw[2] * 2
                    elif len(raw) == 8:
                        hex6 = raw[:6]
                    bg = QColor("#" + hex6)
                    lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
                    fg = QColor("#0d0e14") if lum > 140 else QColor("#f8fafc")
                    cf = QTextCharFormat()
                    cf.setBackground(bg)
                    cf.setForeground(fg)
                    cf.setFontWeight(QFont.Weight.Bold)
                    self.setFormat(match.start(), match.end() - match.start(), cf)
                except Exception:
                    pass
        # Comments override everything inside them
        comment_fmt = _fmt("#64748b", italic=True)
        for cpat in (self.comment_slash, self.comment_hash):
            m = cpat.search(text)
            if m:
                # Avoid cutting inside a quoted string on simple heuristic
                prefix = text[: m.start()]
                if prefix.count('"') % 2 == 0 and prefix.count("'") % 2 == 0:
                    self.setFormat(m.start(), len(text) - m.start(), comment_fmt)


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditor") -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self.editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        font = QFont("Cascadia Code")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(10)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))

        self.line_number_area = _LineNumberArea(self)
        self.highlighter = SpriteScriptHighlighter(self.document())

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._highlight_current_line)

        self._error_line: int | None = None
        self._update_line_number_area_width(0)
        self._highlight_current_line()

    def line_number_area_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_number_area_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor("#11131d"))
        block = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        cur_num = self.textCursor().blockNumber()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_num + 1)
                if self._error_line is not None and block_num + 1 == self._error_line:
                    painter.setPen(QColor("#f87171"))
                elif block_num == cur_num:
                    painter.setPen(QColor("#fde68a"))
                else:
                    painter.setPen(QColor("#5b637d"))
                painter.drawText(
                    0,
                    top,
                    self.line_number_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    number,
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_num += 1

    def set_error_line(self, line: int | None) -> None:
        self._error_line = line
        self._highlight_current_line()
        self.line_number_area.update()

    def _highlight_current_line(self) -> None:
        selections: list[QTextEdit.ExtraSelection] = []
        if not self.isReadOnly():
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor("#1a1d2c"))
            sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            sel.cursor = self.textCursor()
            sel.cursor.clearSelection()
            selections.append(sel)

        if self._error_line is not None and self._error_line >= 1:
            block = self.document().findBlockByLineNumber(self._error_line - 1)
            if block.isValid():
                esel = QTextEdit.ExtraSelection()
                esel.format.setBackground(QColor(239, 68, 68, 45))
                esel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                cur = QTextCursor(block)
                cur.clearSelection()
                esel.cursor = cur
                selections.append(esel)

        self.setExtraSelections(selections)

    def jump_to_line(self, line: int, col: int = 1) -> None:
        block = self.document().findBlockByLineNumber(max(0, line - 1))
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        if col > 1:
            cursor.movePosition(
                QTextCursor.MoveOperation.Right,
                QTextCursor.MoveMode.MoveAnchor,
                min(col - 1, block.length() - 1),
            )
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Tab:
            self.insertPlainText("    ")
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cur = self.textCursor()
            line_text = cur.block().text()
            indent = line_text[: len(line_text) - len(line_text.lstrip(" "))]
            if line_text.rstrip().endswith("{"):
                indent += "    "
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        super().keyPressEvent(event)
