"""Qt layouts shared by media tools and their settings dialogs."""
from PySide6.QtWidgets import QFrame, QListWidget, QScrollArea, QStackedWidget


def scrollable_page(widget):
    """Keep tabs and dialog actions reachable when a form exceeds the window."""
    area = QScrollArea()
    area.setProperty("frameless", True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidgetResizable(True)
    area.setWidget(widget)
    return area


class ToolList(QListWidget):
    """Give wrapping forms room to shrink the list before scrolling the whole page."""

    def sizeHint(self):
        size = super().sizeHint()
        size.setHeight(max(self.minimumSizeHint().height(), self.fontMetrics().height() * 4))
        return size


class ToolStack(QStackedWidget):
    """Don't reserve space for controls on hidden pages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(self.updateGeometry)

    def sizeHint(self):
        page = self.currentWidget()
        return page.sizeHint() if page else super().sizeHint()

    def minimumSizeHint(self):
        page = self.currentWidget()
        return page.minimumSizeHint() if page else super().minimumSizeHint()
