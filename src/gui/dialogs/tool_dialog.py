from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox,
    QFormLayout
)
from PySide6.QtCore import Qt, Signal, QThread, Slot
from PySide6.QtGui import QKeyEvent, QGuiApplication
from gui_controls.tool_layout import scrollable_page


class ToolDialog(QDialog):
    dialog_hidden = Signal()

    # Same idea as DockManager.SCREEN_FIT_SAFETY_MARGIN: never open flush
    # against the edge of the work area.
    SCREEN_FIT_SAFETY_MARGIN = 16
    SCROLLBAR_ALLOWANCE = 24
    DEFAULT_WIDTH = 800
    DEFAULT_HEIGHT = 600

    def __init__(self, tool_widget, title, parent=None):
        super().__init__(parent)
        self.tool_widget = tool_widget
        self.title = title

        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        title_bar = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setWordWrap(True)
        title_font = title_label.font()
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_bar.addWidget(title_label)
        title_bar.addStretch()

        hide_btn = QPushButton(_("Hide"))
        hide_btn.setAutoDefault(False)

        hide_btn.clicked.connect(self.hide_and_unlock)
        title_bar.addWidget(hide_btn)

        close_btn = QPushButton(_("Close"))
        close_btn.setAutoDefault(False)
        close_btn.clicked.connect(self.close_dialog)
        title_bar.addWidget(close_btn)

        layout.addLayout(title_bar)

        for form in self.tool_widget.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.tool_scroll = scrollable_page(self.tool_widget)
        layout.addWidget(self.tool_scroll, 1)

        self._resize_to_fit_screen(title_bar.sizeHint().height())

    def _resize_to_fit_screen(self, title_bar_height: int):
        hint = self.tool_widget.sizeHint()
        margins = self.layout().contentsMargins()
        width = hint.width() + margins.left() + margins.right() + self.SCROLLBAR_ALLOWANCE
        height = (hint.height() + title_bar_height + self.layout().spacing()
                  + margins.top() + margins.bottom())

        # Never smaller than the old flat 800x600 default - tools that
        # already fit comfortably should keep the room they had.
        width = max(width, self.DEFAULT_WIDTH)
        height = max(height, self.DEFAULT_HEIGHT)

        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            width = min(width, area.width() - self.SCREEN_FIT_SAFETY_MARGIN)
            height = min(height, area.height() - self.SCREEN_FIT_SAFETY_MARGIN)

        self.resize(max(width, self.minimumWidth()), max(height, self.minimumHeight()))

        if screen is not None:
            self.move(
                max(area.left(), area.left() + (area.width() - self.width()) // 2),
                max(area.top(), area.top() + (area.height() - self.height()) // 2),
            )
    
    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            event.ignore()
            return
        super().keyPressEvent(event)
    
    @Slot()
    def hide_and_unlock(self):
        self.hide()
        self.dialog_hidden.emit()
    
    @Slot()
    def show_dialog(self):
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.show()
        self.raise_()
        self.activateWindow()
    
    def is_tool_active(self):
        for name in ("thread", "job", "save_job"):
            worker = getattr(self.tool_widget, name, None)
            if isinstance(worker, QThread) and worker.isRunning():
                return True
        return False

    def _can_close(self):
        if not self.is_tool_active():
            return True
        QMessageBox.warning(
            self, _("Tool in use"),
            _("Stop {tool} or wait for it to finish before closing.").format(tool=self.title),
        )
        return False

    @Slot()
    def close_dialog(self):
        if self._can_close():
            self.accept()

    def closeEvent(self, event):
        if self._can_close():
            super().closeEvent(event)
        else:
            event.ignore()
