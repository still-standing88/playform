import os
import json
import hashlib
import shutil
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit
from datetime import datetime, timezone
import feedparser

from time import mktime

_PARSED_TIME_SUFFIX = "_parsed"
FEED_REQUEST_TIMEOUT_SECONDS = 15
FEED_MAX_RESPONSE_BYTES = 10 * 1024 * 1024
FEED_RETRY_COUNT = 2


def _feed_to_jsonable(obj):
    """Recursively converts a feedparser.parse() result into plain
    dict/list/str/int/float/bool/None so it can go through json.dump
    without a custom encoder for the two leaf types feedparser actually
    produces that json doesn't know natively: time.struct_time (every
    *_parsed field) and, occasionally, an Exception instance
    (bozo_exception)."""
    if isinstance(obj, dict):
        return {k: _feed_to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_feed_to_jsonable(v) for v in obj]
    if isinstance(obj, time.struct_time):
        return list(obj)
    if isinstance(obj, BaseException):
        return str(obj)
    return obj


def _jsonable_to_feed(obj, key=None):
    """Reverses _feed_to_jsonable: rewraps plain dicts back into
    feedparser.FeedParserDict so every caller's getattr/hasattr-style
    attribute access (search_entries, sort_entries, get_entry_preview, ...)
    keeps working exactly as it did against the pickled object, and
    reconstructs time.struct_time for *_parsed fields so time.mktime()-style
    consumers keep working too."""
    if isinstance(obj, dict):
        return feedparser.FeedParserDict({k: _jsonable_to_feed(v, key=k) for k, v in obj.items()})
    if isinstance(obj, list):
        if (
            key
            and key.endswith(_PARSED_TIME_SUFFIX)
            and len(obj) == 9
            and all(isinstance(x, (int, float)) for x in obj)
        ):
            try:
                return time.struct_time(tuple(obj))
            except (TypeError, ValueError):
                pass
        return [_jsonable_to_feed(v, key=key) for v in obj]
    return obj


def normalize_feed_url(url):
    """Normalize host casing, default ports, and fragments for deduplication."""
    try:
        parsed = urlsplit(str(url).strip())
        scheme = parsed.scheme.lower()
        hostname = (parsed.hostname or "").lower()
        port = parsed.port
        netloc = hostname if port is None or (scheme, port) in (("http", 80), ("https", 443)) else f"{hostname}:{port}"
        if parsed.username or parsed.password:
            return str(url).strip()
        return urlunsplit((scheme, netloc, parsed.path or "/", parsed.query, ""))
    except (TypeError, ValueError):
        return str(url).strip()


class FeedManager:
    def __init__(self, cache_dir='./cache', user_agent='FeedManager/1.0'):
        self.cache_dir = cache_dir
        self.user_agent = user_agent
        self.feeds_meta = {}
        self.feed_data_cache = {}
        self._init_cache()

    def _init_cache(self):
        if not os.path.exists(self.cache_dir):
            os.makedirs(self.cache_dir)
        self._load_meta()

    def _get_hash(self, url):
        return hashlib.md5(url.encode('utf-8')).hexdigest()

    def _get_cache_path(self, url):
        return os.path.join(self.cache_dir, f"{self._get_hash(url)}.json")

    def _meta_path(self):
        return os.path.join(self.cache_dir, 'feeds.json')

    def _save_meta(self):
        with open(self._meta_path(), 'w') as f:
            json.dump(self.feeds_meta, f)

    def _load_meta(self):
        path = self._meta_path()
        if os.path.exists(path):
            with open(path, 'r') as f:
                self.feeds_meta = json.load(f)
        else:
            self.feeds_meta = {}

    def _save_feed_data(self, url, data):
        with open(self._get_cache_path(url), 'w', encoding='utf-8') as f:
            json.dump(_feed_to_jsonable(data), f)

    def _load_feed_data(self, url):
        if url in self.feed_data_cache:
            return self.feed_data_cache[url]

        path = self._get_cache_path(url)
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    raw = json.load(f)
                    data = _jsonable_to_feed(raw)
                    self.feed_data_cache[url] = data
                    return data
            except Exception:
                return None
        return None

    def add_feed(self, url, title=None):
        duplicate = self.find_duplicate_feed(url)
        if duplicate is None:
            self.feeds_meta[url] = {'etag': None, 'modified': None, 'title': title or ''}
            self._save_meta()
            return True
        if title and not self.feeds_meta[url].get('title'):
            self.feeds_meta[url]['title'] = title
            self._save_meta()
        return False

    def set_feed_preference(self, url, key, value):
        if url not in self.feeds_meta or key not in {
            "group", "preferred_media", "download_dir", "refresh_interval_hours"
        }:
            return False
        self.feeds_meta[url][key] = value or ""
        self._save_meta()
        return True

    def get_feed_groups(self):
        return sorted({str(meta.get("group", "")).strip() for meta in self.feeds_meta.values()
                       if str(meta.get("group", "")).strip()}, key=str.casefold)

    def find_duplicate_feed(self, url):
        normalized = normalize_feed_url(url)
        return next((existing for existing in self.feeds_meta
                     if normalize_feed_url(existing) == normalized), None)

    def get_due_feeds(self, default_interval_hours=24, now=None):
        """Return feeds whose per-show refresh interval has elapsed."""
        now = now or datetime.now(timezone.utc)
        due = []
        for url, meta in self.feeds_meta.items():
            try:
                interval = int(meta.get("refresh_interval_hours") or default_interval_hours)
                interval = max(1, min(168, interval))
                refreshed = meta.get("last_refresh")
                last = datetime.fromisoformat(refreshed) if refreshed else None
                if last is None or (now - last.astimezone(timezone.utc)).total_seconds() >= interval * 3600:
                    due.append(url)
            except (TypeError, ValueError, OverflowError):
                due.append(url)
        return due

    def remove_feed(self, url):
        if url in self.feeds_meta:
            del self.feeds_meta[url]
            self._save_meta()
            if url in self.feed_data_cache:
                del self.feed_data_cache[url]
            cache_path = self._get_cache_path(url)
            if os.path.exists(cache_path):
                os.remove(cache_path)
            return True
        return False

    def delete_all_feeds(self):
        self.feeds_meta = {}
        self.feed_data_cache = {}
        if os.path.exists(self.cache_dir):
            shutil.rmtree(self.cache_dir)
        self._init_cache()

    def update_feed_url(self, old_url, new_url):
        if old_url in self.feeds_meta:
            duplicate = self.find_duplicate_feed(new_url)
            if duplicate is not None and duplicate not in (old_url, new_url):
                return False
            meta = self.feeds_meta.pop(old_url)
            meta.update({'etag': None, 'modified': None})
            self.feeds_meta[new_url] = meta
            
            if old_url in self.feed_data_cache:
                del self.feed_data_cache[old_url]
            
            old_cache = self._get_cache_path(old_url)
            if os.path.exists(old_cache):
                os.remove(old_cache)
            
            self._save_meta()
            return True
        return False

    def get_feed_list(self):
        return list(self.feeds_meta.keys())

    def refresh_feed(self, url, force=False):
        if url not in self.feeds_meta and not force:
             return None

        meta = self.feeds_meta.get(url, {'etag': None, 'modified': None})
        etag = None if force else meta.get('etag')
        modified = None if force else meta.get('modified')
        if isinstance(modified, (list, tuple)):
            try:
                mod_tuple = tuple(modified)
                modified = datetime.fromtimestamp(mktime(mod_tuple)).strftime('%a, %d %b %Y %H:%M:%S GMT')
            except Exception:
                modified = None

        parsed = self._fetch_feed(url, None if force else etag, None if force else modified)
        status = getattr(parsed, 'status', None)
        new_url = getattr(parsed, 'href', None) or url
        if status == 304:
            cached = self._load_feed_data(url)
            if cached is not None:
                self.feeds_meta[url]["last_refresh"] = datetime.now(timezone.utc).isoformat(timespec='seconds')
                self.feeds_meta[url]["last_error"] = ''
                self._save_meta()
                return cached
            parsed = self._fetch_feed(url, None, None)

        new_etag = getattr(parsed, 'etag', None)
        new_modified = getattr(parsed, 'modified', None)
        if not new_modified:
            new_modified_parsed = getattr(parsed, 'modified_parsed', None)
            if new_modified_parsed:
                try:
                    new_modified = datetime.fromtimestamp(mktime(tuple(new_modified_parsed))).strftime('%a, %d %b %Y %H:%M:%S GMT')
                except Exception:
                    new_modified = None

        previous_meta = self.feeds_meta.get(url, {})
        self.feeds_meta[url] = {
            **previous_meta,
            'etag': new_etag,
            'modified': new_modified,
            'title': previous_meta.get('title', ''),
            'last_refresh': previous_meta.get('last_refresh', ''),
            'last_error': previous_meta.get('last_error', ''),
        }
        if not parsed.get('bozo', 0):
            self.feeds_meta[url]['last_refresh'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
            self.feeds_meta[url]['last_error'] = ''
            redirect_duplicate = self.find_duplicate_feed(new_url) if new_url != url else None
            if redirect_duplicate is not None and redirect_duplicate != url:
                self.feeds_meta[url]['last_error'] = f"Feed redirects to existing subscription: {redirect_duplicate}"
                new_url = url
        else:
            exception = parsed.get('bozo_exception')
            self.feeds_meta[url]['last_error'] = str(exception or 'Feed could not be parsed')
        self._save_meta()
        if not parsed.get('bozo', 0):
            if new_url != url and url in self.feeds_meta:
                self.feeds_meta[new_url] = self.feeds_meta.pop(url)
                self.feed_data_cache.pop(url, None)
                old_cache = self._get_cache_path(url)
                if os.path.exists(old_cache):
                    os.remove(old_cache)
                url = new_url
                self._save_meta()
            self._save_feed_data(url, parsed)
            self.feed_data_cache[url] = parsed
        return parsed

    def _fetch_feed(self, url, etag=None, modified=None):
        headers = {"User-Agent": self.user_agent, "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml, */*"}
        if etag:
            headers["If-None-Match"] = etag
        if modified:
            headers["If-Modified-Since"] = modified
        request = urllib.request.Request(url, headers=headers)
        last_error = None
        for attempt in range(FEED_RETRY_COUNT + 1):
            try:
                try:
                    response = urllib.request.urlopen(request, timeout=FEED_REQUEST_TIMEOUT_SECONDS)
                except urllib.error.HTTPError as exc:
                    if exc.code == 304:
                        parsed = feedparser.parse(b"")
                        parsed.status = 304
                        parsed.href = url
                        parsed.etag = etag
                        parsed.modified = modified
                        return parsed
                    retryable = exc.code >= 500 or exc.code in (408, 425, 429)
                    if not retryable or attempt >= FEED_RETRY_COUNT:
                        raise
                    last_error = exc
                    time.sleep(0.25 * (attempt + 1))
                    continue
                with response:
                    body = response.read(FEED_MAX_RESPONSE_BYTES + 1)
                    if len(body) > FEED_MAX_RESPONSE_BYTES:
                        raise ValueError(
                            f"Podcast feed exceeds the {FEED_MAX_RESPONSE_BYTES // (1024 * 1024)} MB size limit"
                        )
                    parsed = feedparser.parse(body)
                    parsed.status = getattr(response, "status", 200)
                    parsed.href = response.geturl()
                    parsed.etag = response.headers.get("ETag")
                    parsed.modified = response.headers.get("Last-Modified")
                    return parsed
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"Could not fetch podcast feed: HTTP {exc.code} {exc.reason}") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt >= FEED_RETRY_COUNT:
                    break
                time.sleep(0.25 * (attempt + 1))
        raise RuntimeError(f"Could not fetch podcast feed after {FEED_RETRY_COUNT + 1} attempts: {last_error}") from last_error

    def refresh_all(self):
        results = {}
        for url in list(self.feeds_meta.keys()):
            results[url] = self.refresh_feed(url)
        return results

    def get_feed_data(self, url):
        return self._load_feed_data(url)

    def get_all_entries(self, *, max_entries_per_feed=None):
        all_entries = []
        for url in self.feeds_meta:
            data = self.get_feed_data(url)
            if data and 'entries' in data:
                entries = data.entries
                try:
                    cap = int(max_entries_per_feed or 0)
                except (TypeError, ValueError, OverflowError):
                    cap = 0
                if cap > 0:
                    entries = entries[:cap]
                for entry in entries:
                    entry['_source_feed_url'] = url
                    all_entries.append(entry)
        return all_entries

    def prune_cached_entries(self, older_than_days: int, *, now=None) -> int:
        """Drop dated feed entries older than the selected retention window."""
        try:
            days = int(older_than_days)
        except (TypeError, ValueError, OverflowError):
            return 0
        if days <= 0:
            return 0
        now = now or datetime.now(timezone.utc)
        cutoff = now.timestamp() - days * 86400
        removed = 0
        for url in list(self.feeds_meta):
            data = self.get_feed_data(url)
            if not data or not hasattr(data, "entries"):
                continue
            retained = []
            for entry in data.entries:
                get = entry.get if hasattr(entry, "get") else lambda key, default=None: getattr(entry, key, default)
                published = get("published_parsed") or get("updated_parsed")
                try:
                    timestamp = datetime.fromtimestamp(mktime(published), tz=timezone.utc).timestamp() if published else None
                except (TypeError, ValueError, OverflowError, OSError):
                    timestamp = None
                if timestamp is not None and timestamp < cutoff:
                    removed += 1
                else:
                    retained.append(entry)
            if len(retained) != len(data.entries):
                data.entries = retained
                self._save_feed_data(url, data)
                self.feed_data_cache[url] = data
        return removed

    def filter_entries(self, entries=None, **kwargs):
        if entries is None:
            entries = self.get_all_entries()
        
        filtered = []
        for entry in entries:
            match = True
            for key, value in kwargs.items():
                if key not in entry:
                     match = False
                     break
                
                entry_val = entry[key]
                if isinstance(value, str) and isinstance(entry_val, str):
                     if value.lower() not in entry_val.lower():
                          match = False
                          break
                elif entry_val != value:
                     match = False
                     break
            if match:
                filtered.append(entry)
        return filtered

    def search_entries(self, query, fields=['title', 'summary', 'description'], entries=None):
        if entries is None:
            entries = self.get_all_entries()
        
        query = query.lower()
        results = []
        for entry in entries:
            for field in fields:
                if hasattr(entry, field):
                    val = getattr(entry, field)
                    if isinstance(val, str) and query in val.lower():
                        results.append(entry)
                        break
                    elif isinstance(val, dict) and 'value' in val:
                         if query in val['value'].lower():
                             results.append(entry)
                             break
        return results

    def sort_entries(self, entries, key='published_parsed', reverse=True):
        def get_sort_key(entry):
            val = getattr(entry, key, None)
            if val is None:
                 if key == 'published_parsed':
                      return getattr(entry, 'updated_parsed', (0,0,0,0,0,0,0,0,0))
                 return ""
            return val
            
        return sorted(entries, key=get_sort_key, reverse=reverse)

    def get_entry_preview(self, entry):
        published = getattr(entry, 'published', getattr(entry, 'updated', 'N/A'))
        return {
            'title': getattr(entry, 'title', 'No Title'),
            'link': getattr(entry, 'link', '#'),
            'published': published,
            'summary': getattr(entry, 'summary', getattr(entry, 'description', '')),
            'source_url': entry.get('_source_feed_url')
        }

    def get_full_feed_object(self, url):
        return self.get_feed_data(url)

    def query_feed_path(self, url, path):
        data = self.get_feed_data(url)
        if not data:
            return None
        
        current = data
        for part in path.split('.'):
            if isinstance(current, dict) and part in current:
                current = current[part]
            elif hasattr(current, part):
                current = getattr(current, part)
            elif isinstance(current, list) and part.isdigit():
                 idx = int(part)
                 if 0 <= idx < len(current):
                     current = current[idx]
                 else:
                     return None
            else:
                return None
        return current

    def get_bozo_details(self, url):
        data = self.get_feed_data(url)
        if data and data.get('bozo', 0) == 1:
            return data.get('bozo_exception')
        return None

    def get_direct_media_url(self, entry):
        if hasattr(entry, 'enclosures') and entry.enclosures:
            return entry.enclosures[0].get('href')
        
        if hasattr(entry, 'media_content') and entry.media_content:
            return entry.media_content[0].get('url')
        
        if hasattr(entry, 'links') and entry.links:
            for link in entry.links:
                if link.get('rel') == 'enclosure':
                    return link.get('href')
        
        return None
