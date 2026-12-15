"""Custom tab bar: tab buttons, close buttons, new-tab button, drag reorder."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt, QMimeData, QPoint, QTimer, pyqtSignal
from PyQt6.QtGui import QDrag, QFontMetrics, QIcon, QMouseEvent, QPixmap
from PyQt6 import sip
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QWidget

from . import icons

_CLOSE_PIXMAP = None
_GLOBE_PIXMAP = None


def _close_pixmap():
    global _CLOSE_PIXMAP
    if _CLOSE_PIXMAP is None:
        _CLOSE_PIXMAP = icons.icon("close", "#8b95b0", 12).pixmap(12, 12)
    return _CLOSE_PIXMAP


def _globe_pixmap():
    global _GLOBE_PIXMAP
    if _GLOBE_PIXMAP is None:
        _GLOBE_PIXMAP = icons.icon("globe", "#8b95b0", 16).pixmap(16, 16)
    return _GLOBE_PIXMAP


class TabButton(QPushButton):
    close_requested = pyqtSignal()
    middle_clicked = pyqtSignal()
    context_requested = pyqtSignal(QPoint)
    drag_started = pyqtSignal(int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("tabButton")
        self.setMinimumWidth(44)
        self.setMaximumWidth(190)
        self.setFixedHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._press_pos = QPoint()
        self._icon_label = QLabel(self)
        self._icon_label.setPixmap(QPixmap(16, 16))
        self._icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._title_label = QLabel(self)
        self._title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._close_btn = QPushButton(self)
        self._close_btn.setObjectName("tabCloseBtn")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self.close_requested.emit)
        layout = QHBoxLayout(self)
        self._layout = layout
        layout.setContentsMargins(7, 3, 3, 3)
        layout.setSpacing(6)
        layout.addWidget(self._icon_label)
        layout.addWidget(self._title_label, 1)
        layout.addWidget(self._close_btn)
        self._dragging = False
        self._sig = None
        self._hovered = False
        self._tab_w = 190
        self._active_tab = False

    def set_tab(self, title: str, icon: QIcon, active: bool, width: int = 190) -> None:
        self.setObjectName("tabButtonActive" if active else "tabButton")
        self.style().unpolish(self)
        self.style().polish(self)
        self._tab_w = width
        self._active_tab = active
        show_title = width >= 56
        show_close = width >= 84 or active or self._hovered
        self._title_label.setVisible(show_title)
        if show_title:
            avail = max(8, width - 32 - (24 if show_close else 0))
            text = QFontMetrics(self._title_label.font()).elidedText(
                title, Qt.TextElideMode.ElideRight, avail)
            self._title_label.setText(text)
        else:
            self._title_label.setText("")
        self._title_label.setToolTip(title)
        self.setToolTip(title)
        self._close_btn.setIcon(QIcon(_close_pixmap()))
        self._apply_tab_layout()
        if icon is not None and not icon.isNull():
            self._icon_label.setPixmap(icon.pixmap(16, 16))
        else:
            self._icon_label.setPixmap(_globe_pixmap())

    def _apply_tab_layout(self) -> None:
        show_title = self._tab_w >= 56
        self._close_btn.setVisible(
            self._tab_w >= 84 or self._active_tab or self._hovered)
        if show_title:
            self._layout.setContentsMargins(7, 3, 3, 3)
            self._layout.setSpacing(6)
        else:
            self._layout.setContentsMargins(4, 3, 2, 3)
            self._layout.setSpacing(4)

    def enterEvent(self, event):
        self._hovered = True
        self._apply_tab_layout()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._apply_tab_layout()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        self._press_pos = event.pos()
        if event.button() == Qt.MouseButton.MiddleButton:
            self.middle_clicked.emit()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if (event.buttons() & Qt.MouseButton.LeftButton and
                (event.pos() - self._press_pos).manhattanLength() > 10):
            drag = QDrag(self)
            mime = QMimeData()
            mime.setText(f"windcros-tab:{self.index}")
            drag.setMimeData(mime)
            self._dragging = True
            try:
                drag.exec(Qt.DropAction.MoveAction)
            finally:
                self._dragging = False
            return
        super().mouseMoveEvent(event)

    def contextMenuEvent(self, event):
        self.context_requested.emit(event.globalPos())


class TabBar(QWidget):
    tab_selected = pyqtSignal(int)
    tab_closed = pyqtSignal(int)
    new_tab_requested = pyqtSignal()
    tab_context = pyqtSignal(int, QPoint)
    tabs_reordered = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tabBar")
        self.setAcceptDrops(True)
        self.setFixedHeight(38)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 1, 6, 1)
        layout.setSpacing(4)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.viewport().installEventFilter(self)
        self._container = QWidget(self._scroll)
        self._container.installEventFilter(self)
        self._last_ensured_active = -1
        self._last_data = None
        self._container.setStyleSheet("background: transparent;")
        self._tabs_layout = QHBoxLayout(self._container)
        self._tabs_layout.setContentsMargins(0, 2, 0, 2)
        self._tabs_layout.setSpacing(4)
        self._tabs_layout.addStretch(1)
        self._scroll.setWidget(self._container)
        layout.addWidget(self._scroll, 1)
        self._buttons: list[TabButton] = []
        self._new_btn = QPushButton("+", self)
        self._new_btn.setObjectName("newTabBtn")
        self._new_btn.setToolTip("New tab (Ctrl+T)")
        self._new_btn.setFixedSize(28, 28)
        self._new_btn.clicked.connect(self.new_tab_requested.emit)
        layout.addWidget(self._new_btn)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle() if self.window() is not None else None
            if handle is not None:
                try:
                    handle.startSystemMove()
                    event.accept()
                    return
                except Exception:
                    pass
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        window = self.window()
        if window is not None and hasattr(window, "toggle_maximized"):
            window.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def set_new_button_icon(self, color: str) -> None:
        self._new_btn.setIcon(icons.icon("plus", color, 16))
        self._new_btn.setText("")

    def rebuild(self, titles_icons, active: int) -> None:
        self.update_tabs(titles_icons, active)

    def update_tabs(self, titles_icons, active: int) -> None:
        """Sync tab buttons with the model, reusing existing widgets.

        The old rebuild destroyed and recreated every TabButton on any
        visible change — on chatty pages (title/favicon churn) that was
        constant widget churn on the UI thread. Now buttons are created
        or deleted only when the tab count changes, signal handlers read
        the button's *current* index, and set_tab() runs only for
        buttons whose (title, active, icon) actually changed.
        """
        self._last_data = (list(titles_icons), active)
        widths = self._tab_widths(len(titles_icons))
        while len(self._buttons) > len(titles_icons):
            btn = self._buttons.pop()
            self._tabs_layout.removeWidget(btn)
            btn.hide()
            btn.setParent(None)
            sip.delete(btn)
        for i, (title, icon) in enumerate(titles_icons):
            if i < len(self._buttons):
                btn = self._buttons[i]
            else:
                btn = TabButton(i, self._container)
                btn.installEventFilter(self)
                btn.clicked.connect(lambda _checked=False, b=btn: self.tab_selected.emit(b.index))
                btn.close_requested.connect(lambda b=btn: self.tab_closed.emit(b.index))
                btn.middle_clicked.connect(lambda b=btn: self.tab_closed.emit(b.index))
                btn.context_requested.connect(lambda pos, b=btn: self.tab_context.emit(b.index, pos))
                btn.drag_started.connect(lambda b=btn: self.tab_selected.emit(b.index))
                self._tabs_layout.insertWidget(self._tabs_layout.count() - 1, btn)
                self._buttons.append(btn)
            btn.index = i
            try:
                icon_key = icon.cacheKey() if icon is not None and not icon.isNull() else 0
            except Exception:
                icon_key = 0
            w = widths[i]
            btn.setFixedWidth(w)
            sig = (title, i == active, icon_key, w)
            if btn._sig != sig:
                btn._sig = sig
                btn.set_tab(title, icon, i == active, w)
            btn.setVisible(True)
        if active != self._last_ensured_active:
            self._last_ensured_active = active
            self.ensure_active_visible(active)

    def _tab_widths(self, count: int) -> list[int]:
        if count <= 0:
            return []
        avail = self._scroll.viewport().width()
        if avail <= 0:
            avail = max(200, self.width() - 44)
        per = (avail - 4 * (count - 1)) // count
        return [max(44, min(190, per))] * count

    def _relayout_widths(self) -> None:
        if self._last_data is not None and self._buttons:
            data, active = self._last_data
            self.update_tabs(data, active)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._relayout_widths)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._relayout_widths)

    def ensure_active_visible(self, active: int) -> None:
        if 0 <= active < len(self._buttons):
            btn = self._buttons[active]

            def _ensure():
                try:
                    self._scroll.ensureWidgetVisible(btn, 8, 0)
                except Exception:
                    pass

            _ensure()
            QTimer.singleShot(0, _ensure)

    def _scroll_by_wheel(self, event) -> bool:
        bar = self._scroll.horizontalScrollBar()
        if bar.maximum() <= 0:
            return False
        pixels = event.pixelDelta()
        delta = pixels.x() if pixels.x() else pixels.y()
        if not delta:
            angles = event.angleDelta()
            delta = int((angles.x() or angles.y()) * 0.75)
        if not delta:
            return False
        bar.setValue(bar.value() - delta)
        event.accept()
        return True

    def wheelEvent(self, event):
        if self._scroll_by_wheel(event):
            return
        super().wheelEvent(event)

    def eventFilter(self, _obj, event) -> bool:
        if event.type() == QEvent.Type.Wheel:
            return self._scroll_by_wheel(event)
        return super().eventFilter(_obj, event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasText() and "windcros-tab:" in event.mimeData().text():
            event.acceptProposedAction()

    def dropEvent(self, event):
        mime = event.mimeData()
        try:
            source = int(mime.text().split(":")[-1])
        except (TypeError, ValueError, IndexError):
            return
        pos = self.mapToGlobal(event.position().toPoint())
        target = len(self._buttons) - 1
        for i, btn in enumerate(self._buttons):
            rect = btn.rect()
            global_rect = btn.mapToGlobal(rect.topLeft()), btn.mapToGlobal(rect.bottomRight())
            if pos.x() < (global_rect[0].x() + global_rect[1].x()) // 2:
                target = i
                break
        if target != source:
            self.tabs_reordered.emit(source, target)
        event.acceptProposedAction()
