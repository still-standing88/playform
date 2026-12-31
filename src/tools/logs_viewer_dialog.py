from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
	QDialog,
	QHBoxLayout,
	QVBoxLayout,
	QListWidget,
	QListWidgetItem,
	QPlainTextEdit,
	QPushButton,
	QLabel,
)

from utilities.functions import get_logs_dir


class LogsViewerDialog(QDialog):
	PAGE_LINES = 300

	def __init__(self, parent=None, logs_dir: Optional[Path] = None):
		super().__init__(parent)
		self.setWindowTitle(_("Logs Viewer"))
		self.resize(900, 600)

		self.logs_dir = logs_dir or Path(get_logs_dir())
		self.logs_dir.mkdir(parents=True, exist_ok=True)

		root = QVBoxLayout(self)
		content = QHBoxLayout()
		root.addLayout(content, 1)

		left_panel = QVBoxLayout()
		self.info_label = QLabel(_("Logs folder: {path}").format(path=self.logs_dir))
		self.info_label.setWordWrap(True)
		self.info_label.setTextFormat(Qt.TextFormat.PlainText)
		left_panel.addWidget(self.info_label)

		self.files_list = QListWidget()
		self.files_list.setAccessibleName(_("Log files"))
		self.files_list.setAccessibleDescription(_("List of log files in the application's logs folder"))
		left_panel.addWidget(self.files_list, 1)
		content.addLayout(left_panel, 1)

		right_panel = QVBoxLayout()
		self.viewer = QPlainTextEdit()
		self.viewer.setReadOnly(True)
		self.viewer.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
		self.viewer.setTabChangesFocus(True)
		self.viewer.setTextInteractionFlags(
			Qt.TextInteractionFlag.TextSelectableByKeyboard | Qt.TextInteractionFlag.TextSelectableByMouse
		)
		self.viewer.setAccessibleName(_("Log contents"))
		self.viewer.setAccessibleDescription(_("Scroll down to load more lines from the selected log file."))
		right_panel.addWidget(self.viewer, 1)

		buttons_row = QHBoxLayout()
		self.page_hint = QLabel(_("Scroll down to load more lines."))
		self.page_hint.setWordWrap(True)
		self.page_hint.hide()
		buttons_row.addWidget(self.page_hint)
		buttons_row.addStretch(1)
		self.close_btn = QPushButton(_("Close"))
		self.close_btn.clicked.connect(self.accept)
		buttons_row.addWidget(self.close_btn)
		right_panel.addLayout(buttons_row)

		content.addLayout(right_panel, 2)

		self._path = None
		self._offset = 0
		self._loading = False
		self.viewer.verticalScrollBar().valueChanged.connect(self._on_scroll)
		self.files_list.currentItemChanged.connect(self.on_file_changed)
		self.populate_files()

	def populate_files(self):
		self.files_list.clear()
		log_files = []
		try:
			for p in sorted(self.logs_dir.glob("*")):
				if p.is_file():
					log_files.append(p)
		except Exception:
			log_files = []

		if not log_files:
			self.page_hint.hide()
			self.viewer.setPlainText(_("There aren't any log files yet."))
			no_item = QListWidgetItem(_("(no log files)"))
			no_item.setFlags(no_item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
			self.files_list.addItem(no_item)
			return

		for p in log_files:
			item = QListWidgetItem(p.name)
			item.setData(Qt.ItemDataRole.UserRole, p)
			self.files_list.addItem(item)

		if self.files_list.count() > 0:
			self.files_list.setCurrentRow(0)

	def on_file_changed(self, current: QListWidgetItem, previous: Optional[QListWidgetItem]):
		self._path = current.data(Qt.ItemDataRole.UserRole) if current else None
		self._offset = 0
		self.viewer.clear()
		self._load_page()

	def _on_scroll(self, value):
		bar = self.viewer.verticalScrollBar()
		if value > 0 and value >= bar.maximum() - 5:
			self._load_page()

	def _load_page(self):
		if self._loading or not self._path:
			return
		self._loading = True
		bar = self.viewer.verticalScrollBar()
		position = bar.value()
		first_page = self._offset == 0
		try:
			# Reopen at the text stream's cookie so log rotation isn't blocked.
			with self._path.open("r", encoding="utf-8", errors="replace") as log:
				log.seek(self._offset)
				lines = []
				for _line in range(self.PAGE_LINES):
					line = log.readline()
					if not line:
						self._path = None
						break
					lines.append(line)
				self._offset = log.tell()
			if lines:
				text = "".join(lines)
				if first_page:
					self.viewer.setPlainText(text)
				else:
					cursor = self.viewer.textCursor()
					# A cursor at the end follows inserted text by default. Keep
					# keyboard navigation and selections on the original lines.
					anchor, end = cursor.anchor(), cursor.position()
					writer = QTextCursor(self.viewer.document())
					writer.movePosition(QTextCursor.MoveOperation.End)
					writer.insertText(text)
					cursor.setPosition(anchor)
					cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
					self.viewer.setTextCursor(cursor)
		except OSError as error:
			self.viewer.appendPlainText(_("Failed to read file: {path}\nError: {error}").format(
				path=self._path, error=error))
			self._path = None
		finally:
			self.page_hint.setVisible(self._path is not None)
			bar.setValue(position)
			self._loading = False
