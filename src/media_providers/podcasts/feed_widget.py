import os
import html
import bleach

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget, QListWidgetItem,
    QLineEdit, QPushButton, QLabel, QTreeWidget, QTreeWidgetItem, QComboBox,
    QMenu, QMessageBox, QInputDialog, QProgressDialog, QHeaderView, QApplication, QFileDialog
)
from PySide6.QtCore import Qt, QUrl, Signal, QTimer
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices

from urllib.parse import urlparse
from datetime import datetime
from time import mktime
from xml.etree import ElementTree as ET

from utilities.functions import get_app_path, get_cache_dir
from app_constance.styles import border_color
from media_core.podcasts.feed_manager import FeedManager
from media_core.podcasts.episode_state import PodcastEpisodeStateStore, episode_key
from media_core.podcasts.opml import import_opml, export_opml
from media_providers.podcasts.entry_detail_dialog import EntryDetailDialog
from media_providers.podcasts.feed_job import FeedJob
from media_providers.podcasts.directory_job import PodcastDirectoryJob
from media_providers.podcasts.detail_browser import PodcastDetailsBrowser


class FeedWidget(QWidget):
    play_requested = Signal(str, object)
    queue_requested = Signal(str, object)
    open_download_requested = Signal(str, object)
    episode_download_requested = Signal(str, object)
    episode_download_all_requested = Signal(str)

    COMMON_FIELDS = ['title', 'published', 'link']
    LONG_TEXT_FIELDS = ['summary', 'description', 'content']
    BLACKLIST = ['published_parsed', 'updated_parsed', 'guidislink', 
                 'title_detail', 'summary_detail', 'author_detail', 
                 'links', 'content']
    
    @staticmethod
    def _migrate_legacy_cache_dir(legacy_cache_dir, cache_dir):
        if not os.path.isdir(legacy_cache_dir) or os.path.abspath(legacy_cache_dir) == os.path.abspath(cache_dir):
            return
        try:
            os.makedirs(cache_dir, exist_ok=True)
            for name in os.listdir(legacy_cache_dir):
                src = os.path.join(legacy_cache_dir, name)
                dst = os.path.join(cache_dir, name)
                try:
                    if not os.path.exists(dst):
                        os.replace(src, dst)
                except Exception:
                    pass
            try:
                os.rmdir(legacy_cache_dir)
            except Exception:
                pass
        except Exception:
            pass

    def __init__(self, parent=None, state_store=None):
        super().__init__(parent)
        cache_dir = os.path.join(get_cache_dir(), 'podcasts')
        for legacy in ('podcast_cache', os.path.join('cache', 'podcasts')):
            self._migrate_legacy_cache_dir(os.path.join(get_app_path(), 'data', legacy), cache_dir)
        self.feed_mgr = FeedManager(cache_dir=cache_dir)
        self.state_store = state_store or PodcastEpisodeStateStore()
        self.downloader = None
        self._downloaded_paths = {}
        self.current_feed_url = None
        self.current_view = "show"
        self.all_entries = []
        self.filtered_entries = []
        self.sort_key = 'published_parsed'
        self.sort_reverse = True
        self._active_job = None
        self._active_progress = None
        self._directory_job = None
        self._last_feed_job_error = None
        from app_db import app_settings
        self._settings = app_settings
        try:
            self._retention_days = max(0, min(3650, int(self._settings.get("podcast_retention_days", 0))))
        except (TypeError, ValueError, OverflowError):
            self._retention_days = 0
        self._scheduled_refresh_enabled = bool(self._settings.get("podcast_daily_refresh_enabled", False))
        self._refresh_paused = bool(self._settings.get("podcast_refresh_paused", False))
        try:
            self._refresh_interval_hours = max(1, min(168, int(self._settings.get("podcast_refresh_interval_hours", 24))))
        except (TypeError, ValueError, OverflowError):
            self._refresh_interval_hours = 24
        self.setup_ui()
        self.load_feeds()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(60 * 60 * 1000)
        self._refresh_timer.timeout.connect(self._run_scheduled_refresh)
        if self._scheduled_refresh_enabled:
            self._refresh_timer.start()
            QTimer.singleShot(60_000, self._run_scheduled_refresh)
        if self._retention_days:
            self._apply_retention()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)
        
        search_layout = QHBoxLayout()
        search_label = QLabel(_("Search:"))
        self.search_box = QLineEdit()
        search_label.setBuddy(self.search_box)
        self.search_box.setAccessibleName(_("Search podcast episodes"))
        self.search_box.setPlaceholderText(_("Type and press Enter to search entries..."))
        self.search_box.returnPressed.connect(self.perform_search)
        search_btn = QPushButton(_("Search"))
        search_btn.clicked.connect(self.perform_search)
        clear_btn = QPushButton(_("Clear"))
        clear_btn.clicked.connect(self.clear_search)
        self.status_filter = QComboBox()
        for label, value in ((_("All Statuses"), "all"), (_("New"), "new"),
                             (_("In Progress"), "progress"), (_("Played"), "played"),
                             (_("Downloaded"), "downloaded")):
            self.status_filter.addItem(label, value)
        self.status_filter.setAccessibleName(_("Filter episode status"))
        self.status_filter.setAccessibleDescription(_("Filter episodes by playback or download status."))
        self.status_filter.currentIndexChanged.connect(self.perform_search)
        
        search_layout.addWidget(search_label)
        search_layout.addWidget(self.search_box, 1)
        search_layout.addWidget(search_btn)
        search_layout.addWidget(clear_btn)
        search_layout.addWidget(self.status_filter)
        main_layout.addLayout(search_layout)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        feed_container = QWidget()
        feed_layout = QVBoxLayout(feed_container)
        feed_layout.setContentsMargins(0, 0, 0, 0)
        feed_label = QLabel(_("<b>Feeds</b>"))
        feed_layout.addWidget(feed_label)

        self.view_selector = QComboBox()
        self.view_selector.setAccessibleName(_("Podcast episode view"))
        self.view_selector.setAccessibleDescription(_("Choose selected show, all episodes, or continue watching."))
        self.view_selector.addItem(_("Selected Show"), "show")
        self.view_selector.addItem(_("All Episodes"), "all")
        self.view_selector.addItem(_("Continue Watching"), "continue")
        self.view_selector.currentIndexChanged.connect(self.on_view_changed)
        feed_layout.addWidget(self.view_selector)

        self.group_filter = QComboBox()
        self.group_filter.setAccessibleName(_("Filter podcast group"))
        self.group_filter.setAccessibleDescription(_("Filter shows and episodes by subscription group."))
        self.group_filter.currentIndexChanged.connect(self.on_group_filter_changed)
        feed_layout.addWidget(self.group_filter)
        
        self.feed_list = QListWidget()
        self.feed_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.feed_list.customContextMenuRequested.connect(self.show_feed_context_menu)
        self.feed_list.setAlternatingRowColors(True)
        self.feed_list.currentItemChanged.connect(self.on_feed_changed)
        self.feed_list.setAccessibleName(_("Feed List"))
        self.feed_list.setAccessibleDescription(_("List of RSS feeds. Right-click for options."))
        feed_layout.addWidget(self.feed_list)
        
        splitter.addWidget(feed_container)
        
        entry_container = QWidget()
        entry_layout = QVBoxLayout(entry_container)
        entry_layout.setContentsMargins(0, 0, 0, 0)
        entry_label = QLabel(_("<b>Entries</b>"))
        entry_layout.addWidget(entry_label)
        
        self.entry_tree = QTreeWidget()
        self.entry_tree.setColumnCount(6)
        self.entry_tree.setHeaderLabels([_("Title"), _("Published"), _("Podcast show"), _("Status"), _("Download"), _("Link")])
        self.entry_tree.setAlternatingRowColors(True)
        self.entry_tree.setRootIsDecorated(False)
        self.entry_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.entry_tree.customContextMenuRequested.connect(self.show_entry_context_menu)
        self.entry_tree.currentItemChanged.connect(self.on_entry_changed)
        self.entry_tree.itemDoubleClicked.connect(lambda item, _column: self.play_entry(item))
        self.entry_tree.setAccessibleName(_("Entry Tree"))
        self.entry_tree.setAccessibleDescription(_("Tree of feed entries with title, date, and link. Right-click for options."))
        self.entry_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.entry_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.entry_tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.entry_tree.header().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.entry_tree.header().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.entry_tree.header().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        entry_layout.addWidget(self.entry_tree, 2)
        
        detail_label = QLabel(_("<b>Summary/Description</b>"))
        entry_layout.addWidget(detail_label)
        
        self.detail_text = PodcastDetailsBrowser()
        self.detail_text.setOpenExternalLinks(True)
        self.detail_text.setTabChangesFocus(True)
        self.detail_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse |
            Qt.TextInteractionFlag.TextSelectableByKeyboard |
            Qt.TextInteractionFlag.LinksAccessibleByMouse |
            Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        self.detail_text.setAccessibleName(_("Entry Detail Text"))
        self.detail_text.setAccessibleDescription(_("Summary and description of selected entry"))
        # Short summaries shouldn't claim all remaining vertical space; long
        # ones scroll inside the browser.
        self.detail_text.setMaximumHeight(240)
        entry_layout.addWidget(self.detail_text, 1)
        
        splitter.addWidget(entry_container)
        
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        
        main_layout.addWidget(splitter)

    def validate_url(self, url):
        try:
            result = urlparse(url)
            return all([result.scheme in ['http', 'https'], result.netloc])
        except:
            return False

    def _run_feed_job(self, mode, urls, *, progress_text, maximum=0, on_finished=None, force=True):
        """Runs a FeedManager operation on a background QThread instead of
        blocking the GUI thread on feedparser.parse() -- see
        media_providers.podcasts.feed_job.FeedJob. `on_finished(success)` is
        called once the job completes (or is cancelled)."""
        if self._active_job is not None:
            QMessageBox.information(self, _("Busy"), _("A feed operation is already in progress."))
            return

        progress = QProgressDialog(progress_text, _("Cancel"), 0, maximum, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.show()

        job = FeedJob(self.feed_mgr, mode, urls, force=force)
        self._active_job = job
        self._active_progress = progress

        job.feed_started.connect(
            lambda url: progress.setLabelText(_("Refreshing:\n{url}...").format(url=url[:60]))
        )
        job.feed_updated.connect(self._on_feed_job_updated)
        job.feed_error.connect(self._on_feed_job_error)
        if maximum:
            job.progress.connect(lambda done, total: progress.setValue(done))
        progress.canceled.connect(job.stop)

        def cleanup(success):
            progress.close()
            self._active_job = None
            self._active_progress = None
            if on_finished:
                on_finished(success)
            job.deleteLater()

        job.finished_all.connect(cleanup)
        job.start()

    def _on_feed_job_updated(self, url, data):
        meta = self.feed_mgr.feeds_meta.get(url)
        if meta is not None:
            if data and not data.get("bozo", 0):
                meta["last_error"] = ""
            else:
                exception = data.get("bozo_exception") if data else None
                meta["last_error"] = str(exception or _("Feed could not be parsed"))
            self.feed_mgr._save_meta()
        self._update_feed_list_item_title(url)
        self._update_feed_status_tooltip(url)

    def _on_feed_job_error(self, url, message):
        self._last_feed_job_error = message
        if url in self.feed_mgr.feeds_meta:
            self.feed_mgr.feeds_meta[url]["last_error"] = message
            self.feed_mgr._save_meta()
            self._update_feed_status_tooltip(url)

    def _update_feed_status_tooltip(self, url):
        meta = self.feed_mgr.feeds_meta.get(url, {})
        parts = [url]
        refreshed = meta.get("last_refresh")
        stale = False
        if refreshed:
            try:
                refreshed_dt = datetime.fromisoformat(refreshed)
                interval = int(meta.get("refresh_interval_hours") or self._refresh_interval_hours)
                stale = (datetime.now(refreshed_dt.tzinfo) - refreshed_dt).total_seconds() > \
                    interval * 3600 * 1.5
                refreshed = refreshed_dt.astimezone().strftime("%Y-%m-%d %H:%M %Z")
                if self._scheduled_refresh_enabled:
                    next_time = datetime.fromtimestamp(
                        refreshed_dt.timestamp() + interval * 3600
                    ).astimezone().strftime("%Y-%m-%d %H:%M %Z")
                    parts.append(_("Next scheduled refresh: {time}").format(time=next_time))
            except (TypeError, ValueError):
                pass
            parts.append(_("Last successful refresh: {time}").format(time=refreshed))
        elif self._scheduled_refresh_enabled and not self._refresh_paused:
            parts.append(_("First scheduled refresh: about one minute after startup"))
        if self._refresh_paused:
            parts.append(_("Feed refresh is paused"))
        if stale:
            parts.append(_("Cached feed may be stale"))
        if meta.get("last_error"):
            parts.append(_("Last refresh issue: {error}").format(error=meta["last_error"]))
        tooltip = "\n".join(parts)
        for index in range(self.feed_list.count()):
            item = self.feed_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == url:
                item.setToolTip(tooltip)
                break

    def _update_feed_list_item_title(self, url):
        # Fixes titles that were stuck showing the raw feed URL: load_feeds()
        # only ever set this label once, at list-build time, using whatever
        # was already cached -- nothing rewrote it after a later successful
        # fetch. Every FeedJob completion routes through here instead.
        data = self.feed_mgr.get_feed_data(url)
        if not data or not hasattr(data, 'feed'):
            return
        title = getattr(data.feed, 'title', None)
        if not title:
            return
        for i in range(self.feed_list.count()):
            item = self.feed_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == url and item.text() != title:
                item.setText(title)
                break

    def show_feed_context_menu(self, pos):
        menu = QMenu(self)
        item = self.feed_list.itemAt(pos)
        if item:
            refresh_action = QAction(_("Refresh Feed"), menu)
            refresh_action.triggered.connect(self.refresh_current_feed)
            menu.addAction(refresh_action)

            download_all_action = QAction(_("Download All Episodes"), menu)
            download_all_action.triggered.connect(
                lambda: self.episode_download_all_requested.emit(
                    item.data(Qt.ItemDataRole.UserRole)
                )
            )
            menu.addAction(download_all_action)

            show_menu = menu.addMenu(_("Show Settings"))

            update_url_action = QAction(_("Update Feed URL"), menu)
            update_url_action.triggered.connect(self.update_feed_url)
            show_menu.addAction(update_url_action)

            group_action = QAction(_("Set Show Group…"), menu)
            group_action.triggered.connect(lambda _checked=False, feed=item.data(Qt.ItemDataRole.UserRole):
                                           self.set_feed_group(feed))
            show_menu.addAction(group_action)

            media_menu = show_menu.addMenu(_("Preferred Episode Format"))
            media_actions = QActionGroup(media_menu)
            media_actions.setExclusive(True)
            current_media = self.feed_mgr.feeds_meta.get(item.data(Qt.ItemDataRole.UserRole), {}).get("preferred_media", "ask")
            for label, value in ((_("Ask Each Time"), "ask"), (_("Prefer Video"), "video"), (_("Prefer Audio"), "audio")):
                action = QAction(label, media_menu)
                action.setCheckable(True)
                action.setChecked(current_media == value)
                media_actions.addAction(action)
                media_menu.addAction(action)
                action.triggered.connect(lambda _checked=False, feed=item.data(Qt.ItemDataRole.UserRole), pref=value:
                                         self.feed_mgr.set_feed_preference(feed, "preferred_media", pref))

            download_folder_action = QAction(_("Set Show Download Folder…"), menu)
            download_folder_action.triggered.connect(lambda _checked=False, feed=item.data(Qt.ItemDataRole.UserRole):
                                                     self.set_feed_download_folder(feed))
            show_menu.addAction(download_folder_action)

            refresh_interval_action = QAction(_("Set Show Refresh Interval…"), menu)
            refresh_interval_action.triggered.connect(lambda _checked=False, feed=item.data(Qt.ItemDataRole.UserRole):
                                                     self.set_feed_refresh_interval(feed))
            show_menu.addAction(refresh_interval_action)

            show_menu.addSeparator()
            remove_action = QAction(_("Remove Feed"), menu)
            remove_action.triggered.connect(self.remove_feed)
            show_menu.addAction(remove_action)
            menu.addSeparator()

        subscriptions_menu = menu.addMenu(_("Subscriptions"))
        add_action = QAction(_("Add Feed"), menu)
        add_action.triggered.connect(self.add_feed)
        subscriptions_menu.addAction(add_action)

        discover_action = QAction(_("Discover Podcasts…"), menu)
        discover_action.triggered.connect(self.discover_podcasts)
        subscriptions_menu.addAction(discover_action)

        import_action = QAction(_("Import OPML…"), menu)
        import_action.triggered.connect(self.import_subscriptions)
        subscriptions_menu.addAction(import_action)
        export_action = QAction(_("Export OPML…"), menu)
        export_action.triggered.connect(self.export_subscriptions)
        subscriptions_menu.addAction(export_action)

        if self.feed_list.count() > 0:
            refresh_menu = menu.addMenu(_("Refresh"))

            refresh_all_action = QAction(_("Refresh All Feeds"), menu)
            refresh_all_action.triggered.connect(self.refresh_all_feeds)
            refresh_menu.addAction(refresh_all_action)

            self.daily_refresh_action = QAction(_("Refresh Feeds Daily"), menu)
            self.daily_refresh_action.setCheckable(True)
            self.daily_refresh_action.setChecked(self._scheduled_refresh_enabled)
            self.daily_refresh_action.toggled.connect(self.set_scheduled_refresh_enabled)
            refresh_menu.addAction(self.daily_refresh_action)
            self.pause_refresh_action = QAction(_("Pause Feed Refreshes"), menu)
            self.pause_refresh_action.setCheckable(True)
            self.pause_refresh_action.setChecked(self._refresh_paused)
            self.pause_refresh_action.toggled.connect(self.set_refresh_paused)
            refresh_menu.addAction(self.pause_refresh_action)
            interval_action = QAction(_("Set Refresh Interval…"), menu)
            interval_action.triggered.connect(self.configure_refresh_interval)
            refresh_menu.addAction(interval_action)

            library_menu = menu.addMenu(_("Library Settings"))
            retention_action = QAction(_("Set Episode and History Retention…"), menu)
            retention_action.triggered.connect(self.configure_retention)
            library_menu.addAction(retention_action)

            library_menu.addSeparator()
            clear_action = QAction(_("Clear All Feeds"), menu)
            clear_action.triggered.connect(self.clear_all_feeds)
            library_menu.addAction(clear_action)

        try:
            menu.exec(self.feed_list.viewport().mapToGlobal(pos))
        finally:
            menu.deleteLater()

    def set_scheduled_refresh_enabled(self, enabled):
        self._scheduled_refresh_enabled = bool(enabled)
        self._settings.set("podcast_daily_refresh_enabled", self._scheduled_refresh_enabled)
        if self._scheduled_refresh_enabled and not self._refresh_paused:
            self._refresh_timer.start()
            QTimer.singleShot(60_000, self._run_scheduled_refresh)
        else:
            self._refresh_timer.stop()

    def set_feed_group(self, feed_url):
        current = self.feed_mgr.feeds_meta.get(feed_url, {}).get("group", "")
        group, accepted = QInputDialog.getText(
            self, _("Set Show Group"), _("Group name (leave blank for no group):"), text=current
        )
        if not accepted:
            return
        self.feed_mgr.set_feed_preference(feed_url, "group", group.strip())
        self.load_feeds()

    def set_feed_download_folder(self, feed_url):
        current = self.feed_mgr.feeds_meta.get(feed_url, {}).get("download_dir", "")
        directory = QFileDialog.getExistingDirectory(
            self, _("Choose Show Download Folder"), current or ""
        )
        if directory:
            self.feed_mgr.set_feed_preference(feed_url, "download_dir", directory)

    def on_group_filter_changed(self, _index):
        if hasattr(self, "feed_mgr"):
            self.load_feeds()

    def configure_refresh_interval(self):
        hours, accepted = QInputDialog.getInt(
            self, _("Podcast Refresh Interval"), _("Refresh feeds every (hours):"),
            self._refresh_interval_hours, 1, 168
        )
        if not accepted:
            return
        self._refresh_interval_hours = hours
        self._settings.set("podcast_refresh_interval_hours", hours)
        for url in self.feed_mgr.get_feed_list():
            self._update_feed_status_tooltip(url)

    def configure_retention(self):
        days, accepted = QInputDialog.getInt(
            self, _("Podcast Retention"),
            _("Remove feed episodes and watch history older than this many days (0 disables cleanup):"),
            self._retention_days, 0, 3650
        )
        if not accepted:
            return
        self._retention_days = days
        self._settings.set("podcast_retention_days", days)
        self._apply_retention()

    def _apply_retention(self):
        if not self._retention_days:
            return
        self.feed_mgr.prune_cached_entries(self._retention_days)
        self.state_store.prune(self._retention_days)
        if self.current_view == "show":
            item = self.feed_list.currentItem()
            if item:
                self.load_feed_entries(item.data(Qt.ItemDataRole.UserRole))
        else:
            self.on_view_changed(self.view_selector.currentIndex())
        if self._scheduled_refresh_enabled and not self._refresh_paused:
            self._refresh_timer.start()

    def set_feed_refresh_interval(self, feed_url):
        current = self.feed_mgr.feeds_meta.get(feed_url, {}).get("refresh_interval_hours", "")
        try:
            current = int(current or 0)
        except (TypeError, ValueError):
            current = 0
        hours, accepted = QInputDialog.getInt(
            self, _("Show Refresh Interval"),
            _("Refresh this show every 0 (use library setting) to 168 hours:"),
            current, 0, 168
        )
        if accepted:
            self.feed_mgr.set_feed_preference(feed_url, "refresh_interval_hours", hours or "")
            self._update_feed_status_tooltip(feed_url)

    def _run_scheduled_refresh(self):
        if self._scheduled_refresh_enabled and not self._refresh_paused:
            self._apply_retention()
            due = self.feed_mgr.get_due_feeds(self._refresh_interval_hours)
            if due:
                self.refresh_all_feeds(force=False, urls=due)

    def set_refresh_paused(self, paused):
        self._refresh_paused = bool(paused)
        self._settings.set("podcast_refresh_paused", self._refresh_paused)
        if self._refresh_paused:
            self._refresh_timer.stop()
        elif self._scheduled_refresh_enabled:
            self._refresh_timer.start()
            QTimer.singleShot(60_000, self._run_scheduled_refresh)
        for url in self.feed_mgr.get_feed_list():
            self._update_feed_status_tooltip(url)

    def show_entry_context_menu(self, pos):
        item = self.entry_tree.itemAt(pos)
        if not item:
            return
        
        menu = QMenu(self)
        
        sort_menu = menu.addMenu(_("Sort By"))
        
        sort_title_asc = QAction(_("Title (Ascending A-Z)"), self)
        sort_title_asc.triggered.connect(lambda: self.sort_entries('title', False))
        sort_menu.addAction(sort_title_asc)
        
        sort_title_desc = QAction(_("Title (Descending Z-A)"), self)
        sort_title_desc.triggered.connect(lambda: self.sort_entries('title', True))
        sort_menu.addAction(sort_title_desc)
        
        sort_menu.addSeparator()
        
        sort_date_newest = QAction(_("Date (Newest First)"), self)
        sort_date_newest.triggered.connect(lambda: self.sort_entries('published_parsed', True))
        sort_menu.addAction(sort_date_newest)
        
        sort_date_oldest = QAction(_("Date (Oldest First)"), self)
        sort_date_oldest.triggered.connect(lambda: self.sort_entries('published_parsed', False))
        sort_menu.addAction(sort_date_oldest)
        
        menu.addSeparator()
        
        copy_menu = menu.addMenu(_("Copy"))
        
        copy_title = QAction(_("Title"), self)
        copy_title.triggered.connect(lambda: self.copy_entry_field(item, 'title'))
        copy_menu.addAction(copy_title)
        
        copy_link = QAction(_("Page Link"), self)
        copy_link.triggered.connect(lambda: self.copy_entry_field(item, 'link'))
        copy_menu.addAction(copy_link)
        
        copy_media = QAction(_("Direct Media Link"), self)
        copy_media.triggered.connect(lambda: self.copy_direct_media_link(item))
        copy_menu.addAction(copy_media)
        
        menu.addSeparator()

        play_entry_action = QAction(_("Play Entry"), self)
        play_entry_action.triggered.connect(lambda: self.play_entry(item))
        menu.addAction(play_entry_action)

        queue_entry_action = QAction(_("Add to Up Next"), self)
        queue_entry_action.triggered.connect(lambda: self.queue_entry(item))
        menu.addAction(queue_entry_action)

        entry = item.data(0, Qt.ItemDataRole.UserRole)
        episode_id = self._episode_id(entry)
        state = self.state_store.get(episode_id)
        downloaded_path = self._downloaded_episode_paths().get(episode_id)
        if downloaded_path:
            open_download_action = QAction(_("Play Downloaded Copy"), self)
            open_download_action.triggered.connect(
                lambda _checked=False, path=downloaded_path, data=entry:
                    self.open_download_requested.emit(path, self._episode_payload(data))
            )
            menu.addAction(open_download_action)
            menu.addSeparator()
        mark_label = _("Mark as Unplayed") if state.get("played") else _("Mark as Played")
        mark_action = QAction(mark_label, self)
        mark_action.triggered.connect(lambda: self._toggle_played(item))
        menu.addAction(mark_action)
        if float(state.get("position") or 0) > 0:
            restart_action = QAction(_("Play from Beginning"), self)
            restart_action.triggered.connect(lambda: self.play_entry(item, from_beginning=True))
            menu.addAction(restart_action)

        download_entry_action = QAction(_("Download Episode"), self)
        download_entry_action.triggered.connect(lambda: self.download_entry(item))
        menu.addAction(download_entry_action)

        full_entry_action = QAction(_("View Full Entry Dump"), self)
        full_entry_action.triggered.connect(lambda: self.show_full_entry(item))
        menu.addAction(full_entry_action)
        
        open_link_action = QAction(_("Open Link in Browser"), self)
        open_link_action.triggered.connect(lambda: self.open_entry_link(item))
        menu.addAction(open_link_action)
        
        menu.exec(self.entry_tree.viewport().mapToGlobal(pos))

    def add_feed(self):
        url, ok = QInputDialog.getText(self, _("Add Feed"), _("Enter feed URL:"))
        if not ok or not url:
            return

        if not self.validate_url(url):
            QMessageBox.warning(self, _("Invalid URL"), _("Please enter a valid HTTP/HTTPS URL"))
            return

        if self.feed_mgr.find_duplicate_feed(url) is not None:
            QMessageBox.warning(self, _("Duplicate"), _("Feed already exists"))
            return

        self._last_feed_job_error = None

        def finished(success):
            if success:
                QMessageBox.information(self, _("Success"), _("Feed added successfully"))
                self.load_feeds()
            else:
                QMessageBox.critical(
                    self,
                    _("Invalid Feed"),
                    _("Feed validation failed:\n{error}").format(
                        error=self._last_feed_job_error or _("Unknown error")
                    ),
                )

        self._run_feed_job("validate_and_add", (url,), progress_text=_("Validating feed..."), on_finished=finished)

    def discover_podcasts(self):
        term, accepted = QInputDialog.getText(
            self, _("Discover Podcasts"), _("Search the podcast directory:")
        )
        if not accepted or not term.strip():
            return
        if self._directory_job is not None and self._directory_job.isRunning():
            QMessageBox.information(self, _("Busy"), _("A podcast directory search is already running."))
            return
        job = PodcastDirectoryJob(term.strip(), self)
        self._directory_job = job
        job.results_ready.connect(self._show_directory_results)
        job.failed.connect(lambda error: QMessageBox.warning(
            self, _("Directory Search Failed"), error
        ))
        job.finished.connect(lambda: setattr(self, "_directory_job", None))
        job.start()

    def _show_directory_results(self, results):
        results = [item for item in results if self.feed_mgr.find_duplicate_feed(item["url"]) is None]
        if not results:
            QMessageBox.information(self, _("No New Shows"), _("No new podcast subscriptions were found."))
            return
        labels = [f"{item['title']} — {item['artist']}" if item["artist"] else item["title"] for item in results]
        selected, accepted = QInputDialog.getItem(
            self, _("Choose a Podcast"), _("Select a show to subscribe to:"), labels, 0, False
        )
        if not accepted:
            return
        item = results[labels.index(selected)]
        self._last_feed_job_error = None

        def finished(success):
            if success:
                self.load_feeds()
                QMessageBox.information(self, _("Success"), _("Podcast subscription added."))
            else:
                QMessageBox.warning(
                    self, _("Subscription Failed"),
                    self._last_feed_job_error or _("The selected directory feed could not be validated."),
                )

        self._run_feed_job(
            "validate_and_add", (item["url"], item["title"]),
            progress_text=_("Validating selected podcast feed..."), on_finished=finished,
        )

    def import_subscriptions(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self, _("Import Podcast Subscriptions"), "", _("OPML files (*.opml *.xml)")
        )
        if not path:
            return
        try:
            subscriptions = import_opml(path)
            added = [item["url"] for item in subscriptions
                     if self.validate_url(item["url"])
                     and self.feed_mgr.add_feed(item["url"], item.get("title"))]
            if added:
                self.load_feeds()
                self._last_feed_job_error = None
                self._run_feed_job(
                    "refresh_all", tuple(added), progress_text=_("Importing podcast feeds..."),
                    maximum=len(added), on_finished=lambda _success: self.load_feeds()
                )
            else:
                QMessageBox.information(self, _("Import Complete"), _("No new valid subscriptions were found."))
        except (ET.ParseError, OSError, ValueError) as exc:
            QMessageBox.warning(self, _("OPML Import Failed"), str(exc))

    def export_subscriptions(self):
        path, _selected_filter = QFileDialog.getSaveFileName(
            self, _("Export Podcast Subscriptions"), "podcasts.opml", _("OPML files (*.opml)")
        )
        if not path:
            return
        subscriptions = []
        for url in self.feed_mgr.get_feed_list():
            subscriptions.append({"url": url, "title": self._feed_title(url) or url})
        try:
            export_opml(path, subscriptions)
        except OSError as exc:
            QMessageBox.warning(self, _("OPML Export Failed"), str(exc))

    def remove_feed(self):
        item = self.feed_list.currentItem()
        if not item:
            return
        
        url = item.data(Qt.ItemDataRole.UserRole)
        reply = QMessageBox.question(
            self,
            _("Confirm Removal"),
            _("Remove feed:\n{url}?").format(url=url),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.feed_mgr.remove_feed(url)
            self.load_feeds()

    def refresh_current_feed(self):
        if self._refresh_paused:
            QMessageBox.information(self, _("Feed Refresh Paused"), _("Resume feed refreshes before fetching updates."))
            return
        item = self.feed_list.currentItem()
        if not item:
            return

        url = item.data(Qt.ItemDataRole.UserRole)
        self._last_feed_job_error = None

        def finished(success):
            if success:
                QMessageBox.information(self, _("Success"), _("Feed refreshed successfully"))
                self.load_feed_entries(url)
            else:
                QMessageBox.warning(
                    self, _("Error"),
                    self._last_feed_job_error or _("Failed to refresh feed"),
                )

        self._run_feed_job("refresh_one", (url,), progress_text=_("Refreshing feed..."), on_finished=finished)

    def refresh_all_feeds(self, *, force=True, urls=None):
        if self._refresh_paused:
            QMessageBox.information(self, _("Feed Refresh Paused"), _("Resume feed refreshes before fetching updates."))
            return
        feeds = self.feed_mgr.get_feed_list()
        if not feeds:
            return

        def finished(success):
            if self.current_view != "show":
                self.on_view_changed(self.view_selector.currentIndex())
            elif self.current_feed_url:
                self.load_feed_entries(self.current_feed_url)

        targets = list(urls) if urls is not None else feeds
        if not targets:
            return
        self._run_feed_job(
            "refresh_all", targets,
            progress_text=_("Refreshing feeds..."), maximum=len(targets), on_finished=finished,
            force=force,
        )

    def update_feed_url(self):
        item = self.feed_list.currentItem()
        if not item:
            return

        old_url = item.data(Qt.ItemDataRole.UserRole)
        new_url, ok = QInputDialog.getText(self, _("Update Feed URL"), _("Enter new URL:"), text=old_url)

        if not ok or not new_url or new_url == old_url:
            return

        if not self.validate_url(new_url):
            QMessageBox.warning(self, _("Invalid URL"), _("Please enter a valid HTTP/HTTPS URL"))
            return

        duplicate = self.feed_mgr.find_duplicate_feed(new_url)
        if duplicate is not None and duplicate != old_url:
            QMessageBox.warning(self, _("Duplicate"), _("That feed URL is already subscribed."))
            return

        self._last_feed_job_error = None

        def finished(success):
            if success:
                QMessageBox.information(self, _("Success"), _("Feed URL updated successfully"))
                self.load_feeds()
            else:
                QMessageBox.critical(
                    self,
                    _("Invalid Feed"),
                    _("Feed validation failed:\n{error}").format(
                        error=self._last_feed_job_error or _("Unknown error")
                    ),
                )

        self._run_feed_job(
            "update_url", (old_url, new_url),
            progress_text=_("Validating new feed URL..."), on_finished=finished,
        )

    def clear_all_feeds(self):
        reply = QMessageBox.question(
            self,
            _("Confirm Clear All"),
            _("Delete all feeds and cache?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.feed_mgr.delete_all_feeds()
            self.current_feed_url = None
            self.load_feeds()

    def load_feeds(self):
        selected_group = self.group_filter.currentData() if hasattr(self, "group_filter") else ""
        previous_group = selected_group
        if hasattr(self, "group_filter"):
            self.group_filter.blockSignals(True)
            self.group_filter.clear()
            self.group_filter.addItem(_("All Shows"), "")
            for group in self.feed_mgr.get_feed_groups():
                self.group_filter.addItem(group, group)
            group_index = self.group_filter.findData(previous_group)
            self.group_filter.setCurrentIndex(max(0, group_index))
            self.group_filter.blockSignals(False)
            selected_group = self.group_filter.currentData()
        self.feed_list.clear()
        feeds = self.feed_mgr.get_feed_list()
        
        for url in feeds:
            if selected_group and self.feed_mgr.feeds_meta.get(url, {}).get("group", "") != selected_group:
                continue
            data = self.feed_mgr.get_feed_data(url)
            if data and hasattr(data, 'feed'):
                title = getattr(data.feed, 'title', None) or self._feed_title(url) or url
            else:
                title = self._feed_title(url) or url
            
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, url)
            self.feed_list.addItem(item)
            self._update_feed_status_tooltip(url)
        
        self.entry_tree.clear()
        self.all_entries = []
        self.filtered_entries = []
        self.detail_text.clear()
        
        if self.feed_list.count() > 0:
            self.feed_list.setCurrentRow(0)
        if self.current_view != "show":
            self.on_view_changed(self.view_selector.currentIndex())

    def on_feed_changed(self, current, previous):
        if not current or self.current_view != "show":
            return
        
        url = current.data(Qt.ItemDataRole.UserRole)
        self.current_feed_url = url
        self.load_feed_entries(url)

    def on_view_changed(self, _index):
        view = self.view_selector.currentData()
        if view == "show":
            self.current_view = "show"
            self.feed_list.setEnabled(True)
            item = self.feed_list.currentItem()
            if item:
                self.on_feed_changed(item, None)
            else:
                self.current_feed_url = None
                self.all_entries = self.filtered_entries = []
                self.update_entry_tree()
            return

        self.current_view = view
        self.current_feed_url = None
        self.feed_list.setEnabled(False)
        self.all_entries = self.feed_mgr.get_all_entries()
        self.perform_search()

    def load_feed_entries(self, url):
        data = self.feed_mgr.get_feed_data(url)

        if data and hasattr(data, 'entries') and data.entries:
            self.all_entries = list(data.entries)
            self.perform_search()
            return

        # Nothing cached yet -- fetch it on a background thread instead of
        # blocking the GUI thread on feedparser.parse().
        self.all_entries = []
        self.filtered_entries = []
        self.update_entry_tree()
        self.detail_text.setPlainText(_("Loading entries..."))

        if self._refresh_paused:
            self.detail_text.setPlainText(_("No cached episodes are available while feed refresh is paused."))
            return

        def finished(success):
            if self.current_feed_url != url:
                return  # a different feed got selected while this was loading
            fresh = self.feed_mgr.get_feed_data(url)
            if fresh and hasattr(fresh, 'entries') and fresh.entries:
                self.all_entries = list(fresh.entries)
                self.perform_search()
            else:
                self.detail_text.setPlainText(_("No entries found for this feed."))

        self._run_feed_job("refresh_one", (url,), progress_text=_("Fetching feed..."), on_finished=finished)

    def perform_search(self):
        self._downloaded_episode_paths(refresh=True)
        group = self.group_filter.currentData() if hasattr(self, "group_filter") else ""
        entries = self.all_entries
        if group:
            entries = [
                entry for entry in entries
                if self.feed_mgr.feeds_meta.get(self._entry_feed_url(entry), {}).get("group", "") == group
            ]
        query = self.search_box.text().strip()
        if not query:
            self.filtered_entries = entries[:]
        else:
            self.filtered_entries = self.feed_mgr.search_entries(
                query, 
                fields=['title', 'summary', 'description', 'author'],
                entries=entries
            )
            query_lower = query.casefold()
            matching_shows = {
                url for url in self.feed_mgr.feeds_meta
                if query_lower in self._feed_title(url).casefold()
            }
            known = {self._episode_id(entry) for entry in self.filtered_entries}
            self.filtered_entries.extend(
                entry for entry in entries
                if self._entry_feed_url(entry) in matching_shows
                and self._episode_id(entry) not in known
            )
        selected_status = self.status_filter.currentData()
        filtered = []
        for entry in self.filtered_entries:
            state = self.state_store.get(self._episode_id(entry))
            in_progress = not state.get("played") and bool(state.get("position"))
            status = "played" if state.get("played") else "progress" if in_progress else "new"
            if self.current_view == "continue" and not in_progress:
                continue
            downloaded = bool(self._downloaded_episode_paths().get(self._episode_id(entry)))
            if selected_status == "downloaded" and not downloaded:
                continue
            if selected_status not in ("all", "downloaded") and selected_status != status:
                continue
            filtered.append(entry)
        self.filtered_entries = filtered
        self.sort_entries(self.sort_key, self.sort_reverse)

    def clear_search(self):
        self.search_box.clear()
        self.perform_search()

    def sort_entries(self, key='published_parsed', reverse=True):
        self.sort_key = key
        self.sort_reverse = reverse
        self.filtered_entries = self.feed_mgr.sort_entries(
            self.filtered_entries, 
            key=key, 
            reverse=reverse
        )
        self.update_entry_tree()

    def get_entry_value(self, entry, field):
        val = None
        if isinstance(entry, dict):
            val = entry.get(field)
        elif hasattr(entry, field):
            val = getattr(entry, field, None)
        
        if val is None and hasattr(entry, 'keys') and callable(entry.keys):
            try:
                val = entry[field]
            except:
                pass
        
        return val

    def format_date(self, entry):
        date_val = self.get_entry_value(entry, 'published')
        if not date_val:
            date_val = self.get_entry_value(entry, 'updated')
        
        parsed = self.get_entry_value(entry, 'published_parsed')
        if not parsed:
            parsed = self.get_entry_value(entry, 'updated_parsed')
        
        if parsed:
            try:
                dt = datetime.fromtimestamp(mktime(parsed))
                return dt.strftime("%Y-%m-%d %H:%M")
            except:
                pass
        return str(date_val) if date_val else _("N/A")

    def update_entry_tree(self):
        self.entry_tree.clear()
        
        for entry in self.filtered_entries:
            title = self.get_entry_value(entry, 'title') or _("Untitled")
            published = self.format_date(entry)
            link = self.get_entry_value(entry, 'link') or ""
            episode_id = self._episode_id(entry)
            state = self.state_store.get(episode_id)
            status = self._episode_status(state)
            
            title_display = title[:100] + "..." if len(title) > 100 else title
            link_display = link[:50] + "..." if len(link) > 50 else link
            
            item = QTreeWidgetItem([title_display, published, self._feed_title(self._entry_feed_url(entry)), status, "", link_display])
            item.setData(0, Qt.ItemDataRole.UserRole, entry)
            self._update_item_status(item, entry, status)
            
            self.entry_tree.addTopLevelItem(item)
        
        if self.entry_tree.topLevelItemCount() > 0:
            item = self.entry_tree.topLevelItem(0)
            if item:
                self.entry_tree.setCurrentItem(item)
        else:
            self.detail_text.setPlainText(_("No entries match your search."))

    def on_entry_changed(self, current, previous):
        if not current:
            return
        
        entry = current.data(0, Qt.ItemDataRole.UserRole)
        if entry:
            self.display_entry_detail(entry)

    def display_entry_detail(self, entry):
        palette = self.detail_text.palette()
        heading_color = palette.text().color().name()
        rule_color = border_color()

        html_parts = []
        html_parts.append("<div style='padding: 10px; line-height: 1.6;'>")

        title = self.get_entry_value(entry, "title") or _("Untitled")
        feed_url = self._entry_feed_url(entry)
        show_title = self._feed_title(feed_url)
        published = self.format_date(entry)
        media = self._media_candidates(entry)
        media_types = sorted({
            _("Video") if is_video else _("Audio") if mime.startswith("audio/") else _("Media")
            for _url, mime, is_video in media
        })
        details = [show_title] if show_title else []
        if published and published != _("N/A"):
            details.append(published)
        duration = self._episode_duration_text(entry)
        if duration:
            details.append(_("Duration: {duration}").format(duration=duration))
        details.extend(media_types)
        html_parts.append(f"<h2>{html.escape(str(title))}</h2>")
        if details:
            html_parts.append(f"<p><em>{html.escape(' · '.join(details))}</em></p>")

        image = self.get_entry_value(entry, "image") or self.get_entry_value(entry, "thumbnail")
        if not image and feed_url:
            feed_data = self.feed_mgr.get_feed_data(feed_url)
            feed_meta = getattr(feed_data, "feed", {}) if feed_data else {}
            image = feed_meta.get("image") or feed_meta.get("logo")
        if isinstance(image, dict):
            image = image.get("href") or image.get("url")
        if not image:
            for item in self.get_entry_value(entry, "media_thumbnail") or []:
                if isinstance(item, dict) and item.get("url"):
                    image = item["url"]
                    break
        if isinstance(image, str) and image.lower().startswith(("https://", "http://")):
            html_parts.append(
                f"<p><img src='{html.escape(image, quote=True)}' alt='{html.escape(str(title), quote=True)}' "
                "style='max-width: 100%; max-height: 220px;'></p>"
            )

        for field in self.LONG_TEXT_FIELDS:
            val = self.get_entry_value(entry, field)
            if val:
                field_title = field.replace('_', ' ').title()
                html_parts.append(f"<h3 style='color: {heading_color}; border-bottom: 1px solid {rule_color}; margin-top: 15px;'>{field_title}</h3>")
                
                content_html = ""
                if isinstance(val, list) and val:
                    for item in val:
                        if isinstance(item, dict) and 'value' in item:
                            content_html += item['value']
                        else:
                            content_html += str(item)
                elif isinstance(val, dict) and 'value' in val:
                    content_html = val['value']
                elif isinstance(val, str):
                    content_html = val
                
                allowed_tags = [
                    'p', 'br', 'strong', 'em', 'u', 'a', 'ul', 'ol', 'li',
                    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'code',
                    'pre', 'div', 'span', 'img', 'table', 'thead', 'tbody',
                    'tr', 'th', 'td', 'hr'
                ]
                allowed_attrs = {
                    '*': ['class', 'id', 'style'],
                    'a': ['href', 'title', 'target'],
                    'img': ['src', 'alt', 'title', 'width', 'height']
                }
                sanitized = bleach.clean(
                    content_html,
                    tags=allowed_tags,
                    attributes=allowed_attrs,
                    strip=True
                )
                html_parts.append(f"<div style='margin-left: 10px;'>{sanitized}</div>")
        
        html_parts.append("</div>")
        
        if len(html_parts) > 2:
            self.detail_text.setHtml(''.join(html_parts))
        else:
            self.detail_text.setHtml(_("<p><em>No summary or description available.</em></p>"))

    def _episode_duration_text(self, entry):
        value = self.get_entry_value(entry, "itunes_duration") or self.get_entry_value(entry, "duration")
        if isinstance(value, dict):
            value = value.get("value")
        if not value:
            return ""
        try:
            seconds = int(float(value))
        except (TypeError, ValueError, OverflowError):
            parts = str(value).strip().split(":")
            if not 1 <= len(parts) <= 3 or not all(part.isdigit() for part in parts):
                return ""
            seconds = 0
            for part in parts:
                seconds = seconds * 60 + int(part)
        if seconds < 0:
            return ""
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"

    def show_full_entry(self, item):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if entry:
            dialog = EntryDetailDialog(entry, self)
            dialog.exec()

    def open_entry_link(self, item):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if entry:
            link = self.get_entry_value(entry, 'link')
            if link:
                QDesktopServices.openUrl(QUrl(link))

    def copy_direct_media_link(self, item):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not entry:
            return
        
        media_url = self.feed_mgr.get_direct_media_url(entry)
        if media_url:
            clipboard = QApplication.clipboard()
            clipboard.setText(media_url)
            QMessageBox.information(
                self,
                _("Copied"),
                _("Direct media link copied to clipboard:\n{media_url}").format(
                    media_url=media_url
                ),
            )
        else:
            QMessageBox.warning(self, _("Not Found"), _("No direct media link found for this entry."))

    @staticmethod
    def _media_candidates(entry):
        get = entry.get if hasattr(entry, "get") else lambda name, default=None: getattr(entry, name, default)
        candidates = []
        for source, url_field in ((get("enclosures", []), "href"),
                                  (get("media_content", []), "url"),
                                  (get("links", []), "href")):
            for item in source or []:
                if not isinstance(item, dict):
                    continue
                if item.get("rel") not in (None, "enclosure") and url_field == "href":
                    continue
                url = item.get(url_field)
                if not url or not str(url).lower().startswith(("http://", "https://")):
                    continue
                mime = str(item.get("type") or "").lower()
                if any(existing[0] == url for existing in candidates):
                    continue
                is_video = (
                    mime.startswith("video/")
                    or mime in {
                        "application/vnd.apple.mpegurl", "application/x-mpegurl",
                        "application/dash+xml",
                    }
                    or str(url).lower().split("?", 1)[0].endswith(
                        (".mp4", ".m4v", ".webm", ".m3u8", ".mpd", ".mov", ".mkv")
                    )
                )
                candidates.append((url, mime, is_video))
        candidates.sort(key=lambda candidate: (not candidate[2], not candidate[1], candidate[0]))
        return candidates

    def _select_media_url(self, entry):
        candidates = self._media_candidates(entry)
        if not candidates:
            return self.feed_mgr.get_direct_media_url(entry)
        if len(candidates) == 1:
            return candidates[0][0]
        preference = self.feed_mgr.feeds_meta.get(self._entry_feed_url(entry), {}).get("preferred_media", "ask")
        if preference == "video":
            preferred = [candidate for candidate in candidates if candidate[2]]
        elif preference == "audio":
            preferred = [candidate for candidate in candidates if self._candidate_is_audio(candidate)]
        else:
            preferred = []
        if preferred:
            return preferred[0][0]
        title = self.get_entry_value(entry, "title") or _("Podcast episode")
        labels = [
            f"{_('Video') if is_video else _('Audio') if mime.startswith('audio/') else _('Media')}"
            f"{f' · {mime}' if mime else ''} · {url}"
            for url, mime, is_video in candidates
        ]
        selected, accepted = QInputDialog.getItem(
            self, _("Choose Episode Format"),
            _("Choose a media format for {title}:").format(title=title), labels, 0, False
        )
        if not accepted:
            return None
        return candidates[labels.index(selected)][0]

    @staticmethod
    def _candidate_is_audio(candidate):
        url, mime, is_video = candidate
        if is_video:
            return False
        if mime.startswith("audio/"):
            return True
        extension = os.path.splitext(url.split("?", 1)[0])[1].lower().lstrip(".")
        return extension in {"mp3", "m4a", "m4b", "aac", "ogg", "opus", "wav", "flac", "mp2"}
    
    def _episode_id(self, entry):
        media_url = self.feed_mgr.get_direct_media_url(entry) if entry else ""
        return episode_key(self._entry_feed_url(entry), entry or {}, media_url)

    def _entry_feed_url(self, entry):
        source = self.get_entry_value(entry, "_source_feed_url") if entry else None
        return source or self.current_feed_url or ""

    def _feed_title(self, feed_url):
        data = self.feed_mgr.get_feed_data(feed_url) if feed_url else None
        return (getattr(getattr(data, "feed", None), "title", "") if data else "") or \
            self.feed_mgr.feeds_meta.get(feed_url, {}).get("title", "")

    @staticmethod
    def _episode_status(state):
        if state.get("played"):
            return _("Played")
        try:
            position = max(0.0, float(state.get("position") or 0))
            duration = max(0.0, float(state.get("duration") or 0))
        except (TypeError, ValueError, OverflowError):
            position = duration = 0.0
        if position > 0:
            if duration > 0:
                return _("In Progress ({percent}%)").format(percent=min(99, round(position * 100 / duration)))
            return _("In Progress")
        return _("New")

    def _downloaded_episode_paths(self, refresh=False):
        if not refresh:
            return self._downloaded_paths
        if not self.downloader:
            self._downloaded_paths = {}
            return self._downloaded_paths
        paths = {}
        for item in self.downloader.get_all_downloads().get("completed", []):
            metadata = getattr(item, "metadata", {}) or {}
            key = metadata.get("podcast_episode_id")
            path = getattr(item, "filepath", None)
            if key and path and os.path.isfile(path):
                paths[key] = str(path)
        self._downloaded_paths = paths
        return paths

    def on_download_finished(self, _item=None):
        """Refresh completed-download badges after the shared downloader changes."""
        self._downloaded_episode_paths(refresh=True)
        self.perform_search()

    def _update_item_status(self, item, entry, status=None):
        if status is None:
            status = self._episode_status(self.state_store.get(self._episode_id(entry)))
        item.setText(3, status)
        episode_id = self._episode_id(entry)
        local_path = self._downloaded_episode_paths().get(episode_id)
        item.setText(4, _("Downloaded") if local_path else "")
        title = self.get_entry_value(entry, "title") or _("Untitled")
        desc = _("Entry: {title}, Published: {published}, Link: {link}").format(
            title=title,
            published=self.format_date(entry),
            link=self.get_entry_value(entry, "link") or "",
        )
        if status:
            desc += _(", Watch status: {status}").format(status=status)
        if local_path:
            desc += _(", downloaded")
            item.setData(0, Qt.ItemDataRole.UserRole + 1, local_path)
        else:
            item.setData(0, Qt.ItemDataRole.UserRole + 1, None)
        item.setData(0, Qt.ItemDataRole.AccessibleDescriptionRole, desc)

    def refresh_episode_status(self, episode_id):
        for index in range(self.entry_tree.topLevelItemCount()):
            item = self.entry_tree.topLevelItem(index)
            entry = item.data(0, Qt.ItemDataRole.UserRole)
            if entry and self._episode_id(entry) == episode_id:
                self._update_item_status(item, entry)
                break
        state = self.state_store.get(episode_id)
        selected = self.status_filter.currentData()
        status = "played" if state.get("played") else "progress" if state.get("position") else "new"
        downloaded = bool(self._downloaded_episode_paths().get(episode_id))
        if self.current_view == "continue" and (state.get("played") or not state.get("position")):
            self.perform_search()
        elif selected == "downloaded" and not downloaded or selected not in ("all", "downloaded") and selected != status:
            self.perform_search()

    def _toggle_played(self, item):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not entry:
            return
        episode_id = self._episode_id(entry)
        feed_url = self._entry_feed_url(entry)
        title = self.get_entry_value(entry, "title") or _("Untitled")
        played = not self.state_store.get(episode_id).get("played", False)
        self.state_store.mark_played(episode_id, feed_url, title, played)
        if self.current_view == "continue" and played:
            self.on_view_changed(self.view_selector.currentIndex())
        else:
            self.refresh_episode_status(episode_id)

    def play_entry(self, item, from_beginning=False):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not entry:
            return
        
        self._downloaded_episode_paths(refresh=True)
        media_url = self._downloaded_episode_paths().get(self._episode_id(entry)) or self._select_media_url(entry)
        if media_url is None:
            return
        if media_url:
            payload = self._episode_payload(entry, from_beginning)
            self.play_requested.emit(media_url, payload)
        else:
            QMessageBox.warning(self, _("No Media"), _("No direct media link found for this entry."))

    def queue_entry(self, item):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not entry:
            return
        self._downloaded_episode_paths(refresh=True)
        media_url = self._downloaded_episode_paths().get(self._episode_id(entry)) or self._select_media_url(entry)
        if media_url is None:
            return
        if not media_url:
            QMessageBox.warning(self, _("No Media"), _("No direct media link found for this entry."))
            return
        payload = self._episode_payload(entry)
        self.queue_requested.emit(media_url, payload)

    def _episode_payload(self, entry, from_beginning=False):
        episode_id = self._episode_id(entry)
        state = self.state_store.get(episode_id)
        feed_url = self._entry_feed_url(entry)
        title = self.get_entry_value(entry, "title") or _("Untitled")
        reset = from_beginning or state.get("played")
        return {
            "episode_id": episode_id,
            "feed_url": feed_url,
            "show_title": self._feed_title(feed_url),
            "title": title,
            "resume_position": 0.0 if reset else float(state.get("position") or 0),
            "from_beginning": bool(reset),
        }

    def download_entry(self, item):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not entry:
            return
        feed_url = self._entry_feed_url(entry)
        if feed_url:
            self.episode_download_requested.emit(feed_url, entry)

    def copy_entry_field(self, item, field):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not entry:
            return
        
        value = self.get_entry_value(entry, field)
        if value:
            if isinstance(value, list) and value:
                value = value[0].get('name', str(value[0])) if isinstance(value[0], dict) else str(value[0])
            QApplication.clipboard().setText(str(value))
