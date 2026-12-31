import os
import sys
import threading
import locale

from pathlib import Path
from PySide6.QtCore import QCoreApplication, QEventLoop, QLibraryInfo, Qt, QTimer, QTranslator
from PySide6.QtGui import QFont
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from utilities.i18n import get_locale_dir, install_translation
from utilities.media_utils import is_external_media_url


def _log(msg: str) -> None:
    """Write to stdout if available (None in windowed frozen builds)."""
    out = sys.__stdout__
    if out is not None:
        out.write(msg)
        out.flush()

LOCAL_SERVER_NAME = "PlayFormLocalIPC"
FOCUS_REQUEST = "\n"


def _clean_path_arg(raw_arg: str) -> str:
    arg = raw_arg.strip().strip('"').strip("'").strip()
    if not arg:
        return arg
    if not is_external_media_url(arg):
        arg = os.path.abspath(arg)
    return arg


def _send_via_local_socket(path: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(LOCAL_SERVER_NAME)
    if not socket.waitForConnected(3000):
        return False
    loop = QEventLoop()
    timer = QTimer(singleShot=True)
    timer.timeout.connect(loop.quit)
    socket.readyRead.connect(loop.quit)
    socket.disconnected.connect(loop.quit)
    payload = (FOCUS_REQUEST if path == FOCUS_REQUEST else path + "\n").encode("utf-8")
    if socket.write(payload) != len(payload):
        socket.disconnectFromServer()
        return False
    socket.flush()
    if not socket.bytesAvailable():
        timer.start(3000)
        loop.exec()
    acknowledged = bytes(socket.read(1)) == b"\n"
    socket.disconnectFromServer()
    return acknowledged


def _allow_foreground() -> None:
    """Grant the already-running instance permission to take the foreground
    when it handles the path this process is handing it.

    Windows refuses SetForegroundWindow from a process the user did not just
    interact with, which is why the receiving instance's raise/activate could
    silently do nothing. As the process the user *did* just launch (a file
    association launch or a second instance), this process can grant that
    permission on its behalf. No-op elsewhere - Qt's activateWindow is
    sufficient on macOS/Linux."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:
        pass


def setup_environment():
    from utilities.functions import get_bin_dir, get_parent_dir

    directories = dict.fromkeys((get_bin_dir(), os.path.join(get_parent_dir(), "bin")))
    bins = [path for path in directories if os.path.isdir(path)]
    if bins:
        os.environ["PATH"] = os.pathsep.join([*bins, os.environ.get("PATH", "")])

    if getattr(sys, 'frozen', False):
        BASE_DIR = Path(sys.executable).parent
        os.environ['QT_PLUGIN_PATH'] = str(BASE_DIR / "PySide6" / "qt-plugins")
    else:
        BASE_DIR = Path(__file__).parent

    return BASE_DIR


BASE_FONT_POINT_SIZE = 9
MIN_UI_ZOOM_LEVEL = -4
MAX_UI_ZOOM_LEVEL = 10


def apply_ui_zoom(app, zoom_level=None):
    from app_config import prefs
    if zoom_level is None:
        zoom_level = prefs.prefs.get("ui_zoom_level", 0)
    zoom_level = max(MIN_UI_ZOOM_LEVEL, min(MAX_UI_ZOOM_LEVEL, zoom_level))
    app.setFont(QFont("Segoe UI", BASE_FONT_POINT_SIZE + zoom_level))
    if app.styleSheet():
        # Styled widgets keep a resolved font until their styles are reapplied.
        from utilities.theme_manager import apply_theme, get_current_theme
        apply_theme(get_current_theme(), app)
    return zoom_level


def setup_application_style(app):
    from utilities.theme_manager import setup_theme
    app.setStyle('Fusion')
    apply_ui_zoom(app)
    setup_theme(app)


def initialize_app_guard(cli_args):
    import app_guard
    app_instance = app_guard.AppGuard()
    app_instance.init("PlayForm", lambda: None, False)

    if not app_instance.is_primary_instance():
        _allow_foreground()
        paths = list(filter(None, map(_clean_path_arg, cli_args[1:])))
        for path in paths or [FOCUS_REQUEST]:
            _log(f"[PlayForm IPC] Secondary sending: {path}\n")
            if not _send_via_local_socket(path):
                app_instance.send_msg_request("cli-args", path)
        app_instance.release()
        return None, True

    return app_instance, False


def initialize_modules(splash):
    splash.update_message(_("Loading configuration..."))
    import app_config
    from app_config import key_config
    translation = install_translation(app_config.prefs.prefs.get("language"))
    # Standard Qt buttons and menus use Qt's own catalogs.
    language = translation.info().get("language")
    if language:
        app = QCoreApplication.instance()
        translator = QTranslator(app)
        catalog = f"qtbase_{language}"
        if (translator.load(catalog, str(get_locale_dir() / language))
                or translator.load(catalog, QLibraryInfo.path(QLibraryInfo.TranslationsPath))):
            app.installTranslator(translator)
    if app_config.prefs.prefs.get("should_restart"):
        app_config.prefs.prefs["should_restart"] = False
        app_config.prefs.save()

    splash.update_message(_("Loading database..."))
    import app_db

    splash.update_message(_("Initializing locale..."))
    locale.setlocale(locale.LC_NUMERIC, 'C')
    key_config.load_keys()
    from utilities.speech import speech_manager
    from app_config import load_speech_config

    def _init_speech():
        speech_manager.init()
        load_speech_config()

    threading.Thread(target=_init_speech, daemon=True).start()
    return app_db, key_config


def create_main_window(splash, cli_args):
    from gui.main_window import MainWindow
    window = MainWindow()

    for raw_arg in cli_args[1:]:
        path = _clean_path_arg(raw_arg)
        if path:
            window.load_external_path(path)

    from update_checker import UpdateChecker
    UpdateChecker.instance(parent=window)
    return window


def start_local_server(window):
    QLocalServer.removeServer(LOCAL_SERVER_NAME)
    server = QLocalServer()
    if not server.listen(LOCAL_SERVER_NAME):
        _log("[PlayForm IPC] Primary: failed to start local server\n")
        return None

    def on_new_connection():
        client = server.nextPendingConnection()
        if not client:
            return
        client.disconnected.connect(client.deleteLater)
        client.readyRead.connect(lambda c=client: _read_client(c, window))
        _read_client(client, window)

    server.newConnection.connect(on_new_connection)
    _log(f"[PlayForm IPC] Primary: local server started\n")
    return server


def _read_client(client, window):
    if client.property("requestReceived") or not client.canReadLine():
        return
    path = bytes(client.readLine()).decode("utf-8").removesuffix("\n")
    client.setProperty("requestReceived", True)
    client.write(b"\n")
    client.flush()
    window.external_launch_requested.emit(path)


def setup_ipc_handlers(app_instance, window):
    window.external_launch_requested.connect(
        window.handle_external_launch, Qt.ConnectionType.QueuedConnection
    )

    def handle_cli_args(data):
        _log(f"[PlayForm IPC] AppGuard received: {data}\n")
        path = data.get("msg_data", "") if isinstance(data, dict) else ""
        if path:
            window.external_launch_requested.emit("" if path == FOCUS_REQUEST else path)

    cli_args_msg = app_instance.create_ipc_msg("cli-args", handle_cli_args)
    app_instance.register_msg(cli_args_msg)
    _log("[PlayForm IPC] AppGuard handler registered\n")


def setup_cleanup(app, app_instance, app_db):
    from utilities.speech import speech_manager

    def release():
        try:
            speech_manager.stop_queue()
        except Exception:
            pass

        try:
            app_db.user_db.close_connection()
        except Exception:
            pass

        try:
            app_db.media_db.close_connection()
        except Exception:
            pass
        app_instance.release()

    app.aboutToQuit.connect(release)
