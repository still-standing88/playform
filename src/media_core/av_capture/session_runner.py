import json
import logging
import os
import re
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import datetime
from time import monotonic
from uuid import uuid4

from .mediacap import PROCESS_OPTIONS, check_mediacap, recording_args
from .models import VIDEO_KINDS


@dataclass
class _Recording:
    source_ids: list[str]
    title: str
    path: str
    process: subprocess.Popen
    ready: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)
    started_at: float = 0.0
    saved: bool = False

    def notify(self, callback, value):
        for source_id in self.source_ids:
            callback(source_id, value)

    def send(self, command):
        if self.finished.is_set():
            return
        try:
            self.process.stdin.write(command + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            pass


class CaptureSessionRunner:
    def __init__(
        self, session, sources, capabilities, *,
        on_source_started, on_source_error, on_source_stopped,
        on_source_progress, on_state_changed, on_source_exit,
    ):
        self.session = session
        self.sources = sources
        self.capabilities = capabilities
        self._on_source_started = on_source_started
        self._on_source_error = on_source_error
        self._on_source_stopped = on_source_stopped
        self._on_source_progress = on_source_progress
        self._on_state_changed = on_state_changed
        self._on_source_exit = on_source_exit
        self._recordings = []
        self._parts_dir = None
        self._output_path = None

    def start(self):
        if not self.capabilities.executable:
            self._on_source_error("", check_mediacap().message)
            return False
        enabled_sources = [source for source in self.sources if source.enabled]
        devices_by_kind = {}
        discovery_errors = {}
        for kind in dict.fromkeys(source.kind for source in enabled_sources):
            try:
                devices_by_kind[kind] = self.capabilities.list_devices(kind)
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                discovery_errors[kind] = str(exc)

        available_sources = []
        for source in enabled_sources:
            if source.kind in discovery_errors:
                self._on_source_error(source.id, discovery_errors[source.kind])
                continue
            device = self.capabilities.resolve_device(
                devices_by_kind[source.kind], source.device_id, source.device_name or source.settings.get("screen_name", ""),
            )
            if device is None:
                self._on_source_error(source.id, "The device is no longer available. Edit the source to select it again.")
                continue
            available_sources.append((source, device))

        if not available_sources:
            return False

        output_dir = os.path.abspath(os.path.expanduser(self.session.output_dir))
        try:
            os.makedirs(output_dir, exist_ok=True)
        except OSError as exc:
            self._on_source_error("", f"Could not create output directory: {exc}")
            return False

        videos = [pair for pair in available_sources if pair[1].kind in VIDEO_KINDS]
        audio = [pair for pair in available_sources if pair[1].kind not in VIDEO_KINDS]
        container = self.session.video_format if videos else self.session.audio_format
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", self.session.name).strip(" .")[:90] or "capture"
        filename = f"{name}_{timestamp}_{uuid4().hex[:8]}.{container}"
        self._output_path = os.path.join(output_dir, filename)

        # MediaCap synchronizes one video and all audio in a single process.
        # Additional video tracks need separate encoders, then a lossless remux.
        groups = [videos[:1] + audio] + [[video] for video in videos[1:]]
        if len(groups) > 1:
            from player.util.utilities import resolve_ffmpeg_binary_path
            self._ffmpeg = resolve_ffmpeg_binary_path()
            if not self._ffmpeg or not os.path.isfile(self._ffmpeg):
                self._on_source_error("", "Install FFmpeg to record more than one video source.")
                return False
            self._parts_dir = tempfile.mkdtemp(prefix=".capture-", dir=output_dir)

        for index, group in enumerate(groups):
            path = self._output_path
            if self._parts_dir:
                path = os.path.join(self._parts_dir, f"{index}.{container}")
            try:
                inputs = [(device, source.settings) for source, device in group]
                args = recording_args(inputs, container, path)
                process = subprocess.Popen(
                    [self.capabilities.executable, *args],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    encoding="utf-8", errors="replace", **PROCESS_OPTIONS,
                )
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                for source, _device in group:
                    self._on_source_error(source.id, str(exc))
                continue
            recording = _Recording([source.id for source, _device in group], group[0][0].friendly_name, path, process)
            self._recordings.append(recording)
            threading.Thread(target=self._read_events, args=(recording,), daemon=True).start()

        deadline = monotonic() + 25
        for recording in self._recordings:
            if not recording.ready.wait(max(0, deadline - monotonic())):
                recording.notify(self._on_source_error, "MediaCap did not start the recording in time.")
                recording.process.kill()
        return any(recording.started_at for recording in self._recordings)

    def _read_events(self, recording):
        process = recording.process
        error = ""
        last_line = ""
        paused_at = None
        paused_seconds = 0.0
        try:
            with process.stdout:
                for line in process.stdout:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        last_line = line.strip() or last_line
                        continue
                    if not isinstance(event, dict):
                        continue
                    event_type = event.get("event")
                    if event_type == "started":
                        recording.started_at = monotonic()
                        recording.ready.set()
                        recording.notify(self._on_source_started, self._output_path)
                    elif event_type == "paused" and paused_at is None:
                        paused_at = monotonic()
                    elif event_type == "resumed" and paused_at is not None:
                        paused_seconds += monotonic() - paused_at
                        paused_at = None
                    elif event_type == "status" and paused_at is None:
                        elapsed = max(0, event["elapsed_seconds"] - paused_seconds)
                        recording.notify(self._on_source_progress, elapsed)
                    elif event_type == "error":
                        error = event.get("message", "")
                    elif event_type == "control-error":
                        recording.notify(self._on_source_error, event.get("message", "MediaCap control failed."))
        finally:
            return_code = process.wait()
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                if return_code or not recording.started_at:
                    message = error or last_line or f"MediaCap stopped with exit code {return_code}."
                    recording.notify(self._on_source_error, message)
                elif os.path.isfile(recording.path) and os.path.getsize(recording.path):
                    recording.saved = True
                else:
                    recording.notify(self._on_source_error, "MediaCap did not save a recording.")
            finally:
                recording.ready.set()
                recording.finished.set()
                self._on_source_exit(self)

    def all_finished(self):
        return all(recording.finished.is_set() for recording in self._recordings)

    def pause(self):
        for recording in self._recordings:
            recording.send("pause")
        self._on_state_changed("paused")

    def resume(self):
        for recording in self._recordings:
            recording.send("resume")
        self._on_state_changed("recording")

    def stop(self):
        for recording in self._recordings:
            recording.send("stop")
        deadline = monotonic() + 10
        for recording in self._recordings:
            if not recording.finished.wait(max(0, deadline - monotonic())):
                recording.process.kill()
        for recording in self._recordings:
            if not recording.finished.wait(2):
                raise RuntimeError(f"MediaCap did not close {recording.path} in time.")

        saved = [recording for recording in self._recordings if recording.saved]
        if self._parts_dir:
            self._combine_video_tracks(saved)
        for recording in saved:
            recording.notify(self._on_source_stopped, self._output_path)
        return bool(saved)

    def _combine_video_tracks(self, saved):
        try:
            if len(saved) == 1:
                os.replace(saved[0].path, self._output_path)
            elif saved:
                # Publish only a completed file. Keep the inputs for recovery
                # if the muxer fails or the destination runs out of space.
                staged = os.path.join(self._parts_dir, os.path.basename(self._output_path))
                args = [self._ffmpeg, "-nostdin", "-v", "error", "-n"]
                # Device preparation takes different amounts of time. Align
                # tracks using each MediaCap process's start event.
                start = min(recording.started_at for recording in saved)
                for recording in saved:
                    offset = recording.started_at - start
                    args.extend(["-itsoffset", f"{offset:.6f}", "-i", recording.path])
                for index, recording in enumerate(saved):
                    args.extend(["-map", f"{index}:v:0", "-map", f"{index}:a?",
                                 f"-metadata:s:v:{index}", f"title={recording.title}"])
                result = subprocess.run(
                    [*args, "-c", "copy", staged], capture_output=True,
                    encoding="utf-8", errors="replace", **PROCESS_OPTIONS,
                )
                if result.returncode:
                    raise RuntimeError(result.stderr.strip() or f"FFmpeg exited with code {result.returncode}")
                os.replace(staged, self._output_path)
        except (OSError, RuntimeError) as exc:
            raise RuntimeError(f"Could not save the session. Recordings kept in {self._parts_dir}: {exc}") from exc

        try:
            if len(saved) > 1:
                for recording in saved:
                    os.remove(recording.path)
            os.rmdir(self._parts_dir)
        except OSError:
            logging.warning("Capture parts remain in %s", self._parts_dir, exc_info=True)
