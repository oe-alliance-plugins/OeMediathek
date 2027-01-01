# -*- coding: utf-8 -*-
# downloader.py
# HTTP-Download fuer OeMediathek — laedt MP4/TS-Streams direkt auf die Festplatte

from html import unescape
from http.client import HTTPConnection, HTTPSConnection
from io import open as ioOpen
from json import dump, load
from os import makedirs, remove, rename, replace
from os.path import basename, dirname, exists, isdir, join, splitext
from re import finditer, search, sub
from shutil import which
from socket import SHUT_RDWR
from subprocess import PIPE, Popen
from threading import Thread
from time import localtime, sleep, strftime, time
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener, urlopen

try:
    from ssl import _create_unverified_context
    _ssl_context = _create_unverified_context()
except Exception:
    _ssl_context = None

SETTINGS_FILE = "/etc/enigma2/oemediathek_settings.json"
DEFAULT_SAVE_DIR = "/media/hdd/movie/OeMediathek"
_LOG_FILE = "/tmp/OeMediathek/oemediathek.log"

_ORF_USER_AGENT = "OeMediathek/1.0"


def _decode_bytes(data):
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


def _to_text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return _decode_bytes(value)
    return str(value)


def _log(msg):
    if not get_debug_logging():
        return
    line = "[OeMediathek %s] DL: %s" % (strftime("%H:%M:%S", localtime()), _to_text(msg))
    print(line)
    try:
        log_dir = dirname(_LOG_FILE)
        if not isdir(log_dir):
            makedirs(log_dir)
        with ioOpen(_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

# --------------------------------------------------------------------------
# Redirect-Handler (Behaelt Tarn-Header bei, blockiert aber falschen Host)
# --------------------------------------------------------------------------


class KeepHeadersRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newreq = HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)
        if newreq:
            if hasattr(req, "headers"):
                for key, val in req.headers.items():
                    if key.lower() not in ["host", "content-length"]:
                        newreq.add_header(key, val)
            if hasattr(req, "unredirected_hdrs"):
                for key, val in req.unredirected_hdrs.items():
                    if key.lower() not in ["host", "content-length"]:
                        newreq.add_unredirected_header(key, val)
        return newreq

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------


def load_settings():
    try:
        if exists(SETTINGS_FILE):
            with ioOpen(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def save_settings(settings):
    try:
        with ioOpen(SETTINGS_FILE, "w", encoding="utf-8") as f:
            dump(settings, f, ensure_ascii=False)
    except Exception:
        pass


OPTION_DEFAULTS = {"list_pictures": True, "mini_tv": False, "resume": False, "download_picture": False}


def getOption(name):
	return bool(load_settings().get(name, OPTION_DEFAULTS[name]))


def toggleOption(name):
	settings = load_settings()
	settings[name] = not getOption(name)
	save_settings(settings)


def getParallelDownloads():
	value = load_settings().get("parallel_downloads")
	return next((x for x in (1, 2, 3) if x == value), 1)


def setParallelDownloads(value):
	settings = load_settings()
	settings["parallel_downloads"] = value
	save_settings(settings)


def get_save_dir():
    return load_settings().get("save_dir", DEFAULT_SAVE_DIR)


def set_save_dir(path):
    s = load_settings()
    s["save_dir"] = path
    save_settings(s)


def get_auto_convert():
    return load_settings().get("auto_convert_ts", False)


def set_auto_convert(enabled):
    s = load_settings()
    s["auto_convert_ts"] = bool(enabled)
    save_settings(s)


def get_tile_wrap_lr():
    return load_settings().get("tile_wrap_lr", True)


def set_tile_wrap_lr(enabled):
    s = load_settings()
    s["tile_wrap_lr"] = bool(enabled)
    save_settings(s)


def get_serviceapp_autoconfigure():
    return load_settings().get("serviceapp_autoconfigure", True)


def set_serviceapp_autoconfigure(enabled):
    s = load_settings()
    s["serviceapp_autoconfigure"] = bool(enabled)
    save_settings(s)


def get_debug_logging():
    return load_settings().get("debug_logging", False)


def set_debug_logging(enabled):
    s = load_settings()
    s["debug_logging"] = bool(enabled)
    save_settings(s)


def get_force_exteplayer():
    return load_settings().get("force_exteplayer", False)


def set_force_exteplayer(enabled):
    s = load_settings()
    s["force_exteplayer"] = bool(enabled)
    save_settings(s)


def get_download_quality():
    return load_settings().get("download_quality", "hd")


def set_download_quality(quality):
    s = load_settings()
    s["download_quality"] = quality
    save_settings(s)


def get_download_quality_label():
    return "1080p" if get_download_quality() == "hd" else "720p"


def get_stream_quality():
    return load_settings().get("stream_quality", "ask")


def set_stream_quality(quality):
    s = load_settings()
    s["stream_quality"] = quality
    save_settings(s)


def get_stream_quality_label():
    v = get_stream_quality()
    return {"ask": "Auswahl", "hd": "1080p", "720p": "720p"}.get(v, "Auswahl")


def get_download_extra_info():
    return load_settings().get("download_extra_info", "both")


def set_download_extra_info(mode):
    s = load_settings()
    s["download_extra_info"] = mode
    save_settings(s)


def get_download_extra_info_label():
    v = get_download_extra_info()
    return {"meta": ".meta", "txt": ".txt", "both": "Beide"}.get(v, "Beide")


def get_live_tv_background():
    return load_settings().get("live_tv_background", True)


def set_live_tv_background(enabled):
    s = load_settings()
    s["live_tv_background"] = bool(enabled)
    save_settings(s)


def get_download_subfolder():
    return load_settings().get("download_subfolder", False)


def set_download_subfolder(enabled):
    s = load_settings()
    s["download_subfolder"] = bool(enabled)
    save_settings(s)


def write_info_txt(filepath, title, description=None, duration=None, topic=None):
    """Schreibt eine .txt Datei mit Sendungsinfos neben die Download-Datei."""
    try:
        txt_path = splitext(filepath)[0] + ".txt"

        def _dec(v):
            return _to_text(v)
        lines = []
        t = _dec(title)
        if t:
            lines.append(t)
        d = _dec(description)
        if d:
            lines.append(d)
        dur = _dec(duration)
        if dur:
            lines.append("Laufzeit: " + dur)
        top = _dec(topic)
        if top and top.lower() != t.lower():
            lines.append("Sendung: " + top)
        if lines:
            with ioOpen(txt_path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(lines))
    except Exception:
        pass


def write_meta(filepath, title, description=None, duration=None):
    """Schreibt eine Enigma2 .meta Datei neben die Download-Datei (Datum, Titel, Beschreibung)."""
    try:
        meta_path = filepath + ".meta"

        def _dec(v):
            return _to_text(v)
        display_name = splitext(basename(filepath))[0]
        desc_str = _dec(description)
        ts = int(time())
        dur_secs = 0
        dur_str = _dec(duration)
        if dur_str:
            parts = dur_str.strip().split(":")
            try:
                if len(parts) == 3:
                    dur_secs = int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
                elif len(parts) == 2:
                    dur_secs = int(parts[0]) * 60 + int(parts[1])
            except (ValueError, IndexError):
                pass
        pts_len = dur_secs * 90000
        lines = [
            "1:0:0:0:0:0:0:0:0:0:",
            display_name,
            desc_str,
            str(ts),
            "",
            str(pts_len) if pts_len else "0",
            "0",
            "",
            "0",
        ]
        with ioOpen(meta_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except Exception:
        pass


class SubtitleHelper:
	def getMode(self):
		mode = load_settings().get("subtitle_mode", "off")
		return mode if mode in ("off", "embed", "sidecar") else "off"

	def setMode(self, mode):
		settings = load_settings()
		settings["subtitle_mode"] = mode
		save_settings(settings)

	def getModeLabel(self):
		return {"off": "Aus", "embed": "MP4", "sidecar": ".srt"}[self.getMode()]

	def parseTime(self, value):
		match = search(r"^(?:(\d+):)?(\d{2}):(\d{2})[.,](\d+)$", value)
		if match is None:
			return None
		hours, minutes, seconds, fraction = match.groups()
		return int(hours or 0) * 3600000 + int(minutes) * 60000 + int(seconds) * 1000 + int((fraction + "000")[:3])

	def formatTime(self, milliseconds):
		hours, remainder = divmod(max(0, milliseconds), 3600000)
		minutes, remainder = divmod(remainder, 60000)
		seconds, milliseconds = divmod(remainder, 1000)
		return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"

	def cleanText(self, text):
		text = sub(r"<(?:\w+:)?br\b[^>]*>", "\n", text)
		text = unescape(sub(r"<[^>]+>", "", text))
		return sub(r"\s*\n\s*", "\n", text).strip()

	def formatSrt(self, entries, offset=0):
		if not entries:
			return None
		return "\n\n".join(f"{index}\n{self.formatTime(begin - offset)} --> {self.formatTime(end - offset)}\n{text}" for index, (begin, end, text) in enumerate(entries, 1)) + "\n"

	def ttmlToSrt(self, text):
		entries = []
		for match in finditer(r"<(?:\w+:)?p\b([^>]*)>([\s\S]*?)</(?:\w+:)?p\s*>", _to_text(text)):
			attributes, body = match.groups()
			beginMatch = search(r"\bbegin\s*=\s*(['\"])(.*?)\1", attributes)
			endMatch = search(r"\bend\s*=\s*(['\"])(.*?)\1", attributes)
			if beginMatch is None or endMatch is None:
				continue
			begin = self.parseTime(beginMatch.group(2))
			end = self.parseTime(endMatch.group(2))
			cue = self.cleanText(body)
			if begin is not None and end is not None and end > begin and cue:
				entries.append((begin, end, cue))
		# ZDF/ARD TTML may use a broadcast clock starting at ten hours.
		offset = 36000000 if entries and entries[0][0] >= 32400000 else 0
		return self.formatSrt(entries, offset)

	def vttToSrt(self, text):
		lines = _to_text(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
		entries = []
		index = 0
		while index < len(lines):
			match = search(r"^\s*(\S+)\s+-->\s+(\S+)", lines[index])
			index += 1
			if match is None:
				continue
			begin, end = (self.parseTime(value) for value in match.groups())
			cueLines = []
			while index < len(lines) and lines[index].strip():
				cueLines.append(lines[index])
				index += 1
			cue = self.cleanText("\n".join(cueLines))
			if begin is not None and end is not None and end > begin and cue:
				entries.append((begin, end, cue))
		return self.formatSrt(entries)

	def fetchSrt(self, download):
		response = None
		try:
			request = Request(download.subtitleUrl, headers={"User-Agent": _ORF_USER_AGENT})
			handlers = [KeepHeadersRedirectHandler()]
			if _ssl_context:
				handlers.append(HTTPSHandler(context=_ssl_context))
			response = build_opener(*handlers).open(request, timeout=15)
			download.response = response
			if download._cancelled:
				return None
			text = _decode_bytes(response.read())
			if download._cancelled:
				return None
			return self.vttToSrt(text) if "WEBVTT" in text[:20].upper() else self.ttmlToSrt(text)
		except Exception as error:
			_log(f"Untertitel: Laden/Konvertieren fehlgeschlagen: {error}")
			return None
		finally:
			download.response = None
			if response is not None:
				try:
					response.close()
				except Exception:
					pass

	def muxIntoMp4(self, download, srtText):
		srtPath = f"{download.filepath}.tmp.srt"
		tempPath = f"{download.filepath}.tmp.mux.mp4"
		try:
			ffmpeg = which("ffmpeg")
			if not ffmpeg or download._cancelled:
				return False
			with open(srtPath, "wb") as stream:
				stream.write(_to_text(srtText).encode("utf-8"))
			command = [
				ffmpeg, "-y", "-i", download.filepath, "-i", srtPath,
				"-map", "0:v", "-map", "0:a", "-map", "1",
				"-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text",
				"-disposition:s:0", "default", "-metadata:s:s:0", "language=ger", tempPath
			]
			process = Popen(command, stdout=PIPE, stderr=PIPE)
			download.subtitleProcess = process
			if download._cancelled:
				process.kill()
			_, errorOutput = process.communicate()
			if process.returncode != 0 or not exists(tempPath):
				_log(f"Untertitel: ffmpeg fehlgeschlagen: {_decode_bytes(errorOutput).strip()}")
				return False
			if download._cancelled:
				return False
			# Replace atomically; an unsuccessful mux must never delete the video.
			replace(tempPath, download.filepath)
			return True
		except Exception as error:
			_log(f"Untertitel: Einbetten fehlgeschlagen: {error}")
			return False
		finally:
			download.subtitleProcess = None
			for path in (srtPath, tempPath):
				try:
					remove(path)
				except OSError:
					pass

	def writeSidecar(self, videoPath, srtText):
		try:
			srtPath = f"{splitext(videoPath)[0]}.srt"
			with open(srtPath, "wb") as stream:
				stream.write(_to_text(srtText).encode("utf-8"))
			_log(f"Untertitel: separate Datei geschrieben: {srtPath}")
			return True
		except Exception as error:
			_log(f"Untertitel: Schreiben der .srt fehlgeschlagen: {error}")
			return False

	def process(self, download):
		mode = self.getMode()
		if not download.subtitleUrl or mode == "off" or download._cancelled:
			return
		srtText = self.fetchSrt(download)
		if not srtText or download._cancelled:
			return
		if mode == "embed" and not get_auto_convert() and splitext(download.filepath)[1].lower() == ".mp4":
			download.subtitleMuxing = True
			try:
				if self.muxIntoMp4(download, srtText):
					_log("Untertitel: erfolgreich eingebettet")
					return
			finally:
				download.subtitleMuxing = False
			_log("Untertitel: Einbetten fehlgeschlagen, schreibe .srt als Ersatz")
		if not download._cancelled:
			self.writeSidecar(download.filepath, srtText)


subtitleHelper = SubtitleHelper()


def convert_mp4_to_ts(mp4_path, on_done=None, on_error=None):
    """Konvertiert mp4_path verlustfrei zu .ts (ffmpeg -c copy) in einem Background-Thread."""
    mp4_path = _to_text(mp4_path)

    def _run():
        ts_path = splitext(mp4_path)[0] + ".ts"
        try:
            _log("ffmpeg Start: %s" % mp4_path)
            cmd = ["ffmpeg", "-y", "-i", mp4_path, "-c", "copy", ts_path]
            proc = Popen(
                cmd,
                stdout=PIPE,
                stderr=PIPE,
            )
            _out, _err = proc.communicate()
            if proc.returncode != 0:
                err_str = _err.decode("utf-8", "replace") if _err else ""
                err_tail = "\n".join(err_str.strip().splitlines()[-5:])
                raise Exception("ffmpeg Fehler (Code %d): %s" % (proc.returncode, err_tail))
            try:
                remove(mp4_path)
            except Exception:
                pass
            try:
                mp4_meta = mp4_path + ".meta"
                if exists(mp4_meta):
                    rename(mp4_meta, ts_path + ".meta")
            except Exception:
                pass
            _log("ffmpeg Fertig: %s" % ts_path)
            if on_done:
                on_done(ts_path)
        except Exception as e:
            _log("ffmpeg Fehler: %s — %s" % (mp4_path, str(e)))
            try:
                if exists(ts_path):
                    remove(ts_path)
            except Exception:
                pass
            if on_error:
                on_error(str(e))
    t = Thread(target=_run)
    t.daemon = True
    t.start()

# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------


def _sanitize(text):
	text = _to_text(text)
	for character in '\\/:*?"<>|\x00':
		text = text.replace(character, "_")
	return " ".join(text.split()).strip(" .")


def _make_filename(title, url, topic=None):
	# m3u8 Playlisten werden als Enigma2-freundliche .ts Datei gespeichert
	url = _to_text(url)
	title = _to_text(title)
	topic = _to_text(topic)
	ext = ".ts" if url.split("?")[0].lower().endswith((".m3u8", ".m3u")) else ".mp4"
	safeTitle = _sanitize(title) or "download"
	if topic:
		safeTopic = _sanitize(topic)
		if safeTopic and safeTopic.lower() != safeTitle.lower():
			combined = f"{safeTopic} - {safeTitle}"
		else:
			combined = safeTitle
	else:
		combined = safeTitle
	# Unicode can use four bytes per character. Leave room for suffixes and sidecars.
	fileName = combined[:100].encode("utf-8")[:200].decode("utf-8", "ignore")
	return f"{fileName}{ext}"


def get_content_length(url):
    try:
        req = Request(url)
        req.add_header("User-Agent", _ORF_USER_AGENT)
        req.add_header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
        req.add_header("Accept-Language", "de-DE,de;q=0.9,en-AT;q=0.8,en;q=0.7")
        req.get_method = lambda: "HEAD"

        handlers = [KeepHeadersRedirectHandler()]
        if _ssl_context:
            handlers.append(HTTPSHandler(context=_ssl_context))
        opener = build_opener(*handlers)

        resp = opener.open(req, timeout=10)
        try:
            length = resp.headers.get("Content-Length") or resp.info().get("Content-Length")
            if length:
                return int(length)
        finally:
            try:
                resp.close()
            except Exception:
                pass
    except Exception:
        pass
    return 0


def format_size(size_bytes):
    if size_bytes <= 0:
        return "unbekannte Größe"
    if size_bytes >= 1024 * 1024 * 1024:
        return "%.1f GB" % (size_bytes / 1024.0 / 1024.0 / 1024.0)
    if size_bytes >= 1024 * 1024:
        return "%.0f MB" % (size_bytes / 1024.0 / 1024.0)
    return "%.0f KB" % (size_bytes / 1024.0)

# --------------------------------------------------------------------------
# Keep-Alive-Fetcher fuer HLS-Segment-Downloads
# --------------------------------------------------------------------------
# build_opener(...).open(...) baut bei jedem Aufruf eine komplett neue
# TCP+TLS-Verbindung auf. Auf der schwachen ARM-CPU der VU+ Uno 4K SE
# (Software-TLS) dominiert der Handshake pro Segment die gesamte
# Downloadzeit - gemessen: 16 HLS-Segmente (107MB) brauchten 22.6s mit je
# einer neuen Verbindung, nur 5.3s mit einer wiederverwendeten Verbindung
# (4-5x schneller, reine CPU-Ersparnis, keine zusaetzliche Bandbreite).
# httplib/http.client-HTTPSConnection-Objekte sind nicht parallel
# benutzbar - deshalb eine eigene Connection PRO WORKER-SLOT statt ein
# global geteilter Pool, jede Connection wird nur sequenziell von genau
# einem Worker-Thread benutzt.
# --------------------------------------------------------------------------


class _KeepAliveFetcher(object):

    def __init__(self, headers):
        self._headers = headers
        self._conns = {}  # slot -> (scheme, host, HTTPSConnection/HTTPConnection)

    def fetch(self, url, slot, timeout=30, retries=3, max_redirects=5):
        last_exc = None
        for attempt in range(retries):
            try:
                cur_url = url
                for _ in range(max_redirects):
                    parsed = urlparse(cur_url)
                    path = parsed.path + ("?" + parsed.query if parsed.query else "")
                    conn = self._get_conn(slot, parsed.scheme, parsed.netloc, timeout)
                    conn.request("GET", path, headers=self._headers)
                    resp = conn.getresponse()
                    if resp.status in (301, 302, 303, 307, 308):
                        # Manche CDNs (z.B. ORF apasfiis, Varnish-Reverse-Proxy) leiten
                        # JEDEN Segment-Request per 301 um - Redirect-Body verwerfen und
                        # demselben Slot folgen, damit Connection-Reuse erhalten bleibt.
                        location = resp.getheader("Location") or resp.getheader("location")
                        resp.read()
                        if not location:
                            raise Exception("HTTP %d ohne Location fuer %s" % (resp.status, cur_url))
                        cur_url = urljoin(cur_url, location)
                        continue
                    data = resp.read()
                    if resp.status >= 400:
                        raise Exception("HTTP %d fuer %s" % (resp.status, cur_url))
                    return data
                raise Exception("Zu viele Redirects fuer %s" % url)
            except Exception as e:
                last_exc = e
                self._drop_conn(slot)
                if attempt < retries - 1:
                    sleep(0.5)
        raise last_exc

    def _get_conn(self, slot, scheme, host, timeout):
        cached = self._conns.get(slot)
        if cached and cached[0] == scheme and cached[1] == host:
            return cached[2]
        if cached:
            try:
                cached[2].close()
            except Exception:
                pass
        if scheme == "https":
            conn = HTTPSConnection(host, timeout=timeout, context=_ssl_context)
        else:
            conn = HTTPConnection(host, timeout=timeout)
        self._conns[slot] = (scheme, host, conn)
        return conn

    def _drop_conn(self, slot):
        cached = self._conns.pop(slot, None)
        if cached:
            try:
                cached[2].close()
            except Exception:
                pass

    def close_all(self):
        for cached in self._conns.values():
            try:
                cached[2].close()
            except Exception:
                pass
        self._conns.clear()


# --------------------------------------------------------------------------
# Download
# --------------------------------------------------------------------------

class HlsHelper:
	def selectVariant(self, manifest, baseUrl):
		lines = _to_text(manifest).splitlines()
		variants = []
		for index, line in enumerate(lines):
			if not line.strip().startswith("#EXT-X-STREAM-INF:"):
				continue
			uri = next((x.strip() for x in lines[index + 1:] if x.strip() and not x.strip().startswith("#")), None)
			if uri:
				bandwidth = search(r"(?:[:,])BANDWIDTH=(\d+)", line)
				height = search(r"RESOLUTION=\d+x(\d+)", line)
				codecs = search(r'CODECS="([^"]*)"', line)
				audio = search(r'AUDIO="([^"]*)"', line)
				variants.append({
					"url": urljoin(baseUrl, uri), "height": int(height.group(1)) if height else 0,
					"bandwidth": int(bandwidth.group(1)) if bandwidth else 0, "codecs": codecs.group(1).lower() if codecs else "",
					"audioGroup": audio.group(1) if audio else None
				})
		if not variants:
			return None, None
		pool = [x for x in variants if "avc1" in x["codecs"]] or variants
		if get_download_quality() == "720p":
			pool = [x for x in pool if 0 < x["height"] <= 720] or pool
		best = max(pool, key=lambda x: (x["height"], x["bandwidth"]))
		audioUrl = None
		if best["audioGroup"]:
			for line in lines:
				if not line.strip().startswith("#EXT-X-MEDIA:") or "TYPE=AUDIO" not in line:
					continue
				group = search(r'GROUP-ID="([^"]*)"', line)
				uri = search(r'URI="([^"]*)"', line)
				if group and group.group(1) == best["audioGroup"] and uri:
					if audioUrl is None or "DEFAULT=YES" in line:
						audioUrl = urljoin(baseUrl, uri.group(1))
					if "DEFAULT=YES" in line:
						break
		return best["url"], audioUrl

	def parseMedia(self, manifest, baseUrl):
		lines = _to_text(manifest).splitlines()
		ranges = []
		nextOffset = {}
		isFmp4 = False
		pendingRange = None
		for line in lines:
			line = line.strip()
			if line.startswith("#EXT-X-MAP:"):
				isFmp4 = True
				uri = search(r'URI="([^"]*)"', line)
				byteRange = search(r'BYTERANGE="(\d+)(?:@(\d+))?"', line)
				if not uri:
					continue
				url = urljoin(baseUrl, uri.group(1))
				start = int(byteRange.group(2) or 0) if byteRange else None
				length = int(byteRange.group(1)) if byteRange else None
			elif line.startswith("#EXT-X-BYTERANGE:"):
				pendingRange = search(r"#EXT-X-BYTERANGE:(\d+)(?:@(\d+))?", line)
				if pendingRange is None:
					raise ValueError("Ungültiger HLS-Bytebereich")
				continue
			elif line and not line.startswith("#"):
				url = urljoin(baseUrl, line)
				length = int(pendingRange.group(1)) if pendingRange else None
				start = int(pendingRange.group(2)) if pendingRange and pendingRange.group(2) else nextOffset.get(url, 0) if pendingRange else None
				pendingRange = None
				isFmp4 = isFmp4 or urlparse(url).path.lower().endswith((".mp4", ".m4s", ".m4v", ".m4a"))
			else:
				continue
			if length is not None:
				if length <= 0:
					raise ValueError("Ungültige HLS-Bytelänge")
				nextOffset[url] = start + length
			ranges.append((url, start, length))
		contiguous = bool(ranges)
		expected = 0
		for url, start, length in ranges:
			if url != ranges[0][0] or start != expected or length is None:
				contiguous = False
				break
			expected += length
		return {
			"isFmp4": isFmp4, "ranges": ranges, "contiguous": contiguous,
			"singleUrl": ranges[0][0] if contiguous else None, "totalBytes": sum(x[2] for x in ranges if x[2] is not None)
		}


hlsHelper = HlsHelper()


class Downloader(object):
	CHUNK_SIZE = 256 * 1024

	def __init__(self, url, title, topic=None, description=None, duration=None, target_dir=None, on_progress=None, on_done=None, on_error=None, subtitleUrl=None, usedNames=()):
		# ORF _episodes: Q-Varianten gesperrt, QXA funktioniert
		url = _to_text(url)
		if "apasfiis.sf.apa.at" in url and "_episodes" in url:
			url = sub(r'_Q[^./]+\.mp4', '_QXA.mp4', url)
		self.url = _to_text(url)
		self.title = _to_text(title)
		self.description = _to_text(description)
		self.duration = _to_text(duration)
		self.topic = _to_text(topic)
		self.subtitleUrl = _to_text(subtitleUrl)
		self.subtitleMuxing = False
		self.subtitleProcess = None
		self.hlsProcess = None
		self.on_progress = on_progress
		self.on_done = on_done
		self.on_error = on_error

		self._cancelled = False
		self._thread = None
		self._downloaded = 0
		self._total = 0
		self.response = None

		save_dir = _to_text(target_dir or get_save_dir())
		makedirs(save_dir, exist_ok=True)
		filename = _make_filename(title, url, topic=topic)
		base, ext = splitext(filename)
		candidate = join(save_dir, filename)
		counter = 1
		# usedNames: names without extension of the running downloads, their files may not exist yet.
		while exists(candidate) or splitext(candidate)[0] in usedNames:
			candidate = join(save_dir, "%s_%d%s" % (base, counter, ext))
			counter += 1
		self.filepath = candidate

	def start(self):
		"""Startet den Download in einem Background-Thread."""
		self._thread = Thread(target=self._run)
		self._thread.daemon = True
		self._thread.start()

	def cancel(self):
		"""Interrupt an active socket read before closing the Python 3 buffer."""
		self._cancelled = True
		for process in (self.subtitleProcess, self.hlsProcess):
			if process is not None:
				try:
					process.kill()
				except OSError:
					pass
		response = self.response
		if response is not None:
			# BufferedReader.close() can wait for the reading thread's lock in Py3.
			# shutdown wakes that read before close tries to acquire the same lock.
			try:
				socket = response.fp.raw._sock
				socket.shutdown(SHUT_RDWR)
			except (AttributeError, OSError):
				pass

			def closeResponse():
				try:
					response.close()
				except Exception:
					pass

			# Some socket implementations keep read() blocked even after shutdown.
			# Closing its buffer must never wait on the Enigma2 event loop.
			Thread(target=closeResponse, daemon=True).start()

	def _download_hls_parallel(self, workers=4):
		"""Laedt HLS-Segmente parallel (workers gleichzeitig) und muxiert Audio+Video mit ffmpeg."""
		from urllib.parse import urljoin

		try:
			_fetch_opener = build_opener(HTTPSHandler(context=_ssl_context)) if _ssl_context else None
		except Exception:
			_fetch_opener = None

		def fetch(url, retries=4):
			for attempt in range(retries):
				try:
					r = Request(url)
					r.add_header("User-Agent", _ORF_USER_AGENT)
					if _fetch_opener:
						return _fetch_opener.open(r, timeout=30).read()
					return urlopen(r, timeout=30).read()
				except Exception:
					if attempt < retries - 1:
						sleep(2 ** attempt)
					else:
						raise

		def get_segments(playlist_url):
			data = fetch(playlist_url).decode("utf-8", "ignore")
			return [urljoin(playlist_url, x.strip()) for x in data.splitlines() if x.strip() and not x.strip().startswith("#")]

		# Master-Playlist auswerten
		master = fetch(self.url).decode("utf-8", "ignore")
		lines = master.splitlines()
		audio_url, best_bw, best_video_url, best_stream_inf = None, -1, None, None
		i = 0
		while i < len(lines):
			if lines[i].startswith("#EXT-X-STREAM-INF"):
				bw_m = search(r"BANDWIDTH=(\d+)", lines[i])
				bw = int(bw_m.group(1)) if bw_m else 0
				for j in range(i + 1, len(lines)):
					v = lines[j].strip()
					if v and not v.startswith("#"):
						if bw > best_bw:
							best_bw, best_video_url = bw, urljoin(self.url, v)
							best_stream_inf = lines[i]
						break
			i += 1

		# Nur den Default-Audio-Track der passenden Gruppe verwenden.
		# ORF hat mehrere Audio-Tracks (Standard, Audiodeskription) — ohne Filterung
		# wird der letzte Eintrag genommen, was die Audiodeskription sein kann.
		audio_group_m = search(r'AUDIO="([^"]+)"', best_stream_inf or '')
		audio_group = audio_group_m.group(1) if audio_group_m else None
		for line in lines:
			if line.startswith("#EXT-X-MEDIA") and "TYPE=AUDIO" in line:
				if audio_group and ('GROUP-ID="%s"' % audio_group) not in line:
					continue
				if "DEFAULT=YES" not in line:
					continue
				m = search(r'URI="([^"]+)"', line)
				if m:
					audio_url = urljoin(self.url, m.group(1))
		if not best_video_url:
			best_video_url = self.url

		video_segs = get_segments(best_video_url)
		audio_segs = get_segments(audio_url) if audio_url else []
		_log("ORF parallel: %d Video + %d Audio Segmente, %d workers" % (len(video_segs), len(audio_segs), workers))

		fp = self.filepath if isinstance(self.filepath, str) else self.filepath.decode("utf-8", "replace")
		vid_tmp = fp + ".vid.tmp"
		aud_tmp = fp + ".aud.tmp"
		self._total = 0
		self._downloaded = 0
		self._muxing = False
		self._total_segs = len(video_segs) + len(audio_segs)
		self._segs_done = 0

		# Eine Connection pro Worker-Slot, wiederverwendet ueber alle Batches
		# UND ueber Video- und Audio-Download hinweg (meist derselbe Host) -
		# vermeidet den TLS-Handshake pro Segment, siehe Klassen-Docstring.
		keepalive = _KeepAliveFetcher({"User-Agent": _ORF_USER_AGENT})

		def download_batched(segs, out_path):
			with open(out_path, "wb") as f:
				for start in range(0, len(segs), workers):
					if self._cancelled:
						return
					batch = segs[start:start + workers]
					results = [None] * len(batch)
					errors = []

					def _worker(url, idx):
						try:
							results[idx] = keepalive.fetch(url, idx)
						except Exception as e:
							errors.append(e)

					threads = [Thread(target=_worker, args=(url, idx)) for idx, url in enumerate(batch)]
					for t in threads:
						t.start()
					for t in threads:
						t.join()
					if errors:
						raise errors[0]
					for data in results:
						if data:
							f.write(data)
							self._downloaded += len(data)
							self._segs_done += 1
							if self.on_progress:
								self.on_progress(self._downloaded, 0)

		try:
			download_batched(video_segs, vid_tmp)
			if self._cancelled:
				for p in (vid_tmp,):
					try:
						remove(p)
					except Exception:
						pass
				return

			if audio_segs:
				download_batched(audio_segs, aud_tmp)
				if self._cancelled:
					for p in (vid_tmp, aud_tmp):
						try:
							remove(p)
						except Exception:
							pass
					return
				cmd = ["ffmpeg", "-y", "-i", vid_tmp, "-i", aud_tmp, "-c", "copy", "-f", "mpegts", fp]
				self._muxing = True
				proc = Popen(cmd, stdout=PIPE, stderr=PIPE)
				_out, err = proc.communicate()
				self._muxing = False
				for p in (vid_tmp, aud_tmp):
					try:
						remove(p)
					except Exception:
						pass
				if proc.returncode != 0:
					raise Exception("ffmpeg Mux Fehler (Code %d): %s" % (proc.returncode, _decode_bytes(err[-300:])))
			else:
				rename(vid_tmp, fp)
			_log("ORF parallel fertig: %s" % fp)
		finally:
			keepalive.close_all()

	def readManifest(self, opener, url):
		request = Request(url, headers={"User-Agent": _ORF_USER_AGENT})
		response = opener.open(request, timeout=30)
		self.response = response
		try:
			return "" if self._cancelled else _decode_bytes(response.read())
		finally:
			self.response = None
			response.close()

	def _download_m3u8(self, opener, url):
		"""Stream HLS/CMAF in bounded chunks and retain separate audio tracks."""
		manifest = self.readManifest(opener, url)
		if self._cancelled:
			return
		audioUrl = None
		if "#EXT-X-STREAM-INF:" in manifest:
			videoUrl, audioUrl = hlsHelper.selectVariant(manifest, url)
			if not videoUrl:
				raise ValueError("Keine Videosegmente im Stream gefunden")
			manifest = self.readManifest(opener, videoUrl)
		else:
			videoUrl = url
		video = hlsHelper.parseMedia(manifest, videoUrl)
		if not video["ranges"]:
			if self._cancelled:
				return
			raise ValueError("Keine Videosegmente im Stream gefunden")
		audio = hlsHelper.parseMedia(self.readManifest(opener, audioUrl), audioUrl) if audioUrl else None
		if audio is not None and not audio["ranges"]:
			raise ValueError("Keine Audiosegmente im Stream gefunden")
		if video["isFmp4"] or audio:
			self.downloadCmaf(opener, video, audio)
		else:
			self.downloadClassicTs(opener, video)

	def downloadCmaf(self, opener, video, audio):
		videoPath = f"{self.filepath}.vid.tmp"
		audioPath = f"{self.filepath}.aud.tmp" if audio else None
		self._total = video["totalBytes"] + (audio["totalBytes"] if audio else 0)
		self._downloaded = 0
		self._muxing = False
		try:
			self.streamHlsMediaToFile(opener, video, videoPath)
			if self._cancelled:
				return
			if audio:
				self.streamHlsMediaToFile(opener, audio, audioPath)
			if self._cancelled:
				return
			ffmpeg = which("ffmpeg")
			if not ffmpeg:
				raise RuntimeError("ffmpeg für HLS-Mux nicht gefunden")
			if get_auto_convert():
				muxArgs = ["-f", "mpegts"]
			else:
				self.switchFilepathExt(".mp4")
				muxArgs = ["-movflags", "+faststart"]
			command = [ffmpeg, "-y", "-i", videoPath]
			if audio:
				command += ["-i", audioPath, "-map", "0:v:0", "-map", "1:a:0"]
			command += ["-c", "copy"] + muxArgs + [self.filepath]
			self._muxing = True
			process = Popen(command, stdout=PIPE, stderr=PIPE)
			self.hlsProcess = process
			if self._cancelled:
				process.kill()
			_, errorOutput = process.communicate()
			if not self._cancelled and (process.returncode != 0 or not exists(self.filepath)):
				errorTail = "\n".join(_decode_bytes(errorOutput).strip().splitlines()[-5:])
				raise RuntimeError(f"ffmpeg Mux Fehler (Code {process.returncode}): {errorTail}")
		finally:
			self.hlsProcess = None
			self._muxing = False
			for path in (videoPath, audioPath):
				if path:
					try:
						remove(path)
					except OSError:
						pass

	def streamHlsMediaToFile(self, opener, media, outputPath):
		with open(outputPath, "wb") as stream:
			if media["contiguous"]:
				self.streamRangeToFile(opener, media["singleUrl"], stream, 0, media["totalBytes"])
				return
			for url, start, length in media["ranges"]:
				if self._cancelled:
					return
				if start is not None and length is not None:
					self.streamRangeToFile(opener, url, stream, start, length)
				else:
					self.streamFullToFile(opener, url, stream)

	def streamRangeToFile(self, opener, url, stream, start, length):
		end = start + length - 1
		position = start
		attempts = 0
		while position <= end and not self._cancelled:
			request = Request(url, headers={"User-Agent": _ORF_USER_AGENT, "Range": f"bytes={position}-{end}"})
			response = opener.open(request, timeout=35)
			self.response = response
			try:
				if response.getcode() == 206:
					contentRange = response.headers.get("Content-Range", "")
					match = search(r"^bytes (\d+)-(\d+)/", contentRange)
					if contentRange and (not match or int(match.group(1)) != position):
						raise ValueError("Ungültiger Content-Range im HLS-Stream")
				elif response.getcode() == 200:
					# Servers may ignore Range. Discard the prefix in bounded chunks.
					skip = position
					while skip and not self._cancelled:
						chunk = response.read(min(self.CHUNK_SIZE, skip))
						if not chunk:
							raise OSError("HLS-Stream endet vor dem angeforderten Bytebereich")
						skip -= len(chunk)
				else:
					raise OSError(f"HTTP {response.getcode()} beim HLS-Download")
				while position <= end and not self._cancelled:
					try:
						chunk = response.read(min(self.CHUNK_SIZE, end - position + 1))
					except Exception as error:
						if self._cancelled:
							return
						if "timed out" not in str(error).lower():
							raise
						break
					if not chunk:
						break
					stream.write(chunk)
					position += len(chunk)
					self._downloaded += len(chunk)
					if self.on_progress:
						self.on_progress(self._downloaded, self._total)
			finally:
				self.response = None
				response.close()
			if position <= end and not self._cancelled:
				attempts += 1
				if attempts > 5:
					raise OSError(f"Verbindung wiederholt abgebrochen ({url})")
				sleep(1)

	def streamFullToFile(self, opener, url, stream):
		request = Request(url, headers={"User-Agent": _ORF_USER_AGENT})
		response = opener.open(request, timeout=30)
		self.response = response
		received = 0
		try:
			expected = int(response.headers.get("Content-Length") or 0)
			while not self._cancelled:
				chunk = response.read(self.CHUNK_SIZE)
				if not chunk:
					break
				stream.write(chunk)
				received += len(chunk)
				self._downloaded += len(chunk)
				if self.on_progress:
					self.on_progress(self._downloaded, self._total)
			if not self._cancelled and expected and received < expected:
				raise OSError("HLS-Segment unvollständig (Verbindung vorzeitig beendet)")
		finally:
			self.response = None
			response.close()

	def downloadClassicTs(self, opener, video):
		self._total = 0
		self._downloaded = 0
		self.streamHlsMediaToFile(opener, video, self.filepath)

	def switchFilepathExt(self, extension):
		base = splitext(_to_text(self.filepath))[0]
		candidate = f"{base}{extension}"
		counter = 1
		while exists(candidate):
			candidate = f"{base}_{counter}{extension}"
			counter += 1
		self.filepath = candidate
		return candidate

	def _run(self):
		resp = None
		try:
			_log("Start: %s" % self.title)
			makedirs(dirname(self.filepath), exist_ok=True)

			handlers = [KeepHeadersRedirectHandler()]
			if _ssl_context:
				handlers.append(HTTPSHandler(context=_ssl_context))
			opener = build_opener(*handlers)

			is_m3u8 = self.url.split("?")[0].lower().endswith((".m3u8", ".m3u"))

			if is_m3u8 and "apasfiis.sf.apa.at" in self.url:
				# ORF HLS: parallele Segment-Downloads (umgeht CDN-Drosselung pro Verbindung)
				self._download_hls_parallel(workers=4)
			elif is_m3u8:
				self._download_m3u8(opener, self.url)
			else:
				# Standard MP4-Download
				def _open_mp4(offset):
					req = Request(self.url)
					req.add_header("User-Agent", _ORF_USER_AGENT)
					req.add_header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
					req.add_header("Accept-Language", "de-DE,de;q=0.9,en-AT;q=0.8,en;q=0.7")
					if offset:
						req.add_header("Range", "bytes=%d-" % offset)
					# Allow slow sources 35 seconds per socket operation, as upstream.
					# User cancellation interrupts the active response independently.
					return opener.open(req, timeout=35)

				resp = _open_mp4(0)
				self.response = resp

				total = 0
				try:
					length = resp.headers.get("Content-Length") or resp.info().get("Content-Length")
					if length:
						total = int(length)
				except Exception:
					pass

				downloaded = 0
				reconnects = 0
				reconnect_pos = 0
				MAX_RECONNECTS = 5
				with open(self.filepath, "wb", 1024 * 1024) as f:
					while not self._cancelled:
						reconnect_msg = None
						try:
							chunk = resp.read(self.CHUNK_SIZE)
						except Exception as e:
							if self._cancelled:
								break
							# Bei HTTPS landet ein Read-Timeout je nach Python-/SSL-
							# Version als socket.timeout ODER als ssl.SSLError -
							# ssl.SSLError ist KEIN Subtyp von socket.timeout, daher
							# hier ueber die Meldung statt die exakte Klasse pruefen.
							if "timed out" not in str(e).lower():
								raise
							# Nach einem Read-Timeout nicht auf demselben Socket
							# weiterlesen: per Range ab der wirklich geschriebenen
							# Position fortsetzen, damit keine gepufferten Bytes fehlen.
							reconnect_msg = "Verbindung abgebrochen (keine Daten mehr empfangen)"
						else:
							if not chunk:
								if not (total and downloaded < total):
									break
								# Sauberer EOF vor Content-Length ist unvollstaendig;
								# die fehlenden Bytes ueber eine neue Verbindung holen.
								reconnect_msg = "Download unvollständig (Verbindung vorzeitig beendet)"
						if reconnect_msg:
							try:
								resp.close()
							except Exception:
								pass
							new_resp = None
							while new_resp is None and not self._cancelled:
								if reconnects >= MAX_RECONNECTS:
									raise Exception(reconnect_msg)
								reconnects += 1
								_log("Download-Reconnect %d/%d ab Byte %d: %s" % (reconnects, MAX_RECONNECTS, downloaded, self.title))
								sleep(1)
								if self._cancelled:
									break
								try:
									new_resp = _open_mp4(downloaded)
								except Exception:
									new_resp = None
							if self._cancelled:
								break
							reconnect_pos = downloaded
							resp = new_resp
							self.response = resp
							if resp.getcode() != 206:
								# Server ignoriert Range: mit der vollstaendigen
								# Antwort neu beginnen, statt Daten doppelt anzuhängen.
								f.seek(0)
								f.truncate()
								downloaded = 0
								reconnect_pos = 0
							continue
						if reconnects and downloaded - reconnect_pos >= 4 * 1024 * 1024:
							# Nach stabiler Verbindung gelegentliche Aussetzer
							# nicht ueber den ganzen Download aufsummieren.
							reconnects = 0
						f.write(chunk)
						downloaded += len(chunk)
						self._downloaded = downloaded
						self._total = total
						if self.on_progress:
							self.on_progress(downloaded, total)
				try:
					resp.close()
				except Exception:
					pass
				self.response = None

			subtitleHelper.process(self)
			if self._cancelled:
				try:
					remove(self.filepath)
				except Exception:
					pass
				_log("Abgebrochen: %s" % self.title)
				if self.on_error:
					self.on_error("Abgebrochen")
			else:
				extra_info = get_download_extra_info()
				if extra_info in ("txt", "both"):
					write_info_txt(self.filepath, self.title, self.description, self.duration, self.topic)
				if extra_info in ("meta", "both"):
					write_meta(self.filepath, self.title, self.description, self.duration)
				_log("Fertig: %s" % self.title)
				if self.on_done:
					try:
						self.on_done(self.filepath)
					except Exception as error:  # Otherwise the complete file would be deleted below.
						_log(f"Fehler nach dem Download: {self.title} — {error}")

		except Exception as e:
			_log("Fehler: %s — %s" % (self.title, str(e)))
			try:
				if exists(self.filepath):
					remove(self.filepath)
			except Exception:
				pass
			if self.on_error:
				self.on_error(str(e))
		finally:
			self.response = None
			if resp is not None:
				try:
					resp.close()
				except Exception:
					pass
