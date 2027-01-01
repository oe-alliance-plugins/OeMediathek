# -*- coding: utf-8 -*-
# mediathek.py
# Holt Sendungslisten über MediathekViewWeb-API (aggregiert alle ÖR-Sender)

import io
import json
from json import load, loads
import os
from os.path import exists
import re as _re
import threading
from threading import Thread
import time
from urllib.request import Request, urlopen

from .filters import ProgramFilter, filterHelper

LOG_FILE = "/tmp/OeMediathek/oemediathek.log"
FAVORITES_FILE = "/etc/enigma2/oemediathek_favorites.json"
EPISODE_FAVORITES_FILE = "/etc/enigma2/oemediathek_episode_favorites.json"
WATCHED_FILE = "/etc/enigma2/oemediathek_watched.json"
SEARCH_HISTORY_FILE = "/etc/enigma2/oemediathek_search_history.json"
SEARCH_HISTORY_MAX = 10
DEBUG = False

try:
    from .downloader import get_debug_logging as _get_debug_logging
except ImportError:
    _get_debug_logging = None

# Bekannte Sendernamen fuer die Favoriten-Bereinigung (Duplikat zu CHANNEL_MAP in ui.py,
# aber mediathek.py soll ohne ui.py lauffaehig bleiben).
_KNOWN_CHANNELS = {
    "ARD", "ZDF", "ARTE", "3Sat", "NDR", "WDR", "BR", "MDR", "HR", "SWR",
    "RBB", "SR", "ZDFinfo", "ZDFneo", "KiKA", "PHOENIX",
    "Radio Bremen TV", "rbtv", "Radio Bremen", "Funk.net", "ARD-alpha", "ONE", "tagesschau24", "DW",
}


class ChannelHelper:
	DISPLAY_NAMES = {"rbtv": "Radio Bremen"}

	def displayName(self, channel):
		channel = _s(channel)
		return self.DISPLAY_NAMES.get(channel, channel)

	def favoriteGroupKey(self, group, channel):
		"""Use sender and title as identity, accepting text and legacy byte strings."""
		group = _s(group)
		channel = _s(channel)
		if not channel:
			return group
		prefix = f"{self.displayName(channel)}: "
		if group.startswith(prefix):
			return group
		# Normalize existing raw API prefixes without prefixing the title twice.
		rawPrefix = f"{channel}: "
		if group.startswith(rawPrefix):
			group = group[len(rawPrefix):]
		return f"{prefix}{group}"


channelHelper = ChannelHelper()


# Generische Film/Doku-Container: topic ist nur ein Genre-Label, Titel direkt als Gruppe nutzen.
_FILM_TOPICS = {
    # Spielfilme
    "film", "filme", "spielfilm", "spielfilme", "kinofilm", "kino",
    "tv-film", "fernsehfilm", "fernsehfilme", "maerchenfilm", "kurzfilm",
    "film-highlights", "film-klassiker",
    # Dokumentationen & Reportagen
    "dokumentation", "dokumentationen", "dokumentarfilm", "doku", "dokis",
    "reportage", "reportagen", "feature",
}


def _decode_bytes(data):
    """Decode API bytes robustly. MVW has sent Latin-1/CP1252 JSON despite UTF-8 headers."""
    if data is None:
        return ""
    if not isinstance(data, bytes):
        return str(data)
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
        except Exception:
            pass
    return data.decode("utf-8", "replace")


def _repair_mojibake(text):
    """Repair common UTF-8-as-Latin-1 mojibake such as 'MÃ¼nchen'."""
    if not text:
        return ""
    markers = ("Ã", "Â", "â€", "â€™", "â€œ", "â€ž", "â€“", "â€”")
    if not any(m in text for m in markers):
        return text
    fixed = None
    for enc in ("latin-1", "cp1252"):
        try:
            fixed = text.encode(enc).decode("utf-8")
            break
        except Exception:
            pass
    if fixed is None:
        return text
    old_hits = sum(text.count(m) for m in markers)
    new_hits = sum(fixed.count(m) for m in markers)
    if new_hits < old_hits and "�" not in fixed:
        return fixed
    return text


def _valid_stream_url(url):
    """Return a playable URL or an empty string for API placeholders such as 'Offline'."""
    url = _normalize_stream_url(_s(url).strip())
    if not url:
        return ""
    if url.lower() in ("offline", "null", "none", "false", "n/a", "-", ""):
        return ""
    if not url.startswith(("http://", "https://", "rtmp://", "rtsp://", "file://")):
        return ""
    return url


def _item_to_text(item):
    """Convert all bytes values in an item dict to text for JSON."""
    result = {}
    for k, v in item.items():
        if isinstance(v, bytes):
            result[_s(k)] = _s(v)
        else:
            result[_s(k)] = v
    return result


def _s(val):
    """Gibt val als nativen Text-String zurück (Python 3 / Enigma2)."""
    if val is None:
        return ""
    if isinstance(val, bytes):
        return _decode_bytes(val)
    return _repair_mojibake(str(val))


def _log(msg):
    enabled = _get_debug_logging() if _get_debug_logging else DEBUG
    if not enabled:
        return
    line = "[OeMediathek %s] MW: %s" % (time.strftime("%H:%M:%S", time.localtime()), str(msg))
    print(line)
    try:
        log_dir = os.path.dirname(LOG_FILE)
        if not os.path.isdir(log_dir):
            os.makedirs(log_dir)
        with io.open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


try:
    import ssl
    _ssl_context = ssl._create_unverified_context()
except Exception:
    _ssl_context = None


def _normalize_stream_url(url):
    """MVW liefert bei manchen Feeds (bestaetigt: BR/ARD-alpha) die Stream-URL
    protokollrelativ ohne Schema zurueck ("//cdn-storage.br.de/..." statt
    "https://cdn-storage.br.de/..."). exteplayer3/serviceapp interpretiert das
    dann als lokalen Dateipfad (file:////cdn-storage.br.de/...), findet die
    Datei natuerlich nicht und beendet sich sofort ohne sichtbaren Fehler
    (serviceapp.log: PLAYBACK_OPEN sts=-1, exteplayer3 exited innerhalb weniger
    Millisekunden). Fehlendes Schema hier ergaenzen, bevor die URL irgendwo
    weiterverwendet wird."""
    url = _s(url).strip()
    if url.startswith("//"):
        return "https:" + url
    return url


class CategoryHelper:
	"""The search has no categories. Field, words, minimum of seconds, pattern of the title, every programme for itself."""

	CATEGORIES = {
		"movies": ("topic", ("Spielfilm", "Fernsehfilm", "Filme", "Kinofilm"), 3600, "", True),
		"series": ("title", tuple(f"S{x:02d}" for x in range(1, 41)), 600, r"S\d\d/E\d", False),  # Not S2026/E236, these are daily magazines.
		"documentaries": ("topic", ("Doku", "Dokumentation", "Dokus", "Reportage", "Reportagen"), 1200, "", True)
	}
	FOREIGN_WORDS = {"movies": ("Films", "Film", "Películas"), "documentaries": ("reports", "reportages", "reportajes")}  # Arte
	EPISODE = _re.compile(r"^\s*(?:folge|episode|teil|staffel|kapitel|ausgabe)\b", _re.IGNORECASE)

	def getPrograms(self, category, offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
		if sort_by == "az":
			sort_by = "topic" if category == "series" else "title"
		return _mvw_query(size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by, category=category)

	def getQueries(self, category, foreign):
		field, words, seconds, pattern, single = self.CATEGORIES[category]
		if foreign:
			words += self.FOREIGN_WORDS.get(category, ())
		return [{"fields": [field], "query": x} for x in words]  # The same field: one of them has to match.

	def getMinDuration(self, category):
		return self.CATEGORIES[category][2]

	def belongs(self, category, title):
		return bool(_re.search(self.CATEGORIES[category][3], title))

	def isSingle(self, category):
		return bool(category) and self.CATEGORIES[category][4]

	def singleName(self, title, topic):
		return f"{topic} - {title}" if topic and self.EPISODE.match(title) else title  # "Folge 3" alone says nothing.


categoryHelper = CategoryHelper()


class HistoryHelper:
	"""The programmes that were played, the newest first."""

	FILE = "/etc/enigma2/oemediathek_history.json"
	MAX_ENTRIES = 100

	def load(self):
		try:
			with open(self.FILE, encoding="utf-8") as file:
				data = load(file)
			return [x for x in data if isinstance(x, dict) and x.get("title")] if isinstance(data, list) else []
		except (OSError, ValueError):
			return []

	def save(self, items):
		try:
			with open(self.FILE, "w", encoding="utf-8") as file:
				json.dump(items, file, ensure_ascii=False)
		except OSError as error:
			_log(f"History: {error}")

	def getUrl(self, item):
		return item.get("stream_url_hd") or item.get("stream_url_sd") or ""

	def add(self, item):
		item = _item_to_text(item)
		self.save([item, *(x for x in self.load() if self.getUrl(x) != self.getUrl(item))][:self.MAX_ENTRIES])

	def remove(self, item):
		self.save([x for x in self.load() if self.getUrl(x) != self.getUrl(item)])

	def clear(self):
		self.save([])


historyHelper = HistoryHelper()


def _dedupe_by_url(items):
    """Entfernt Duplikate anhand des URL-Pfads (Hostname ignoriert, da CDN-Varianten
    existieren). MVW liefert vereinzelt denselben Eintrag doppelt oder dreifach zurueck
    (z.B. durch Re-Indexierung eines Senderfeeds) - betraf u.a. "Sendung verpasst?".
    Behaelt die Reihenfolge, der erste Treffer gewinnt."""
    seen = set()
    result = []
    for item in items:
        url = item.get("stream_url_hd") or item.get("stream_url_sd") or ""
        url_str = url.decode("utf-8", "replace") if isinstance(url, bytes) else (url or "")
        try:
            path_key = url_str.split("://", 1)[1].split("/", 1)[1] if "://" in url_str else url_str
        except Exception:
            path_key = url_str
        if path_key and path_key in seen:
            continue
        if path_key:
            seen.add(path_key)
        result.append(item)
    return result


# ------------------------------------------------------------------
# MediathekViewWeb-API
# POST https://mediathekviewweb.de/api/query
# ------------------------------------------------------------------
def _mvw_query(channel=None, size=100, offset=0, search_term=None, min_duration=0, sort_by="timestamp", search_fields=None, topic_filter=None, category="", programFilter=None):
	"""
	Fragt die MediathekViewWeb-API ab.
	search_fields: Liste der Felder fuer die Suche, Standard ["title", "topic"]
	sort_by: "timestamp" | "duration" | "topic" (alle API-seitig)
	topic_filter: schraenkt Suche auf exaktes topic ein (zusaetzliche Query-Bedingung)
	category: siehe CategoryHelper
	programFilter: Fassungen, Trailer und Sprache, Standard ist die Auswahl des Nutzers
	"""
	if programFilter is None:
		programFilter = filterHelper.getFilter(search_term)
	url = "https://mediathekviewweb.de/api/query"

	queries = []
	if channel:
		queries.append({"fields": ["channel"], "query": channel})

	if topic_filter:
		queries.append({"fields": ["topic"], "query": topic_filter})

	if search_term:
		fields = search_fields if search_fields else ["title", "topic"]
		queries.append({"fields": fields, "query": search_term})

	if category:
		queries += categoryHelper.getQueries(category, programFilter.foreign)
		min_duration = max(min_duration, categoryHelper.getMinDuration(category))

	# Queries for the same fields are alternatives, so these fields must not be used by another query.
	queries += programFilter.getQueries(channel, category)

	if sort_by in ("topic", "title"):
		api_sort, sort_order = sort_by, "asc"
	elif sort_by in ("timestamp", "duration"):
		api_sort, sort_order = sort_by, "desc"
	else:
		api_sort, sort_order = "timestamp", "desc"

	body_dict = {
		"queries": queries,
		"sortBy": api_sort,
		"sortOrder": sort_order,
		"future": not category,
		"offset": offset,
		"size": size,
	}
	if min_duration > 0:
		body_dict["duration_min"] = min_duration

	body = json.dumps(body_dict)

	if isinstance(body, str):
		body = body.encode("utf-8")

	req = Request(url, data=body)
	req.add_header("Content-Type", "application/json")

	_log("MVW Abruf channel=%s offset=%d size=%d search=%s" % (channel, offset, size, search_term))
	try:
		resp = urlopen(req, timeout=15, context=_ssl_context) if _ssl_context else urlopen(req, timeout=15)
		try:
			_log("MVW HTTP %s" % resp.getcode())
			payload = _decode_bytes(resp.read()).lstrip("﻿")
			data = json.loads(payload)
		finally:
			try:
				resp.close()
			except Exception:
				pass
	except Exception as e:
		_log("MVW Fehler: " + str(e))
		raise

	results_raw = data.get("result", {}).get("results", [])
	total_results = data.get("result", {}).get("queryInfo", {}).get("totalResults", 0)
	try:
		total_results = int(total_results)
	except Exception:
		total_results = 0
	raw_count = len(results_raw)
	_log("MVW %d Ergebnisse (gesamt: %d)" % (raw_count, total_results))

	# Sender die in DE nicht verfuegbar sind ausblenden (nur bei "Alle Mediatheken").
	# Hinweis: Die API hat keinen Exclude-Parameter. Wenn eine Seite viele geblockte
	# Eintraege enthaelt, kann die zurueckgegebene Liste kuerzer als "size" sein.
	# Das ist ein bekanntes, akzeptiertes Verhalten ohne saubere Gegenmassnahme.
	blocked = {"ORF", "SRF"} if not channel else set()

	items = []
	for entry in results_raw:
		ch = _s(entry.get("channel", ""))
		topic = _s(entry.get("topic", ""))
		title = _s(entry.get("title", ""))
		timestamp = entry.get("timestamp", 0)

		if ch in blocked:
			continue

		# Arte: nur deutschsprachige Inhalte (ARTE.DE) behalten.
		# Die API liefert auch ARTE.FR, ARTE.IT etc. bei channel="ARTE"-Abfragen.
		# Ausser sie sind per Filter oder als Sender (Favorit) gewuenscht.
		if ch.upper().startswith("ARTE") and ch.upper() != "ARTE.DE" and not programFilter.foreign and ch.upper() != (channel or "").upper():
			continue

		# MVW-Channel-Suche ist eine Textsuche, kein Exact-Match: "ARD" matcht auch
		# "ARD-alpha", "ZDF" matcht auch "ZDFneo"/"ZDF-tivi", "SR" matcht auch "SRF".
		# Fuer eigene Sender-Kacheln (channel-Filter gesetzt) nur exakte Treffer
		# behalten, sonst landen Sendungen anderer, eigenstaendiger Kacheln zusaetzlich
		# in der falschen Kachel (z.B. RESPEKT/ARD-alpha in "ARD Mediathek").
		if channel and ch.upper() != channel.upper() and not (channel.upper() == "ARTE" and ch.upper().startswith("ARTE.")):
			continue

		# HD und SD getrennt auslesen
		# ORF: Q8C (HD) seit 2026-06 auf "video_not_available"-Tafel umgeleitet — kein HD anbieten
		url_hd = "" if ch.upper() == "ORF" else _valid_stream_url(entry.get("url_video_hd") or "")
		url_sd = _valid_stream_url(entry.get("url_video") or "")

		desc = _s(entry.get("description", ""))
		duration = entry.get("duration", 0)

		# API kuerzt Beschreibungen mit "\n....." — nur das API-Artefakt entfernen,
		# echte Satzpunkte aber in Ruhe lassen.
		if desc:
			desc = desc.rstrip()
			# "\n....." am Ende ist ein API-Kuerzel fuer abgeschnittenen Text
			while desc.endswith("\n.") or desc.endswith("\n..") or desc.endswith("\n...") or desc.endswith("\n....") or desc.endswith("\n....."):
				desc = desc.rsplit("\n", 1)[0].rstrip()
			if len(_s(entry.get("description", ""))) >= 400:
				desc = desc + " ..."

		# Überspringen, wenn gar kein Stream vorhanden ist
		if not title or (not url_hd and not url_sd):
			continue

		try:
			duration = int(duration)
		except Exception:
			duration = 0

		# Standard: Audiodeskriptions- und Gebaerdensprach-Fassungen und Trailer ausblenden
		if not programFilter.isVisible(title, topic, desc, ch, duration) or (category and not categoryHelper.belongs(category, title)):
			continue


		if duration > 0:
			m, s = divmod(duration, 60)
			h, m = divmod(m, 60)
			if h > 0:
				duration_str = "%d:%02d Std." % (h, m)
			else:
				duration_str = "%d Min." % m
		else:
			duration_str = "Unbekannt"

		if not desc:
			desc = "Keine Beschreibung verfügbar."

		# Generische Film-Container aufbrechen: topic ist ein Sammelbehaelter
		# (z.B. "Filme", "Spielfilm") → Filmtitel direkt als Gruppenname verwenden.
		topic_lower = topic.lower() if topic else ""
		is_film_container = topic_lower in _FILM_TOPICS

		channelDisplay = channelHelper.displayName(ch)
		if categoryHelper.isSingle(category):
			groupKey = f"{channelDisplay}: {categoryHelper.singleName(title, topic)}"
		elif is_film_container:
			groupKey = title if channel else f"{channelDisplay}: {title}"
		elif topic and topic != title:
			groupKey = topic if channel else f"{channelDisplay}: {topic}"
		else:
			groupKey = title if channel else f"{channelDisplay}: {title}"

		_log("URL [%s] HD=%s SD=%s" % (ch, url_hd if url_hd else "-", url_sd if url_sd else "-"))
		try:
			ts = int(timestamp)
		except Exception:
			ts = 0

		items.append({
			"title": _s(title),
			"group": _s(groupKey),
			"channel": _s(ch),
			"stream_url_hd": _s(url_hd),
			"stream_url_sd": _s(url_sd),
			"description": _s(desc),
			"duration": _s(duration_str),
			"duration_sec": duration,
			"timestamp": ts,
			"url_website": _s(entry.get("url_website") or ""),
			"url_subtitle": _s(entry.get("url_subtitle") or ""),
			"topic": _s(topic or ""),
			"single": categoryHelper.isSingle(category),
		})

	items = _dedupe_by_url(items)

	_log("MVW %d Sendungen verarbeitet" % len(items))
	return items, total_results, raw_count


# ------------------------------------------------------------------
# Topics-Endpunkt
# ------------------------------------------------------------------
def get_topics(channel=None):
    """
    Gibt alle Topics (Sendungsnamen) zurueck.
    Optional gefiltert nach Sender (channel="ARD" etc.).
    Liefert eine alphabetisch sortierte Liste von Unicode-Strings.
    """
    url = "https://mediathekviewweb.de/api/topics"
    if channel:
        url += "?channel=" + channel
    try:
        req = Request(url)
        req.add_header("User-Agent", "Mozilla/5.0")
        resp = urlopen(req, timeout=15, context=_ssl_context) if _ssl_context else urlopen(req, timeout=15)
        try:
            data = json.loads(_decode_bytes(resp.read()).lstrip("﻿"))
        finally:
            try:
                resp.close()
            except Exception:
                pass
        topics = data.get("topics", [])
        _log("get_topics channel=%s -> %d Topics" % (channel, len(topics)))
        return topics
    except Exception as e:
        _log("get_topics Fehler: " + str(e))
        return []


# ------------------------------------------------------------------
# Sender-spezifische Funktionen
# ------------------------------------------------------------------
def get_ard_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ARD", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_zdf_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ZDF", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_arte_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ARTE", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_3sat_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("3Sat", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_ndr_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("NDR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_wdr_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("WDR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_br_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("BR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_mdr_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("MDR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_hr_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("HR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_swr_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("SWR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_rbb_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("RBB", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_sr_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("SR", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_zdfinfo_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ZDFinfo", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_zdfneo_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ZDFneo", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_kika_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("KiKA", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_phoenix_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("PHOENIX", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_radio_bremen_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
	# Current Radio Bremen entries use the API channel rbtv.
	return _mvw_query("rbtv", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_funk_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("Funk.net", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_ard_alpha_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ARD-alpha", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_one_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ONE", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_tagesschau24_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("tagesschau24", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_dw_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("DW", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_orf_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("ORF", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_srf_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query("SRF", size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


def get_all_highlights(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    return _mvw_query(channel=None, size=size, offset=offset, search_term=search_term, min_duration=min_duration, sort_by=sort_by)


# ------------------------------------------------------------------
# Favoritenverwaltung
# Gespeichert als JSON: Liste von {"group": "...", "channel": "..."}
# ------------------------------------------------------------------
_SV_SN_NAMES = {">> Sendung verpasst?", ">> Demn\u00e4chst"}


def _load_favorites_raw():
	try:
		if exists(FAVORITES_FILE):
			with open(FAVORITES_FILE, "r", encoding="utf-8") as stream:
				data = load(stream)
				if isinstance(data, list):
					# Sondereintraege (SV/SN) bereinigen falls versehentlich gespeichert
					cleaned = [x for x in data if x.get("group") not in _SV_SN_NAMES]
					changed = len(cleaned) != len(data)
					# Upgrade old title-only favorites once, retaining their order.
					for entry in cleaned:
						group = entry.get("group", "")
						favoriteKey = channelHelper.favoriteGroupKey(group, entry.get("channel"))
						if favoriteKey != group:
							entry["group"] = favoriteKey
							changed = True
					if changed:
						save_favorites(cleaned)
					return cleaned
	except Exception:
		pass
	return []


def save_favorites(favorites_raw):
    """favorites_raw: list of {"group": str, "channel": str}."""
    try:
        with io.open(FAVORITES_FILE, "w", encoding="utf-8") as f:
            json.dump(favorites_raw, f, ensure_ascii=False)
    except Exception as e:
        _log("Favoriten speichern Fehler: " + str(e))


def reorder_favorites(group_values):
    """Speichert Favoriten in neuer Reihenfolge."""
    favs_raw = _load_favorites_raw()
    name_to_fav = {}
    for f in favs_raw:
        name_to_fav[f.get("group", "")] = f
    reordered = []
    for gb in group_values:
        g = _s(gb)
        if g in name_to_fav:
            reordered.append(name_to_fav[g])
    save_favorites(reordered)


def add_favorite(group_value, channel_value):
    """Fuegt eine Gruppe zu den Favoriten hinzu (Duplikate werden ignoriert)."""
    group = _s(group_value)
    channel = _s(channel_value)

    favs = _load_favorites_raw()
    for f in favs:
        if f.get("group") == group:
            return  # bereits vorhanden
    favs.append({"group": group, "channel": channel})
    save_favorites(favs)
    _log("Favorit hinzugefuegt: " + group)


def remove_favorite(group_value):
    """Entfernt eine Gruppe aus den Favoriten."""
    group = _s(group_value)

    favs = _load_favorites_raw()
    favs = [f for f in favs if f.get("group") != group]
    save_favorites(favs)
    _log("Favorit entfernt: " + group)


def is_favorite(group_value):
    group = _s(group_value)
    return any(f.get("group") == group for f in _load_favorites_raw())


def _load_watched():
    try:
        if os.path.exists(WATCHED_FILE):
            with io.open(WATCHED_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return set(data)
    except Exception:
        pass
    return set()


def _save_watched(watched_set):
    try:
        with io.open(WATCHED_FILE, "w", encoding="utf-8") as f:
            json.dump(list(watched_set), f, ensure_ascii=False)
    except Exception as e:
        _log("Watched speichern Fehler: " + str(e))


def is_watched(url_value):
    url = _s(url_value)
    return url in _load_watched()


def toggle_watched(url_value):
    url = _s(url_value)
    watched = _load_watched()
    if url in watched:
        watched.discard(url)
        _log("Watched entfernt: " + url)
    else:
        watched.add(url)
        _log("Watched markiert: " + url)
    _save_watched(watched)


_episode_favorites_cache = None


def _load_episode_favorites():
    global _episode_favorites_cache
    if _episode_favorites_cache is not None:
        return _episode_favorites_cache
    try:
        if os.path.exists(EPISODE_FAVORITES_FILE):
            with io.open(EPISODE_FAVORITES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    _episode_favorites_cache = data
                    return _episode_favorites_cache
    except Exception:
        pass
    _episode_favorites_cache = []
    return _episode_favorites_cache


def _save_episode_favorites(items):
    global _episode_favorites_cache
    _episode_favorites_cache = items
    try:
        with io.open(EPISODE_FAVORITES_FILE, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False)
    except Exception as e:
        _log("Episode-Favoriten speichern Fehler: " + str(e))


def is_episode_favorite(url_value):
    url = _s(url_value)
    return any(e.get("stream_url_hd") == url or e.get("stream_url_sd") == url
               for e in _load_episode_favorites())


def add_episode_favorite(item):
    """Save one episode favorite as JSON-safe text."""
    item_u = _item_to_text(item)
    url = item_u.get("stream_url_hd") or item_u.get("stream_url_sd") or ""
    if not url:
        return
    favs = _load_episode_favorites()
    if any(e.get("stream_url_hd") == url or e.get("stream_url_sd") == url for e in favs):
        return
    favs.insert(0, item_u)
    _save_episode_favorites(favs)
    _log("Episode-Favorit hinzugefuegt: " + url)


def remove_episode_favorite(url_value):
    url = _s(url_value)
    favs = _load_episode_favorites()
    favs = [e for e in favs if e.get("stream_url_hd") != url and e.get("stream_url_sd") != url]
    _save_episode_favorites(favs)
    _log("Episode-Favorit entfernt: " + url)


def get_episode_favorites():
    """Return episode favorites as native Python 3 text dicts."""
    return [_item_to_text(e) for e in _load_episode_favorites()]


def get_favorites(offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
	"""
	Laedt alle Favoriten-Gruppen frisch aus der API.
	Nutzt die serverseitige Suche, um alle Folgen einer Serie zuverlaessig zu finden.
	"""
	favs = _load_favorites_raw()
	if not favs:
		return [], 0, 0

	results = [None] * len(favs)
	_sem = threading.Semaphore(3)

	def _fetch_one(idx, fav):
		channel = fav.get("channel") or None
		group = fav.get("group", "")

		# Den reinen Sendungsnamen extrahieren fuer die API Suche.
		# Nur entfernen wenn der Teil vor ": " wirklich ein bekannter Sendername ist —
		# sonst wuerde z.B. "Tatort: Borowski..." faelschlich zu "Borowski..." gekuerzt.
		pure_topic = group
		if channel and group.startswith(channel + ": "):
			pure_topic = group[len(channel) + 2:]
		elif ": " in group:
			prefix = group.split(": ", 1)[0]
			if prefix in _KNOWN_CHANNELS:
				pure_topic = group.split(": ", 1)[1]

		# ZDF UHD Topics: Statische Liste verwenden statt MVW
		if channel == "ZDF UHD":
			items, _, _ = get_zdf_uhd_static_episodes(pure_topic)
			for item in items:
				item["group"] = _s(group)
			results[idx] = items
			return

		matched = []
		with _sem:
			try:
				# Hole gezielt bis zu 100 Folgen genau dieser Serie.
				# ["title", "topic"] statt nur ["topic"], damit Film-Favoriten gefunden
				# werden: bei Film-Containern (topic="Spielfilm" o.ae.) ist der
				# group_key der Filmtitel, der nur im title-Feld der API steht.
				# Das lokale Exakt-Filter (item_group_str == group) verhindert Fehlzuordnungen.
				items, _, _rc = _mvw_query(
					channel=channel,
					size=100,
					offset=0,
					search_term=pure_topic,
					min_duration=min_duration,
					sort_by=sort_by,
					search_fields=["title", "topic"],
					programFilter=ProgramFilter("all"),  # Not the choice of the user, a hidden favorite would be lost when sorting.
				)
				# Lokal auf die exakte Gruppe filtern, um unscharfen Beifang auszublenden.
				# Vergleich normalisiert: "BR: Schnittgut" gespeichert von "Alle" passt auch
				# auf group_key "Schnittgut" aus der channel-spezifischen Abfrage.
				for item in items:
					item_group = item.get("group", "")
					item_group_str = _s(item_group)
					# Direkte Übereinstimmung
					if item_group_str == group:
						matched.append(item)
						continue
					# Fallback: gespeicherte Gruppe hat Sender-Prefix, item_group nicht
					# z.B. group="BR: Schnittgut", item_group_str="Schnittgut"
					if ": " in group:
						group_suffix = group.split(": ", 1)[1]
						if item_group_str == group_suffix:
							# group-Feld auf den gespeicherten Namen normalisieren,
							# damit is_favorite(gname) in der Favoriten-Ansicht korrekt matcht
							item = dict(item)
							item["group"] = group
							matched.append(item)
				standard = ProgramFilter()
				matched = [x for x in matched if not standard.isSpecialVersion(x["title"])] or matched
			except Exception as e:
				_log("Favorit laden Fehler (%s): %s" % (group, str(e)))
		results[idx] = matched

	threads = [threading.Thread(target=_fetch_one, args=(i, fav)) for i, fav in enumerate(favs)]
	for t in threads:
		t.daemon = True
		t.start()
	deadline = time.time() + 60
	for t in threads:
		remaining = deadline - time.time()
		if remaining > 0:
			t.join(timeout=remaining)

	all_items = []
	for r in results:
		if r:
			all_items.extend(r)

	# Kein Paging ueber alle Favoriten-Items — jede Gruppe hat bereits max. 100 Eintraege,
	# und die Gesamtzahl bleibt ueberschaubar. offset/size gelten nur fuer den API-Abruf
	# pro Gruppe (dort unveraendert), nicht fuer die zusammengefuehrte Ergebnisliste.
	return all_items, len(all_items), len(all_items)


# ------------------------------------------------------------------
# Suchverlauf
# Gespeichert als JSON: Liste von Unicode-Strings, neueste zuerst
# ------------------------------------------------------------------
def load_search_history():
    """Gibt die gespeicherte Suchliste zurueck (neueste zuerst)."""
    try:
        if os.path.exists(SEARCH_HISTORY_FILE):
            with io.open(SEARCH_HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return [e for e in data if isinstance(e, str) and e]
    except Exception:
        pass
    return []


def save_search_history(term):
    """Fuegt einen Suchbegriff vorne ein, entfernt Duplikate und kuerzt die Liste."""
    try:
        term = _s(term).strip()
        if not term:
            return
        history = [e for e in load_search_history() if e != term]
        history.insert(0, term)
        history = history[:SEARCH_HISTORY_MAX]
        with io.open(SEARCH_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False)
    except Exception as e:
        _log("Suchverlauf speichern Fehler: " + str(e))

# ---------------------------------------------------------------------------
# ZDF UHD – Sendungsliste via ZDF GraphQL-API + URL-Auflösung
# ---------------------------------------------------------------------------


def get_zdf_uhd_shows():
    """Liefert die aktuelle UHD-Sendungsliste vom ZDF (GraphQL-API)."""
    token_url = "https://zdf-prod-futura.zdf.de/mediathekV2/token"
    req = Request(token_url, headers={"User-Agent": "Mozilla/5.0"})
    resp = urlopen(req, timeout=10, context=_ssl_context) if _ssl_context else urlopen(req, timeout=10)
    data = json.loads(resp.read().decode("utf-8"))
    token = data["type"] + " " + data["token"]

    graphql_url = "https://api.zdf.de/graphql"
    query = ('{ metaCollectionContent(collectionId: "streaming_option-uhd"'
             ' input: { appId: "ffw-mt-web-32276a07" pagination: { first: 50 }'
             ' user: { abGroup: "gruppe-b", userSegment: "" } })'
             ' { smartCollections { title id canonical } } }')
    body = json.dumps({"query": query})
    if isinstance(body, str):
        body = body.encode("utf-8")
    req = Request(graphql_url, data=body, headers={
        "User-Agent": "Mozilla/5.0",
        "Content-Type": "application/json",
        "Api-Auth": token,
        "Apollo-Require-Preflight": "True",
    })
    resp = urlopen(req, timeout=10, context=_ssl_context) if _ssl_context else urlopen(req, timeout=10)
    result = json.loads(resp.read().decode("utf-8"))
    return result.get("data", {}).get("metaCollectionContent", {}).get("smartCollections", [])


# ZDF HDR-Suffixe: 4K UHD (2160p) zuerst, dann Full-HD HDR (1080p)
_ZDF_HDR_SUFFIXES = ["_4692k_p72v16.mp4", "_2892k_p71v16.mp4"]


def uhd_url_candidate(url):
    """Gibt den 4K-Kandidaten zurück (nur Regex, kein Netzwerkzugriff). Für Icon-Checks."""
    if "akamaihd.net" not in url or "/zdf/" not in url:
        return url
    return _re.sub(r"_\d+k_p\d+v\d+\.mp4$", "_4692k_p72v16.mp4", url)


def uhd_url_candidates(url):
    """Gibt alle HDR-Kandidaten zurück (4K + 1080p HDR), ohne Netzwerkzugriff."""
    if "akamaihd.net" not in url or "/zdf/" not in url:
        return [url]
    return [_re.sub(r"_\d+k_p\d+v\d+\.mp4$", s, url) for s in _ZDF_HDR_SUFFIXES]


def resolve_uhd_url(url):
    """Prüft per HEAD-Request: 4K UHD zuerst, dann 1080p HDR; Fallback auf Original."""
    if "akamaihd.net" not in url or "/zdf/" not in url:
        return url
    for suffix in _ZDF_HDR_SUFFIXES:
        candidate = _re.sub(r"_\d+k_p\d+v\d+\.mp4$", suffix, url)
        if candidate == url:
            continue
        try:
            req = Request(candidate)
            req.get_method = lambda: "HEAD"
            resp = urlopen(req, timeout=2, context=_ssl_context) if _ssl_context else urlopen(req, timeout=2)
            if resp.getcode() == 200:
                return candidate
        except Exception:
            pass
    return url


def _find_uhd_streams_in(obj):
    """Sucht rekursiv nach MP4-Streams mit _p72v (4K UHD) oder _p71v (1080p HDR)."""
    result = []
    if isinstance(obj, dict):
        url_val = obj.get("url")
        if obj.get("mimeType") == "video/mp4" and url_val and isinstance(url_val, (bytes, str, type(""))):
            result.append(url_val)
        for v in obj.values():
            result.extend(_find_uhd_streams_in(v))
    elif isinstance(obj, list):
        for item in obj:
            result.extend(_find_uhd_streams_in(item))
    return result


def resolve_uhd_url_via_document_api(url_website, with_meta=False, withFsk=False):
	"""Resolve UHD/HDR URLs, optionally returning metadata and FSK availability."""
	empty = (None, None, None, False) if with_meta and withFsk else (None, None, None) if with_meta else None
	canonical = _s(url_website).rstrip("/").split("/")[-1]
	if not canonical:
		return empty
	response = None
	try:
		request = Request(f"https://zdf-prod-futura.zdf.de/mediathekV2/document/{canonical}")
		response = urlopen(request, timeout=5, context=_ssl_context) if _ssl_context else urlopen(request, timeout=5)
		data = loads(_decode_bytes(response.read()))
		document = data.get("document", {}) if isinstance(data, dict) else {}
		fskBlocked = bool(document.get("fskCheck"))
		season = episode = None
		if with_meta:
			try:
				if document.get("seasonNumber") is not None:
					season = int(document["seasonNumber"])
				if document.get("episodeNumber") is not None:
					episode = int(document["episodeNumber"])
			except (TypeError, ValueError):
				season = episode = None
		streams = [_s(x) for x in _find_uhd_streams_in(data)]
		uhd = [x for x in streams if "_p72v" in x or "_p71v" in x]
		if not uhd:
			return (None, season, episode, fskBlocked) if with_meta and withFsk else empty
		main = [x for x in uhd if "_a1a2_" in x]
		url = main[0] if main else uhd[0]
		if not with_meta:
			return url
		return (url, season, episode, False) if withFsk else (url, season, episode)
	except Exception:
		return empty
	finally:
		if response is not None:
			response.close()


class UhdHelper:
	def getCount(self):
		return len(_load_uhd_static().get("episodes", []))

	def headOk(self, url):
		response = None
		try:
			request = Request(_s(url), method="HEAD")
			response = urlopen(request, timeout=5, context=_ssl_context) if _ssl_context else urlopen(request, timeout=5)
			return response.getcode() == 200
		except Exception:
			return False
		finally:
			if response is not None:
				response.close()


uhdHelper = UhdHelper()


def get_zdf_uhd_topic_episodes(topic, offset=0, size=100, search_term=None, min_duration=0, sort_by="timestamp"):
    """Episoden einer bestimmten ZDF-UHD-Sendung (topic-gefiltert).
    Fallback auf Titelsuche für Einzelfilme (topic='Filme' in mediathekviewweb)."""
    sf = ["title"] if search_term else None
    items, total, raw = _mvw_query("ZDF", size, offset, search_term, min_duration, sort_by,
                                   search_fields=sf, topic_filter=topic, programFilter=ProgramFilter())
    if not items and not search_term:
        items, total, raw = _mvw_query("ZDF", size, offset, topic, min_duration, sort_by,
                                       search_fields=["title"], programFilter=ProgramFilter())
    return items, total, raw


# ---------------------------------------------------------------------------
# ZDF UHD – statische, verifizierte Episodenliste
# ---------------------------------------------------------------------------

_UHD_STATIC_DATA = None
_UHD_STATIC_PATH = os.path.join(os.path.dirname(__file__), "zdf_uhd_static.json")
_UHD_EXTRA_THEMEN = ["Die Bergretter"]


def _load_uhd_static():
    global _UHD_STATIC_DATA
    if _UHD_STATIC_DATA is None:
        try:
            with io.open(_UHD_STATIC_PATH, encoding="utf-8") as f:
                raw = json.load(f)
            # Neues Format: {"episodes": [...], "no_hdr_topics": [...]}
            if isinstance(raw, dict):
                _UHD_STATIC_DATA = raw
            else:
                _UHD_STATIC_DATA = {"episodes": raw, "no_hdr_topics": []}
        except Exception:
            _UHD_STATIC_DATA = {"episodes": [], "no_hdr_topics": []}
    return _UHD_STATIC_DATA


def get_zdf_uhd_static_topics():
    """Gibt die eindeutigen Serientitel aus der statischen UHD-Liste zurück (geordnet nach erstem Auftreten)."""
    seen = []
    for entry in _load_uhd_static()["episodes"]:
        t = entry.get("topic", "")
        if t and t not in seen:
            seen.append(t)
    return seen


def get_zdf_uhd_no_hdr_topics():
    """Gibt Topics zurück, die geprüft wurden und kein HDR-Stream haben — zum Filtern der GraphQL-Liste."""
    return _load_uhd_static().get("no_hdr_topics", [])


def _match_static_topic(topic):
    """Findet den statischen Topic-Namen, auch bei kuerzeren GraphQL-Titeln."""
    topic = _s(topic)
    all_topics = get_zdf_uhd_static_topics()
    if topic in all_topics:
        return topic
    t_lower = topic.lower()
    for static_topic in all_topics:
        if static_topic.lower().startswith((t_lower + " ", t_lower + " –", t_lower + " -")):
            return static_topic
    return None


def get_zdf_uhd_topic_quality(topic):
    """Liefert '4K HDR'/'1080p HDR' rein lokal, ohne MVW-Nachladung."""
    matched_topic = _match_static_topic(topic)
    if not matched_topic:
        return ""
    for entry in _load_uhd_static()["episodes"]:
        if entry.get("topic", "") != matched_topic:
            continue
        url = entry.get("uhd_url", "")
        if "_p72v" in url:
            return "4K HDR"
        if "_p71v" in url:
            return "1080p HDR"
    return ""


def get_zdf_uhd_static_episodes(topic, search_term=None):
	"""Gibt Episoden für ein Topic aus der statischen Liste im mediathek.py-internen Format zurück."""
	results = []
	all_episodes = _load_uhd_static()["episodes"]

	matched_topic = _match_static_topic(topic) or _s(topic)
	exact_entries = [e for e in all_episodes if e.get("topic", "") == matched_topic]

	for entry in exact_entries:
		if entry.get("topic", "") != matched_topic:
			continue
		title = entry.get("title", "")
		if search_term:
			st = search_term if isinstance(search_term, str) else search_term.decode("utf-8", "replace")
			if st.lower() not in title.lower():
				continue
		uhd_url = entry.get("uhd_url", "")
		ts = entry.get("timestamp", 0)
		try:
			ts = int(ts)
		except Exception:
			ts = 0
		quality = "4K HDR" if "_p72v" in uhd_url else "1080p HDR" if "_p71v" in uhd_url else ""
		results.append({
			"title": _s(title),
			"group": _s(topic),
			"channel": _s("ZDF UHD"),
			"stream_url_hd": _s(uhd_url),
			"stream_url_sd": _s(""),
			"description": _s(""),
			"duration": _s(""),
			"quality": _s(quality),
			"timestamp": ts,
			"url_website": _s(entry.get("web_url") or ""),
			"url_subtitle": "",
			"season": entry.get("season"),
			"episode": entry.get("episode"),
		})
	results.sort(key=lambda x: x["timestamp"], reverse=True)

	# Beschreibung und Laufzeit aus MediathekViewWeb nachladen
	if results:
		try:
			mvw_items, _, _ = _mvw_query(channel="ZDF", size=100, topic_filter=topic, programFilter=ProgramFilter())
			if not mvw_items:
				mvw_items, _, _ = _mvw_query("ZDF", 100, 0, topic, 0, "timestamp", search_fields=["title"], programFilter=ProgramFilter())
			if not mvw_items:
				# Langer Topic-Name wie "Schatzinseln im Pazifik – Leben mit dem Ozean"
				# → nur Präfix bis zum ersten " – " / " - " verwenden
				for sep in (" – ", " - "):
					if sep in topic:
						short = topic.split(sep)[0].strip()
						mvw_items, _, _ = _mvw_query("ZDF", 100, 0, short, 0, "timestamp", search_fields=["title"], programFilter=ProgramFilter())
						if mvw_items:
							break
			mvw_titles = []
			for item in mvw_items:
				t = item.get("title", "")
				if isinstance(t, bytes):
					t = t.decode("utf-8", "replace")
				mvw_titles.append((t.lower(), item))
			for ep in results:
				ep_title = ep["title"]
				if isinstance(ep_title, bytes):
					ep_title = ep_title.decode("utf-8", "replace")
				ep_lower = ep_title.strip().lower()
				mvw = None
				for mvw_lower, item in mvw_titles:
					if mvw_lower == ep_lower or mvw_lower.startswith(ep_lower + " ") or ep_lower.startswith(mvw_lower + " "):
						mvw = item
						break
				# Kein Folgen-Match: ersten MVW-Eintrag als Topic-Beschreibung verwenden
				# Laufzeit dabei NICHT übernehmen (kann Teaser-Länge sein)
				if mvw is None and mvw_titles:
					desc = mvw_titles[0][1].get("description", "")
					if desc:
						ep["description"] = desc
				elif mvw:
					desc = mvw.get("description", "")
					if desc:
						ep["description"] = desc
					dur = mvw.get("duration", "")
					if dur:
						ep["duration"] = dur
					subtitleUrl = _s(mvw.get("url_subtitle", ""))
					if subtitleUrl:
						ep["url_subtitle"] = subtitleUrl
		except Exception:
			pass

	return results, len(results), len(results)


def refresh_uhd_static():
	"""Aktualisiert zdf_uhd_static.json per ZDF GraphQL + Document API + HEAD-Check.
	Gibt (anzahl_episoden, fehler_string_oder_None) zurück."""
	oldEpisodes = _load_uhd_static().get("episodes", [])
	old_count = len(oldEpisodes)
	oldByKey = {(_s(x.get("topic", "")).strip().lower(), _s(x.get("title", "")).strip().lower()): x for x in oldEpisodes if x.get("uhd_url")}

	try:
		# Token
		token_url = "https://zdf-prod-futura.zdf.de/mediathekV2/token"
		req = Request(token_url, headers={"User-Agent": "Mozilla/5.0"})
		resp = urlopen(req, timeout=10, context=_ssl_context) if _ssl_context else urlopen(req, timeout=10)
		tok_data = json.loads(resp.read().decode("utf-8"))
		token = tok_data["type"] + " " + tok_data["token"]
		_log("refresh_uhd_static: Token erhalten")

		# GraphQL: UHD-Kollektion mit Canonicals
		graphql_url = "https://api.zdf.de/graphql"
		gql = (
			'{ metaCollectionContent(collectionId: "streaming_option-uhd"'
			' input: { appId: "ffw-mt-web-32276a07" pagination: { first: 50 }'
			' user: { abGroup: "gruppe-b", userSegment: "" } })'
			' { smartCollections { title __typename'
			' ... on ISeriesSmartCollection { episodes { nodes { title canonical } } }'
			' ... on MovieSmartCollection { video { title canonical } } } } }'
		)
		body = json.dumps({"query": gql})
		if isinstance(body, str):
			body = body.encode("utf-8")
		req = Request(graphql_url, data=body, headers={
			"User-Agent": "Mozilla/5.0",
			"Content-Type": "application/json",
			"Api-Auth": token,
			"Apollo-Require-Preflight": "True",
		})
		resp = urlopen(req, timeout=10, context=_ssl_context) if _ssl_context else urlopen(req, timeout=10)
		raw_graphql = resp.read().decode("utf-8")
		cols = json.loads(raw_graphql).get("data", {}).get("metaCollectionContent", {}).get("smartCollections", [])
		_log("refresh_uhd_static: GraphQL lieferte %d Collections" % len(cols))

		episodes = []
		graphql_topics = set()
		for sc in cols:
			topic = sc.get("title", "")
			graphql_topics.add(topic)
			if sc.get("__typename") == "MovieSmartCollection":
				v = sc.get("video") or {}
				if v.get("canonical"):
					episodes.append({"topic": topic, "title": v.get("title") or topic, "canonical": v["canonical"]})
			else:
				for node in sc.get("episodes", {}).get("nodes", []):
					if node.get("canonical") and "audiodeskription" not in node.get("title", "").lower():
						episodes.append({"topic": topic, "title": node.get("title", ""), "canonical": node["canonical"]})
		_log("refresh_uhd_static: %d Episoden aus GraphQL (%d Topics), frage Document API ab" % (len(episodes), len(graphql_topics)))

		# Document API parallel per Threads
		verified = [None] * len(episodes)
		fskTopics = [None] * len(episodes)
		fskPreserved = [False] * len(episodes)
		_doc_api_fail_count = [0]

		def _resolve(args):
			i, ep = args
			url, season, episode, fskBlocked = resolve_uhd_url_via_document_api(ep["canonical"], with_meta=True, withFsk=True)
			if url:
				verified[i] = {"topic": ep["topic"], "title": ep["title"], "web_url": "", "uhd_url": url, "timestamp": 0, "season": season, "episode": episode}
			elif fskBlocked:
				fskTopics[i] = ep["topic"]
				key = (_s(ep["topic"]).strip().lower(), _s(ep["title"]).strip().lower())
				cached = oldByKey.get(key)
				if cached and uhdHelper.headOk(cached["uhd_url"]):
					preserved = dict(cached)
					if season is not None:
						preserved["season"] = season
					if episode is not None:
						preserved["episode"] = episode
					verified[i] = preserved
					fskPreserved[i] = True
				else:
					_doc_api_fail_count[0] += 1
			else:
				_doc_api_fail_count[0] += 1
		threads = []
		for i, ep in enumerate(episodes):
			t = Thread(target=_resolve, args=((i, ep),))
			t.daemon = True
			threads.append(t)
		for batch_start in range(0, len(threads), 20):
			batch = threads[batch_start:batch_start + 20]
			for t in batch:
				t.start()
			for t in batch:
				t.join()
		fskBlockedTopics = {x for x in fskTopics if x}
		preservedCount = sum(fskPreserved)
		verified = [v for v in verified if v]
		_log(f"refresh_uhd_static: Document API: {len(verified) - preservedCount} verifiziert, {preservedCount} FSK-Cache erhalten, {_doc_api_fail_count[0]} ohne UHD/HDR-Stream oder Fehler")

		# Phase 2: EXTRA_THEMEN per MVW + HEAD-Check
		_HDR_SUFFIXES = ["_4692k_p72v16.mp4", "_2892k_p71v16.mp4"]
		extra = [t for t in _UHD_EXTRA_THEMEN if t not in graphql_topics]
		for topic in extra:
			mvw_items, _, _ = _mvw_query(channel="ZDF", topic_filter=topic, size=100, programFilter=ProgramFilter())
			extra_candidates = []
			seen_urls = set()
			for item in mvw_items:
				url_hd = item.get("stream_url_hd", "")
				if isinstance(url_hd, bytes):
					url_hd = url_hd.decode("utf-8", "replace")
				if not url_hd or "akamaihd.net" not in url_hd or url_hd in seen_urls:
					continue
				seen_urls.add(url_hd)
				title_b = item.get("title", "")
				title_s = title_b.decode("utf-8", "replace") if isinstance(title_b, bytes) else title_b
				if "audiodeskription" in title_s.lower():
					continue
				extra_candidates.append((topic, title_s, url_hd, item.get("timestamp", 0)))

			def _head_check(args):
				topic2, title2, url2, ts2 = args
				for suffix in _HDR_SUFFIXES:
					candidate = _re.sub(r"_\d+k_p\d+v\d+\.mp4$", suffix, url2)
					if candidate == url2:
						continue
					try:
						req2 = Request(candidate)
						req2.get_method = lambda: "HEAD"
						r2 = urlopen(req2, timeout=2, context=_ssl_context) if _ssl_context else urlopen(req2, timeout=2)
						if r2.getcode() == 200:
							return {"topic": topic2, "title": title2, "web_url": "", "uhd_url": candidate, "timestamp": ts2, "season": None, "episode": None}
					except Exception:
						pass
				return None

			hc_results = [None] * len(extra_candidates)

			def _hc_worker(args):
				idx2, cand = args
				hc_results[idx2] = _head_check(cand)
			hc_threads = []
			for i, cand in enumerate(extra_candidates):
				t = Thread(target=_hc_worker, args=((i, cand),))
				t.daemon = True
				hc_threads.append(t)
			for batch_start in range(0, len(hc_threads), 15):
				batch = hc_threads[batch_start:batch_start + 15]
				for t in batch:
					t.start()
				for t in batch:
					t.join()
			verified.extend(v for v in hc_results if v)
		_log("refresh_uhd_static: nach Phase 2 (%d Extra-Themen): %d Episoden gesamt" % (len(extra), len(verified)))

		# no_hdr_topics + speichern
		topics_found = set(item["topic"] for item in verified)
		no_hdr_topics = sorted(graphql_topics - topics_found - fskBlockedTopics)
		verified.sort(key=lambda x: x.get("timestamp", 0), reverse=True)

		# Schutz vor stillem Datenverlust: wenn z.B. die Document-API-Aufrufe
		# aus irgendeinem Grund auf der Box durchgehend fehlschlagen (jeder
		# einzelne Fehler wird oben in resolve_uhd_url_via_document_api()
		# lautlos verschluckt), liefert Phase 1 nichts und es bleiben nur die
		# Phase-2-Fallback-Themen (_UHD_EXTRA_THEMEN, z.B. "Die Bergretter")
		# uebrig - eine stark geschrumpfte Liste wuerde dann klaglos die gute
		# alte Datei ueberschreiben. Bei drastischem Rueckgang stattdessen
		# abbrechen, ohne zu speichern.
		if old_count >= 10 and len(verified) < old_count * 0.5:
			_log("refresh_uhd_static: ABBRUCH - nur %d Episoden (vorher %d), Datei NICHT ueberschrieben" % (len(verified), old_count))
			return 0, "Nur %d von vorher %d Episoden gefunden - ZDF-API vermutlich gestoert" % (len(verified), old_count)

		# Python 2: alle Strings zu unicode normalisieren, sonst schlägt json.dump fehl
		def _to_u(obj):
			if isinstance(obj, bytes):
				return obj.decode("utf-8", "replace")
			elif isinstance(obj, dict):
				return {_to_u(k): _to_u(v) for k, v in obj.items()}
			elif isinstance(obj, list):
				return [_to_u(i) for i in obj]
			return obj

		output = _to_u({"episodes": verified, "no_hdr_topics": no_hdr_topics})
		json_bytes = json.dumps(output, indent=2, ensure_ascii=False)
		if not isinstance(json_bytes, bytes):
			json_bytes = json_bytes.encode("utf-8")
		with open(_UHD_STATIC_PATH, "wb") as f:
			f.write(json_bytes)

		global _UHD_STATIC_DATA
		_UHD_STATIC_DATA = None
		_log("refresh_uhd_static: %d Episoden gespeichert" % len(verified))
		return len(verified), None
	except Exception as e:
		_log("refresh_uhd_static: Fehler - " + str(e))
		return 0, str(e)
