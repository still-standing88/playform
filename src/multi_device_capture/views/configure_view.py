"""Select a session, configure its sources and record in the same view."""
from __future__ import annotations

import copy
from typing import Optional

from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui_controls.tool_layout import ToolList
from media_core.av_capture.capabilities import CaptureCapabilities
from app_constance.styles import error_color

from ..device_status import DeviceStatusChecker
from ..dialogs import SessionDialog, SourceWizard
from ..models import CaptureSource, Session, default_capture_directory, is_video, new_id
from ..registries import SessionRegistry, SourceRegistry
from ..settings import MultiDeviceCaptureSettings

_ROLE_ID = Qt.ItemDataRole.UserRole
_ACTIVE_STATES = ("starting", "recording", "paused", "stopping")


class ConfigureView(QWidget):
    start_capture_requested = Signal(object, list)  # Session, list[CaptureSource]
    settings_requested = Signal()

    def __init__(
        self, sessions: SessionRegistry, sources: SourceRegistry,
        capabilities: CaptureCapabilities, settings: MultiDeviceCaptureSettings, parent=None,
    ):
        super().__init__(parent)
        self.sessions = sessions
        self.sources = sources
        self.capabilities = capabilities
        self.settings = settings
        self._pending_session: Optional[Session] = None

        self.device_checker = DeviceStatusChecker(capabilities, self)
        self.device_checker.checked.connect(self._on_device_status_checked)
        self.device_checker.failed.connect(self._on_device_status_failed)

        layout = QVBoxLayout(self)

        self.sessions_box = self._build_sessions_panel()
        layout.addWidget(self.sessions_box)
        layout.addWidget(self._build_sources_panel(), 1)

        self.status_label = QLabel()
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        layout.addWidget(self.status_label)
        self._capture_state = "idle"
        self._saved_path = None

        bottom = QHBoxLayout()
        self.settings_btn = QPushButton(_("Settings…"))
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        bottom.addWidget(self.settings_btn)
        bottom.addStretch()
        self.start_btn = QPushButton(_("Start capture"))
        self.start_btn.setProperty("primary", True)
        self.start_btn.clicked.connect(self._on_start_clicked)
        bottom.addWidget(self.start_btn)
        self.pause_btn = QPushButton(_("Pause"))
        self.stop_btn = QPushButton(_("Stop and save"))
        self.stop_btn.setProperty("primary", True)
        for button in (self.pause_btn, self.stop_btn):
            button.setEnabled(False)
            bottom.addWidget(button)
        layout.addLayout(bottom)

        self._ensure_active_session_exists()
        self.refresh_sessions()

    # -- panel construction -----------------------------------------------

    def _build_sessions_panel(self) -> QWidget:
        box = QGroupBox(_("Session"))
        panel = QVBoxLayout(box)
        row = QHBoxLayout()
        self.session_combo = QComboBox()
        self.session_combo.setAccessibleName(_("Capture session"))
        self.session_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.session_combo.currentIndexChanged.connect(self._on_session_selection_changed)
        row.addWidget(self.session_combo, 1)
        new_btn = QPushButton(_("New…"))
        new_btn.setAccessibleName(_("New session"))
        new_btn.clicked.connect(self._create_new_session)
        row.addWidget(new_btn)
        self.session_options_btn = QPushButton()
        self.session_options_btn.clicked.connect(self._edit_selected_session)
        row.addWidget(self.session_options_btn)
        self.more_sessions = QPushButton(_("More"))
        self.more_sessions.setAccessibleName(_("More session actions"))
        menu = QMenu(self.more_sessions)
        menu.addAction(_("Duplicate session"), lambda: self._duplicate_session(self.selected_session()))
        menu.addAction(_("Delete session…"), lambda: self._delete_session(self.selected_session()))
        self.more_sessions.setMenu(menu)
        row.addWidget(self.more_sessions)
        panel.addLayout(row)

        output = QHBoxLayout()
        label = QLabel(_("Save to"))
        self.output_path = QLineEdit()
        self.output_path.setReadOnly(True)
        label.setBuddy(self.output_path)
        output.addWidget(label)
        output.addWidget(self.output_path, 1)
        panel.addLayout(output)
        return box

    def _build_sources_panel(self) -> QWidget:
        self.sources_box = QGroupBox(_("Sources"))
        v = QVBoxLayout(self.sources_box)
        self.source_list = ToolList()
        self.source_list.setAccessibleName(_("Capture sources"))
        self.source_list.itemDoubleClicked.connect(lambda _i: self._edit_source(self._item_source_id(_i)))
        self.source_list.itemChanged.connect(self._on_source_item_changed)
        self.source_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.source_list.customContextMenuRequested.connect(self._source_context_menu)
        self.source_list.setAlternatingRowColors(True)
        self.source_list.setWordWrap(True)
        self.source_list.setAccessibleDescription(_("Check the sources to include in the recording."))
        v.addWidget(self.source_list, 1)
        self.empty_sources = QLabel(_("Add a microphone, camera, screen or other source to start recording."))
        self.empty_sources.setWordWrap(True)
        self.empty_sources.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty_sources, 1)

        self.source_actions = QWidget()
        row = QHBoxLayout(self.source_actions)
        row.setContentsMargins(0, 0, 0, 0)
        add_btn = QPushButton(_("Add source…"))
        add_btn.clicked.connect(self._add_source)
        row.addWidget(add_btn)
        self.edit_source_btn = QPushButton(_("Edit source…"))
        self.edit_source_btn.setEnabled(False)
        self.edit_source_btn.clicked.connect(lambda: self._edit_source(self._item_source_id(self.source_list.currentItem())))
        self.source_list.currentItemChanged.connect(self._source_selection_changed)
        row.addWidget(self.edit_source_btn)
        self.remove_btn = QPushButton(_("Remove"))
        self.remove_btn.setAccessibleName(_("Remove source from this session"))
        self.remove_btn.clicked.connect(lambda: self._remove_source_from_session(self._item_source_id(self.source_list.currentItem())))
        row.addWidget(self.remove_btn)
        row.addStretch()
        self.refresh_btn = QPushButton(_("Check devices"))
        self.refresh_btn.setToolTip(_("Check which devices are connected."))
        self.refresh_btn.clicked.connect(self._refresh_devices)
        row.addWidget(self.refresh_btn)
        v.addWidget(self.source_actions)
        self.device_status = QLabel()
        self.device_status.setTextFormat(Qt.TextFormat.PlainText)
        self.device_status.setWordWrap(True)
        self.device_status.hide()
        v.addWidget(self.device_status)
        return self.sources_box

    # -- pending (unsaved) session lifecycle -------------------------------

    def _ensure_active_session_exists(self) -> None:
        if not self.sessions.all() and self._pending_session is None:
            self._pending_session = Session(
                id=new_id(), name=_("Untitled session"), source_ids=[],
                output_dir=self.settings.get("default_output_dir", ""),
                **self.settings.get_output_formats(),
            )

    def _is_pending(self, session: Session) -> bool:
        return self._pending_session is not None and session.id == self._pending_session.id

    def refresh_format_defaults(self) -> None:
        if self._pending_session is not None:
            formats = self.settings.get_output_formats()
            self._pending_session.audio_format = formats["audio_format"]
            self._pending_session.video_format = formats["video_format"]
            self._pending_session.output_dir = self.settings.get("default_output_dir") or default_capture_directory()
            self._on_session_selection_changed()

    def _promote_pending_session(self, session: Session) -> None:
        """Called the moment a source is first added to the pending
        session - persists it for real under an auto name."""
        if not self._is_pending(session):
            return
        session.name = _("Session {n}").format(n=len(self.sessions.all()) + 1)
        self.sessions.add(session)
        self._pending_session = None

    # -- sessions -----------------------------------------------------

    def _all_sessions_for_display(self) -> list[Session]:
        sessions = list(self.sessions.all())
        if self._pending_session is not None:
            sessions.append(self._pending_session)
        return sessions

    def refresh_sessions(self) -> None:
        current_id = self.session_combo.currentData()
        with QSignalBlocker(self.session_combo):
            self.session_combo.clear()
            for session in self._all_sessions_for_display():
                self.session_combo.addItem(session.name, session.id)
            self.session_combo.setCurrentIndex(max(0, self.session_combo.findData(current_id)))
        self._on_session_selection_changed()

    def _select_session_id(self, session_id: str) -> None:
        self.session_combo.setCurrentIndex(self.session_combo.findData(session_id))

    def selected_session(self) -> Optional[Session]:
        session_id = self.session_combo.currentData()
        if self._pending_session and session_id == self._pending_session.id:
            return self._pending_session
        return self.sessions.get(session_id) if session_id else None

    def _on_session_selection_changed(self) -> None:
        session = self.selected_session()
        pending = session is not None and self._is_pending(session)
        self.session_options_btn.setEnabled(session is not None)
        self.session_options_btn.setText(_("Save session…") if pending else _("Edit session…"))
        self.more_sessions.setEnabled(session is not None and not pending)
        self.output_path.setText(session.output_dir if session else "")
        self.output_path.setCursorPosition(0)
        self.output_path.setToolTip(self.output_path.text())
        self.refresh_sources()
        self._check_device_status()

    def _edit_selected_session(self) -> None:
        session = self.selected_session()
        if session is None:
            return
        if self._is_pending(session):
            self._save_pending_session(session)
        else:
            self._edit_session(session)

    def _create_new_session(self) -> None:
        dlg = SessionDialog(
            default_output_dir=self.settings.get("default_output_dir", ""),
            parent=self, **self.settings.get_output_formats(),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            session = dlg.result_session()
            self.sessions.add(session)
            self._pending_session = None
            self.refresh_sessions()
            self._select_session_id(session.id)

    def _save_pending_session(self, session: Session) -> None:
        dlg = SessionDialog(session=session, parent=self)
        dlg.name_edit.selectAll()
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved = dlg.result_session()
            self.sessions.add(saved)
            self._pending_session = None
            self.refresh_sessions()
            self._select_session_id(saved.id)

    def _edit_session(self, session: Session) -> None:
        dlg = SessionDialog(session=session, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.sessions.add(dlg.result_session())
            self.refresh_sessions()
            self._select_session_id(session.id)

    def _duplicate_session(self, session: Session) -> None:
        clone = copy.deepcopy(session)
        clone.id = new_id()
        clone.name = _("{name} (copy)").format(name=session.name)
        self.sessions.add(clone)
        self.refresh_sessions()
        self._select_session_id(clone.id)

    def _delete_session(self, session: Session) -> None:
        if self._is_pending(session):
            self._pending_session = None
        else:
            if QMessageBox.question(self, _("Delete session"), _("Delete “{name}”? Recorded files will be kept.").format(name=session.name)) != QMessageBox.StandardButton.Yes:
                return
            self.sessions.remove(session.id)
        self._ensure_active_session_exists()
        self.refresh_sessions()

    # -- sources (scoped to the selected session) ------------------------

    def _item_source_id(self, item: QListWidgetItem) -> Optional[str]:
        return item.data(_ROLE_ID) if item else None

    def _existing_source_names(self) -> set:
        return {s.friendly_name for s in self.sources.all()}

    def refresh_sources(self) -> None:
        selected_id = self._item_source_id(self.source_list.currentItem())
        self.edit_source_btn.setEnabled(False)
        self.source_list.blockSignals(True)
        self.source_list.clear()
        session = self.selected_session()
        for source_id in session.source_ids if session else []:
            source = self.sources.get(source_id)
            if source is None:
                continue
            item = QListWidgetItem(self._source_text(source))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if source.enabled else Qt.CheckState.Unchecked)
            item.setData(_ROLE_ID, source.id)
            self.source_list.addItem(item)
            if source_id == selected_id:
                self.source_list.setCurrentItem(item)
        populated = bool(self.source_list.count())
        if populated and self.source_list.currentRow() < 0:
            self.source_list.setCurrentRow(0)
        self.source_list.blockSignals(False)
        self.source_list.setVisible(populated)
        self.empty_sources.setVisible(not populated)
        self.refresh_btn.setEnabled(populated)
        self._source_selection_changed()
        self._update_summary()

    def _source_selection_changed(self):
        selected = self.source_list.currentItem() is not None
        self.edit_source_btn.setEnabled(selected)
        self.remove_btn.setEnabled(selected)

    def _update_summary(self):
        session = self.selected_session()
        selected = self._enabled_sources(session)
        self.start_btn.setEnabled(bool(selected) and self._capture_state not in _ACTIVE_STATES)
        if not self.source_list.count():
            text = _("Adding a source saves this session automatically.") if session and self._is_pending(session) else ""
        elif not selected:
            text = _("Check at least one source to record.")
        else:
            fmt = session.video_format if any(is_video(s.media_type) for s in selected) else session.audio_format
            text = _("Selected sources: {count}    Output: one {format} file").format(
                count=len(selected), format=fmt.upper())
        self.status_label.setText(text)

    def _enabled_sources(self, session):
        if session is None:
            return []
        sources = (self.sources.get(sid) for sid in session.source_ids)
        return [source for source in sources if source and source.enabled]

    def _on_source_item_changed(self, item: QListWidgetItem) -> None:
        source = self.sources.get(self._item_source_id(item))
        if source is None:
            return
        source.enabled = item.checkState() == Qt.CheckState.Checked
        self.sources.add(source)
        self._update_summary()

    def _add_source(self) -> None:
        session = self.selected_session()
        if session is None:
            self._ensure_active_session_exists()
            self.refresh_sessions()
            session = self.selected_session()
        wizard = SourceWizard(self.capabilities, global_settings=self.settings,
                              existing_names=self._existing_source_names(), parent=self)
        if wizard.exec() != QDialog.DialogCode.Accepted:
            return
        source = wizard.result_source()
        self.sources.add(source)
        session.source_ids.append(source.id)
        was_pending = self._is_pending(session)
        self._promote_pending_session(session)
        if not was_pending:
            self.sessions.add(session)  # persist the updated source_ids
        self.refresh_sessions()
        self._select_session_id(session.id)

    def _edit_source(self, source_id: Optional[str]) -> None:
        if source_id is None or not self.source_actions.isEnabled():
            return
        source = self.sources.get(source_id)
        if source is None:
            return
        wizard = SourceWizard(self.capabilities, edit_source=source, global_settings=self.settings, parent=self)
        if wizard.exec() == QDialog.DialogCode.Accepted:
            self.sources.add(wizard.result_source())
            self.refresh_sources()
            self._check_device_status()

    def _duplicate_source(self, source_id: Optional[str]) -> None:
        source = self.sources.get(source_id) if source_id else None
        session = self.selected_session()
        if source is None or session is None:
            return
        clone = copy.deepcopy(source)
        clone.id = new_id()
        clone.friendly_name = _("{name} (copy)").format(name=source.friendly_name)
        self.sources.add(clone)
        session.source_ids.append(clone.id)
        was_pending = self._is_pending(session)
        self._promote_pending_session(session)
        if not was_pending:
            self.sessions.add(session)
        self.refresh_sessions()
        self._select_session_id(session.id)

    def _remove_source_from_session(self, source_id: Optional[str]) -> None:
        session = self.selected_session()
        if session is None or source_id not in session.source_ids:
            return
        if QMessageBox.question(
                self, _("Remove source"), _("Remove this source from “{name}”?").format(name=session.name)
        ) != QMessageBox.StandardButton.Yes:
            return
        session.source_ids.remove(source_id)
        if not self._is_pending(session):
            self.sessions.add(session)
        self.refresh_sessions()

    def _delete_source_entirely(self, source_id: Optional[str]) -> None:
        if source_id is None:
            return
        if QMessageBox.question(self, _("Delete source"), _("Remove this source from every session and delete it?")) != QMessageBox.StandardButton.Yes:
            return
        for session in self._all_sessions_for_display():
            if source_id in session.source_ids:
                session.source_ids.remove(source_id)
                if not self._is_pending(session):
                    self.sessions.add(session)
        self.sources.remove(source_id)
        self.refresh_sessions()

    def _source_context_menu(self, pos) -> None:
        if not self.source_actions.isEnabled():
            return
        item = self.source_list.itemAt(pos)
        if item is None:
            return
        source_id = self._item_source_id(item)
        menu = QMenu(self)
        menu.addAction(_("Edit"), lambda: self._edit_source(source_id))
        menu.addAction(_("Duplicate"), lambda: self._duplicate_source(source_id))
        menu.addAction(_("Remove from session"), lambda: self._remove_source_from_session(source_id))
        menu.addSeparator()
        menu.addAction(_("Delete source"), lambda: self._delete_source_entirely(source_id))
        menu.exec(self.source_list.mapToGlobal(pos))

    # -- device presence (non-intrusive: on session-select + manual refresh) --

    def _refresh_devices(self):
        self._check_device_status()
        self.device_status.setText(_("Checking devices…"))
        self.device_status.show()

    def _check_device_status(self) -> None:
        self.device_status.hide()
        session = self.selected_session()
        if session is None:
            return
        source_list = [self.sources.get(sid) for sid in session.source_ids]
        source_list = [s for s in source_list if s is not None]
        if source_list:
            self.device_checker.check(source_list)

    def _on_device_status_checked(self, presence: dict) -> None:
        if self._capture_state in _ACTIVE_STATES:
            return
        if self.device_status.isVisible() and self.source_list.count():
            missing = sum(not present for present in presence.values())
            self.device_status.setText(_("Devices not found: {count}").format(count=missing)
                                       if missing else _("All devices are available."))
        self.source_list.blockSignals(True)
        for i in range(self.source_list.count()):
            item = self.source_list.item(i)
            source_id = self._item_source_id(item)
            source = self.sources.get(source_id)
            if source is None or source_id not in presence:
                continue
            base_text = self._source_text(source)
            if presence[source_id]:
                item.setText(base_text)
                item.setForeground(self.source_list.palette().text())
            else:
                item.setText(f"{base_text}  -  {_('device not found')}")
                item.setForeground(QBrush(QColor(error_color())))
        self.source_list.blockSignals(False)

    @staticmethod
    def _source_text(source):
        return " · ".join(dict.fromkeys(filter(None, (source.friendly_name, source.device_name, source.status_text()))))

    def _on_device_status_failed(self, message):
        if self._capture_state in _ACTIVE_STATES or not self.source_list.count():
            return
        self.device_status.show()
        self.device_status.setText(_("Could not check sources: {error}").format(error=message))

    # -- recording controls --------------------------------------------

    def _on_start_clicked(self) -> None:
        session = self.selected_session()
        if session is None:
            QMessageBox.information(self, _("No session"), _("Select or create a session first."))
            return
        selected = self._enabled_sources(session)
        if not selected:
            QMessageBox.information(self, _("No sources"), _("This session has no enabled sources."))
            return
        self.refresh_sources()
        self.device_status.hide()
        self._saved_path = None
        self.on_state_changed("starting")
        self.start_capture_requested.emit(session, selected)

    def on_state_changed(self, state: str) -> None:
        if self._capture_state == "stopping" and state in ("paused", "recording"):
            return
        was_active = self._capture_state in _ACTIVE_STATES
        self._capture_state = state
        active = state in _ACTIVE_STATES
        if was_active != active:
            self._set_configuration_enabled(not active)
        self.pause_btn.setText(_("Resume") if state == "paused" else _("Pause"))
        self.pause_btn.setEnabled(state in ("recording", "paused"))
        self.stop_btn.setEnabled(active and state != "stopping")
        labels = {
            "starting": _("Starting..."), "recording": _("Recording"),
            "paused": _("Paused"), "stopping": _("Stopping..."),
            "idle": _("Capture did not start"), "failed": _("Capture failed"),
            "stopped": _("Saved to {path}").format(path=self._saved_path) if self._saved_path else _("Stopped"),
        }
        self.status_label.setText(labels[state])
        if not active:
            self.start_btn.setFocus()
        elif state in ("recording", "paused"):
            self.pause_btn.setFocus()

    def _set_configuration_enabled(self, enabled: bool) -> None:
        for widget in (self.sessions_box, self.source_actions, self.settings_btn, self.start_btn):
            widget.setEnabled(enabled)
        # Keep the progress list keyboard-accessible while locking its checkboxes.
        with QSignalBlocker(self.source_list):
            for row in range(self.source_list.count()):
                item = self.source_list.item(row)
                checkable = Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(item.flags() | checkable if enabled else item.flags() & ~checkable)

    def on_source_started(self, source_id: str, output_path: str) -> None:
        self._set_source_status(source_id, _("recording"))

    def on_source_error(self, source_id: str, message: str) -> None:
        self._set_source_status(source_id, _("error: {message}").format(message=message))

    def on_source_stopped(self, source_id: str, final_path: str) -> None:
        self._saved_path = final_path
        self._set_source_status(source_id, _("stopped"))

    def on_duration_changed(self, source_id: str, elapsed_seconds: float) -> None:
        minutes, seconds = divmod(int(elapsed_seconds), 60)
        self._set_source_status(source_id, f"{minutes:02d}:{seconds:02d}")

    def _set_source_status(self, source_id: str, text: str) -> None:
        for row in range(self.source_list.count()):
            item = self.source_list.item(row)
            if self._item_source_id(item) == source_id:
                source = self.sources.get(source_id)
                if source:
                    # Updating progress must not trigger a registry write.
                    with QSignalBlocker(self.source_list):
                        item.setText(f"{source.friendly_name}  -  {text}")
                break
