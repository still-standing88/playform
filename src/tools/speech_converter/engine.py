import bisect
import os
import re
import sys
import tempfile

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtTextToSpeech import QTextToSpeech

ENGINE_PRIORITY = ["sapi", "macos", "speechd", "flite", "mock"]
IS_WINDOWS = sys.platform == "win32"
RESUME_REWIND_WORDS = 2


def pick_engine_name() -> str:
    available = QTextToSpeech.availableEngines()
    for name in ENGINE_PRIORITY:
        if name in available:
            return name
    return available[0] if available else "mock"


def wrap_pitch_xml(text: str, pitch_middle: int) -> str:
    return f'<pitch middle="{pitch_middle}">\n{text}\n</pitch>'


def utf16_index(text: str, offset: int) -> int:
    """Windows' speech APIs count offsets in UTF-16 code units, one unit more
    than a Python character for every astral character (emoji, rare CJK)
    above the offset, so they have to be counted down before slicing text."""
    if offset <= 0:
        return 0
    units = 0
    for index, char in enumerate(text):
        if units >= offset:
            return index
        units += 2 if ord(char) > 0xFFFF else 1
    return len(text)


def resolve_word_index(text: str, word: str, start: int):
    """The offset the engine reported as an index into `text`. Windows reports
    UTF-16 units while other engines report characters, and they only differ
    once an astral character (emoji, rare CJK) precedes the word, so the word
    itself decides which reading is the right one."""
    if not word:
        return None
    for index in (start, utf16_index(text, start)):
        if 0 <= index and text[index:index + len(word)] == word:
            return index
    return None


def remaining_text(text: str, position: int, rewind_words: int = RESUME_REWIND_WORDS) -> str:
    """The text from `position` on, backed up a few words. The engines
    synthesize roughly a second ahead of what is audible, so the words at the
    cut point were never heard and resuming exactly at `position` would skip
    them."""
    position = max(0, min(position, len(text)))
    starts = [match.start() for match in re.finditer(r"\S+", text)]
    if not starts:
        return text
    index = max(0, bisect.bisect_right(starts, position) - 1 - rewind_words)
    return text[starts[index]:]


class SpeechEngine(QObject):
    state_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine_name = pick_engine_name()
        self.tts = QTextToSpeech(self.engine_name)
        self.tts.stateChanged.connect(self._on_state_changed)
        self._rate = self.tts.rate()
        self._volume = self.tts.volume()

        self._using_sapi_direct = False
        self._sapi_voice = None
        self._direct_text = ""
        self._direct_prefix = 0
        self._direct_pitch = None
        self._direct_remainder = ""
        self._qt_text = ""
        self._qt_word_start = None
        self._qt_remainder = ""
        self.tts.sayingWord.connect(self._on_saying_word)
        self._voice_name = self.tts.voice().name()
        self._enumerator = None
        self._state = "ready"
        self._direct_poll = QTimer(self)
        self._direct_poll.setInterval(250)
        self._direct_poll.timeout.connect(self._poll_direct_speech)
        if IS_WINDOWS and self.engine_name == "sapi":
            self._init_sapi()
            self._select_sapi_voice(self._sapi_voice, self._voice_name)

    def _init_sapi(self):
        try:
            import win32com.client
            self._sapi_voice = win32com.client.gencache.EnsureDispatch("SAPI.SpVoice")
        except Exception:
            self._sapi_voice = None

    def supports_pause_resume(self) -> bool:
        return self._sapi_voice is not None or bool(
            self.tts.engineCapabilities() & QTextToSpeech.Capability.PauseResume
        )

    def supports_pitch_xml(self) -> bool:
        return self._sapi_voice is not None

    def supports_normal_pitch(self) -> bool:
        # SAPI5 silently ignores QTextToSpeech.setPitch() — the XML-tag path above is the
        # only way to control pitch on that engine.
        return self.engine_name != "sapi"

    def available_locales(self):
        return self.tts.availableLocales()

    def available_voices(self):
        return self.tts.availableVoices()

    def voices_for_locale(self, locale):
        # availableVoices() only reports the current locale's voices, so browsing another
        # locale's voices happens on a throwaway instance to leave playback state alone.
        if self._enumerator is None:
            self._enumerator = QTextToSpeech(self.engine_name, self)
        self._enumerator.setLocale(locale)
        return self._enumerator.availableVoices()

    def voices_for_locale_name(self, locale_name: str):
        # availableLocales() can list the same locale name more than once, each entry
        # exposing a different set of voices, so all of them are merged per language.
        pairs = []
        seen = set()
        for locale in self.available_locales():
            if locale.name() != locale_name:
                continue
            for voice in self.voices_for_locale(locale):
                if voice.name() in seen:
                    continue
                seen.add(voice.name())
                pairs.append((locale, voice))
        return pairs

    def current_locale(self):
        return self.tts.locale()

    def current_voice(self):
        return self.tts.voice()

    def set_locale(self, locale):
        self.tts.setLocale(locale)

    def set_voice(self, voice):
        self.tts.setVoice(voice)
        self._voice_name = voice.name()
        if self._sapi_voice is not None:
            try:
                self._select_sapi_voice(self._sapi_voice, self._voice_name)
            except Exception as error:
                self.error_occurred.emit(str(error))

    def apply_voice(self, locale_name: str, voice_name: str):
        if not locale_name or not voice_name:
            return
        for locale, voice in self.voices_for_locale_name(locale_name):
            if voice.name() == voice_name:
                self.set_locale(locale)
                self.set_voice(voice)
                return

    @staticmethod
    def _select_sapi_voice(sapi_voice, voice_name: str):
        if sapi_voice is None or not voice_name:
            return
        # Qt reports "Microsoft David Desktop" where SAPI describes the same token as
        # "Microsoft David Desktop - English (United States)".
        tokens = sapi_voice.GetVoices()
        for index in range(tokens.Count):
            token = tokens.Item(index)
            description = token.GetDescription()
            if description == voice_name or description.startswith(f"{voice_name} -"):
                sapi_voice.Voice = token
                return

    def set_rate(self, value: float):
        self.tts.setRate(value)
        self._rate = self.tts.rate()
        if self._sapi_voice is not None:
            self._sapi_voice.Rate = round(self._rate * 10)

    def set_pitch(self, value: float):
        self.tts.setPitch(value)

    def set_volume(self, value: float):
        self.tts.setVolume(value)
        self._volume = self.tts.volume()
        if self._sapi_voice is not None:
            self._sapi_voice.Volume = round(self._volume * 100)

    def speak(self, text: str, use_pitch_xml: bool = False, pitch_middle: int = 0):
        if not text:
            return

        if self._sapi_voice is not None:
            try:
                self._speak_direct(text, pitch_middle if use_pitch_xml else None)
            except Exception as error:
                self.error_occurred.emit(str(error))
            return

        self._using_sapi_direct = False
        self._qt_text = text
        self._qt_word_start = None
        self._qt_remainder = ""
        self.tts.say(text)

    @staticmethod
    def _sapi_audio_format():
        from win32com.client import constants, gencache

        audio_format = gencache.EnsureDispatch("SAPI.SpAudioFormat")
        # SAPI's highest standard PCM format is 48 kHz, 16-bit stereo.
        audio_format.Type = constants.SAFT48kHz16BitStereo
        return audio_format

    def _speak_direct(self, text: str, pitch_middle: int | None):
        # Qt's SAPI backend exposes no output-format setting. Use SpVoice for
        # both pitch modes and prevent SAPI from reverting to a voice's default
        # (often 16 kHz mono) when the output stream is assigned.
        output = self._sapi_voice.AudioOutputStream
        output.Format = self._sapi_audio_format()
        self._sapi_voice.AllowAudioOutputFormatChangesOnNextSet = False
        self._sapi_voice.AudioOutputStream = output

        use_pitch_xml = pitch_middle is not None
        speak_text = wrap_pitch_xml(text, pitch_middle) if use_pitch_xml else text
        flags = 1 | 2 | (8 if use_pitch_xml else 16)  # Async | Purge | IsXML/IsNotXML
        self._sapi_voice.Speak(speak_text, flags)
        self._direct_text = text
        # The XML markup is part of the spoken string, so SAPI reports word
        # positions as offsets into it, not into the plain text.
        self._direct_prefix = speak_text.find(text)
        self._direct_pitch = pitch_middle
        self._direct_remainder = ""
        self._using_sapi_direct = True
        self._set_state("speaking")

    def pause(self):
        if self._using_sapi_direct and self._sapi_voice is not None:
            try:
                # SAPI's own Pause() lets the ~1 s of already-synthesized audio
                # play out first, which for a short sentence is the whole rest
                # of it. Purging cuts the audio at the device buffer instead;
                # the remainder is spoken again on resume.
                self._direct_remainder = remaining_text(
                    self._direct_text,
                    utf16_index(
                        self._direct_text,
                        self._sapi_voice.Status.InputWordPosition - self._direct_prefix,
                    ),
                )
                self._sapi_voice.Speak("", 2)  # PurgeBeforeSpeak
                self._set_state("paused")
            except Exception as error:
                self.error_occurred.emit(str(error))
            return
        if self._qt_word_start is None:
            # An engine that reports no word positions cannot be resumed from a
            # cut point, so Qt's own pause is all this one can have.
            self.tts.pause()
            return
        self._qt_remainder = remaining_text(self._qt_text, self._qt_word_start)
        self.tts.stop()
        self._set_state("paused")

    def resume(self):
        if self._using_sapi_direct and self._sapi_voice is not None:
            remainder = self._direct_remainder
            self._direct_remainder = ""
            try:
                if remainder:
                    self._speak_direct(remainder, self._direct_pitch)
                else:
                    self._using_sapi_direct = False
                    self._set_state("ready")
            except Exception as error:
                self.error_occurred.emit(str(error))
            return
        remainder = self._qt_remainder
        if not remainder:
            self.tts.resume()
            return
        self._qt_remainder = ""
        self._qt_text = remainder
        self._qt_word_start = None
        # The state stays "paused" until Qt reports it speaking again, so the
        # Ready the purge reports late cannot end the resumed utterance.
        self.tts.say(remainder)

    def stop(self):
        if self._using_sapi_direct and self._sapi_voice is not None:
            try:
                # A purge while the voice is paused leaves it stuck paused in
                # SAPI's own bookkeeping: the status reads idle, but every
                # later Speak() is silently dropped.
                self._sapi_voice.Resume()
                self._sapi_voice.Speak("", 2)  # PurgeBeforeSpeak
                self._set_state("ready")
            except Exception as error:
                self.error_occurred.emit(str(error))
            self._using_sapi_direct = False
            self._direct_remainder = ""
            return
        self._qt_remainder = ""
        self._qt_word_start = None
        self.tts.stop()
        # Qt reports Ready for this one only once its engine gets there, and a
        # purge-pause has already claimed the paused state; stopping ends it.
        self._set_state("ready")

    def state(self):
        return self._state

    def _set_state(self, state: str):
        self._state = state
        if state == "speaking" and self._using_sapi_direct:
            self._direct_poll.start()
        else:
            self._direct_poll.stop()
        self.state_changed.emit(state)

    def _poll_direct_speech(self):
        # SpVoice reports the utterance's own progress, which is the only
        # signal the direct path has that the speech ended -- Qt's engine
        # stays Ready throughout it, so nothing else would clear "speaking".
        try:
            running_state = self._sapi_voice.Status.RunningState
        except Exception as error:
            self.error_occurred.emit(str(error))
            self._using_sapi_direct = False
            self._set_state("ready")
            return
        if running_state == 1:  # SRSEDone: not speaking and not paused
            self._using_sapi_direct = False
            self._direct_remainder = ""
            self._set_state("ready")

    def can_save_to_file(self) -> bool:
        return IS_WINDOWS and self._sapi_voice is not None

    def save_to_file(self, text: str, output_path: str, use_pitch_xml: bool = False, pitch_middle: int = 0) -> bool:
        if not self.can_save_to_file():
            raise RuntimeError(_("Saving speech to a file requires the Windows SAPI5 engine."))

        import pythoncom
        import win32com.client
        from win32com.client import gencache

        # This may run on a worker thread (SaveSpeechJob). self._sapi_voice was created
        # on the main thread's STA apartment, so it can't safely be reused here — call
        # cross-apartment without marshaling and SAPI either raises or silently misbehaves.
        # Initialize a fresh apartment plus a fresh SpVoice local to whichever thread
        # actually runs this method.
        com_initialized = False
        try:
            pythoncom.CoInitialize()
            com_initialized = True
        except pythoncom.com_error:
            pass

        try:
            voice = gencache.EnsureDispatch("SAPI.SpVoice")
            self._select_sapi_voice(voice, self._voice_name)
            voice.Rate = round(self._rate * 10)
            voice.Volume = round(self._volume * 100)

            wav_path = output_path
            needs_transcode = not output_path.lower().endswith(".wav")
            if needs_transcode:
                fd, wav_path = tempfile.mkstemp(suffix=".wav")
                os.close(fd)

            stream = gencache.EnsureDispatch("SAPI.SpFileStream")
            try:
                stream.Format = self._sapi_audio_format()
                stream.Open(wav_path, win32com.client.constants.SSFMCreateForWrite, False)

                voice.AllowAudioOutputFormatChangesOnNextSet = False
                voice.AudioOutputStream = stream

                speak_text = wrap_pitch_xml(text, pitch_middle) if use_pitch_xml else text
                flags = 8 if use_pitch_xml else 0  # IsXML
                voice.Speak(speak_text, flags)
            finally:
                stream.Close()

            if needs_transcode:
                try:
                    self._transcode(wav_path, output_path)
                finally:
                    os.remove(wav_path)
        finally:
            if com_initialized:
                pythoncom.CoUninitialize()

        return True

    @staticmethod
    def _transcode(wav_path: str, output_path: str):
        from tools.ffmpeg_handler import FFmpegHandler
        ffmpeg = FFmpegHandler.create_ffmpeg_instance().option("y")
        ffmpeg.input(wav_path).output(output_path)
        ffmpeg.execute()

    def _on_saying_word(self, word, _id, start, _length):
        if self._using_sapi_direct:
            return
        # Offsets are only trusted where the word really sits: an engine that
        # reports something else, or an event still in flight from a purged
        # utterance, would otherwise cut the text in the wrong place.
        index = resolve_word_index(self._qt_text, word, start)
        if index is None:
            return
        self._qt_word_start = index

    def _on_state_changed(self, state):
        if self._using_sapi_direct:
            # SpVoice is the one speaking, so Qt's Ready for a queued-up Qt
            # utterance would otherwise end the direct one's state mid-sentence.
            return
        if state == QTextToSpeech.State.Ready and self._state == "paused":
            # Qt reports Ready for the purge that implements pause; pausing is
            # ours to end, on resume or stop.
            return
        labels = {
            QTextToSpeech.State.Ready: "ready",
            QTextToSpeech.State.Speaking: "speaking",
            QTextToSpeech.State.Paused: "paused",
            QTextToSpeech.State.Error: "error",
        }
        self._set_state(labels.get(state, "ready"))
        if state == QTextToSpeech.State.Error:
            self.error_occurred.emit(self.tts.errorString())
