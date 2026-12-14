"""Custom tab bar: tab buttons, close buttons, new-tab button, drag reorder."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QMimeData, QPoint, pyqtSignal
from PyQt6.QtGui import QDrag, QIcon, QMouseEvent, QPixmap
from PyQt6 import sip
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QWidget

from . import icons


class TabButton(QPushButton):
    close_requested = pyqtSignal()
    middle_clicked = pyqtSignal()
    context_requested = pyqtSignal(QPoint)
    drag_started = pyqtSignal(int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("tabButton")
        self.setMinimumWidth(118)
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
        layout.setContentsMargins(7, 3, 3, 3)
        layout.setSpacing(6)
        layout.addWidget(self._icon_label)
        layout.addWidget(self._title_label, 1)
        layout.addWidget(self._close_btn)
        self._dragging = False

    def set_tab(self, title: str, icon: QIcon, active: bool) -> None:
        self.setObjectName("tabButtonActive" if active else "tabButton")
        self.style().unpolish(self)
        self.style().polish(self)
        self._title_label.setText(title)
        self._title_label.setToolTip(title)
        self._close_btn.setIcon(icons.icon("close", "#8b95b0", 12))
        if icon is not None and not icon.isNull():
            self._icon_label.setPixmap(icon.pixmap(16, 16))
        else:
            self._icon_label.setPixmap(icons.icon("globe", "#8b95b0", 16).pixmap(16, 16))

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
        self.setFixedHeight(38)  # one slim strip row — no tall empty band
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 1, 6, 1)
        layout.setSpacing(4)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._container = QWidget(self._scroll)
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
        # Presses that reach the tab strip background (not a tab/button)
        # start a native system move — the usual "drag the tab strip to
        # move the window" behaviour, now that the OS title bar is native
        # and our strip is the topmost custom area.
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
        # Remove old buttons from the layout and delete them immediately.
        # (deleteLater() leaves visible "zombie" buttons until the event
        # loop processes deferred deletions, which corrupts rapid rebuilds.)
        while self._tabs_layout.count() > 1:
            item = self._tabs_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                if __import__("os").environ.get("WINDCROS_DEBUG"):
                    print("rebuild: deleting old tab button", flush=True)
                widget.hide()
                widget.setParent(None)
                sip.delete(widget)
                if __import__("os").environ.get("WINDCROS_DEBUG"):
                    print("rebuild: deleted", flush=True)
        self._buttons = []
        for i, (title, icon) in enumerate(titles_icons):
            btn = TabButton(i, self._container)
            btn.set_tab(title, icon, i == active)
            btn.clicked.connect(lambda _checked=False, idx=i: self.tab_selected.emit(idx))
            btn.close_requested.connect(lambda idx=i: self.tab_closed.emit(idx))
            btn.middle_clicked.connect(lambda idx=i: self.tab_closed.emit(idx))
            btn.context_requested.connect(lambda pos, idx=i: self.tab_context.emit(idx, pos))
            btn.drag_started.connect(lambda idx=i: self.tab_selected.emit(idx))
            self._tabs_layout.insertWidget(self._tabs_layout.count() - 1, btn)
            self._buttons.append(btn)
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("rebuild: done", flush=True)
        for btn in self._buttons:
            btn.setVisible(True)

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
