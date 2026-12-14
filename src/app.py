import os
import sys

from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from utilities.i18n import install_translation
from utilities.functions import setup_mpv_binaries, get_logs_dir
from utilities.crash_handler import install_crash_handler
from app_info import APP_NAME, APP_VERSION, APP_PUBLISHER, APP_WEBSITE, setup_env

def main():
    cli_args = sys.argv
    # Parsed as a plain argv flag (not an env var) so it works the same way
    # from a compiled/frozen binary as from `python app.py --debug` -- no
    # environment setup needed to get a richer crash dump when one's
    # actually being chased down. Stripped out before cli_args is used
    # elsewhere (initialize_app_guard/create_main_window treat remaining
    # arguments as paths or URLs to open).
    debug_mode = "--debug" in cli_args
    if debug_mode:
        cli_args = [a for a in cli_args if a != "--debug"]
        os.environ["PLAYFORM_DEBUG"] = "1"

    setup_env()
    setup_mpv_binaries()
    install_crash_handler(get_logs_dir())
    install_translation()

    from log_handler import install_qt_message_handler
    install_qt_message_handler()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_PUBLISHER)
    app.setOrganizationDomain(APP_WEBSITE)
    from utilities.icon_loader import get_app_icon
    app.setWindowIcon(get_app_icon())

    from app_init import initialize_app_guard
    app_instance, should_exit = initialize_app_guard(cli_args)
    if should_exit:
        sys.exit(0)
    
    splash = None
    try:
        from app_init import (
            setup_environment,
            setup_application_style,
            initialize_modules,
            create_main_window,
            start_local_server,
            setup_ipc_handlers,
            setup_cleanup
        )
        from loading import LoadingSplash

        setup_environment()
        setup_application_style(app)
        from app_config import prefs
        start_in_tray = (
            len(cli_args) == 1 and prefs.prefs["start_minimized_to_tray"]
            and QSystemTrayIcon.isSystemTrayAvailable()
        )
        splash = LoadingSplash()
        if not start_in_tray:
            splash.show()
            app.processEvents()
        app_db, key_config = initialize_modules(splash)
        window = create_main_window(splash, cli_args)
        window.local_ipc_server = start_local_server(window)
        setup_ipc_handlers(app_instance, window)
        key_config.initialize(window.global_hotkeys)
        key_config.apply_global_hotkeys()
        setup_cleanup(app, app_instance, app_db)
        
        splash.update_message(_("Starting application..."))
        if start_in_tray and window.tray.is_available():
            window.hide_to_tray(notify=False)
            splash.close()
        else:
            if splash.isVisible():
                splash.finish(window)
            window.show_or_maximize()
        window.start_player_warmup()
        if len(cli_args) > 1:
            window.bring_to_front()
        
        exit_code = app.exec()
    except Exception as e:
        if splash is not None:
            splash.close()
        exc_t = sys.exc_info()[2]
        raise Exception(f"Error: {e}").with_traceback(exc_t)
        exit_code = 1
    from utilities.functions import get_restart_flag, set_restart_flag, restart_app
    if get_restart_flag():
        set_restart_flag(False)
        restart_app()
    sys.exit(exit_code)

if __name__ == "__main__":
    main()
