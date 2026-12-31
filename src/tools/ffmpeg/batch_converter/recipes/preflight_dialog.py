from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout, QCheckBox,
)
from media_core.ffmpeg.format_capabilities import get_format
from .compiler import CHANGES_TIME
from .preflight import check_tools, review
from .tasks import run_task


def confirm_run(parent, entries, convert, dest, plan, binaries):
    def inspect(task):
        check_tools(binaries[0], plan, task.watch)
        return review(entries, convert, dest, plan, binaries[1], task.cancelled.is_set, task.watch)

    items = run_task(parent, _("Checking files and output names…"), inspect)
    if not items:
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle(_("Review batch"))
    dialog.resize(670, 440)
    layout = QVBoxLayout(dialog)
    skipped = sum(bool(i.skip) for i in items)
    failed = sum(bool(i.error) for i in items)
    ready = len(items) - skipped - failed
    layout.addWidget(QLabel(_("Ready: {ready}    Skipped: {skipped}    Errors: {failed}").format(
        ready=ready, skipped=skipped, failed=failed)))
    lines = [convert.get("format_label") or _(get_format(convert["format_id"]).label),
             ", ".join(f"{key}={value}" for key, value in plan.options), *plan.describe(), ""]
    for key, params in plan.chain():
        if key == "convolution_reverb":
            lines.append(_("Impulse response — ") + params["impulse_response_path"])
    if plan.video and any(key in CHANGES_TIME for key, values in plan.steps):
        lines.append(_("Audio length may change. Video timing stays unchanged."))
    if not plan.video and not get_format(convert["format_id"]).lossless:
        lines.append(_("The selected format uses lossy compression."))
    if any(key in ("reverse", "silence_trailing") for key, values in plan.steps):
        lines.append(_("Reversing audio can require memory for the full recording."))
    for item in items:
        lines.extend([item.path, "  → " + item.output, "  " + (item.skip or item.error or item.detail)])
    details = QPlainTextEdit("\n".join(lines))
    details.setReadOnly(True)
    details.setAccessibleName(_("Recipe steps and per-file results"))
    layout.addWidget(details)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
    start = buttons.addButton(_("Start batch"), QDialogButtonBox.ButtonRole.AcceptRole)
    start.setProperty("primary", True)
    start.setEnabled(bool(ready))
    if dest.get("delete_originals") or dest.get("overwrite_existing"):
        if dest.get("delete_originals") and dest.get("overwrite_existing"):
            warning = _("Existing output files will be replaced. Original files will be deleted after successful conversion.")
        elif dest.get("overwrite_existing"):
            warning = _("Existing output files will be replaced.")
        else:
            warning = _("Original files will be deleted after successful conversion.")
        warning_label = QLabel(warning)
        warning_label.setWordWrap(True)
        layout.addWidget(warning_label)
        consent = QCheckBox(_("Confirm file changes"))
        consent.setAccessibleDescription(warning)
        layout.addWidget(consent)
        start.setEnabled(False)
        consent.toggled.connect(lambda checked: start.setEnabled(bool(ready and checked)))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    accepted = dialog.exec()
    dialog.deleteLater()
    if accepted:
        return items
