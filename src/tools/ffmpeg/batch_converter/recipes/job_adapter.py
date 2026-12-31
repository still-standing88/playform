"""Use the existing progress signals and pause-between-files contract."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from media_core.ffmpeg.conversion_job import ConversionRunner
from tools.ffmpeg.batch_converter.job import BatchConverterJob
from .render import render, probe


class RecipeRunner(ConversionRunner):
    def __init__(self, files, plan, destination, **kwargs):
        super().__init__([], {}, [], destination, **kwargs)
        self.files = files
        self.plan = plan

    def _publish(self, item):
        target = Path(item.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        source_stat = os.stat(item.path)
        with TemporaryDirectory(prefix=".playform-", dir=target.parent) as directory:
            pending = Path(directory) / target.name
            render(self.ffmpeg_executable, item.path, pending, self.plan, item.rate,
                   log=self._on_log_line, progress=self._on_file_progress)
            result = probe(self.ffprobe_executable, pending)
            if result.duration != "?" and float(result.duration) <= 0:
                raise ValueError(_("Empty output"))
            if self.plan.video and not result.video:
                raise ValueError(_("Output missing video"))
            if self.destination_options.get("overwrite_existing"):
                os.replace(pending, target)
            elif os.name == "nt":
                os.rename(pending, target)
            else:
                os.link(pending, target)
        if self.destination_options.get("delete_originals"):
            try:
                current = os.stat(item.path)
                if (not os.path.samestat(source_stat, current) or source_stat.st_size != current.st_size
                        or source_stat.st_mtime_ns != current.st_mtime_ns or os.path.samefile(item.path, target)):
                    return _(" (kept changed source)")
                os.remove(item.path)
            except OSError as error:
                return _(" (could not delete original — {error})").format(error=error)
        return ""

    def run(self):
        lines = []
        total = len(self.files)
        for index, item in enumerate(self.files):
            self._resume_event.wait()
            if not self._is_running:
                break
            self._on_overall_progress(index, total, os.path.basename(item.path))
            success = True
            try:
                if item.skip:
                    message = _("Skipped ({reason}) — {path}").format(reason=item.skip, path=item.path)
                elif item.error:
                    raise ValueError(item.error)
                else:
                    message = _("OK: {path} -> {output}").format(path=item.path, output=item.output) + self._publish(item)
            except Exception as error:
                success = False
                message = _("FAILED: {path} — {error}").format(path=item.path, error=error)
            lines.append(message)
            self._on_file_completed(item.path, success, message)
        if self.destination_options.get("create_log_file"):
            self._write_log(lines)
        if self._is_running:
            self._on_overall_progress(total, total, "")
        return self._is_running


class RecipeJob(BatchConverterJob):
    def __init__(self, files, plan, destination, binaries):
        super().__init__([], {}, [], destination)
        self._runner = RecipeRunner(
            files, plan, destination, ffmpeg_executable=binaries[0], ffprobe_executable=binaries[1],
            on_overall_progress=self.overall_progress.emit, on_file_progress=self.file_progress.emit,
            on_file_completed=self.file_completed.emit, on_log_line=self.log_line.emit)
