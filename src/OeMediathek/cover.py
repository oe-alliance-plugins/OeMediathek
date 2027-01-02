from glob import glob
from html import unescape
from io import BytesIO
from os import makedirs, remove, replace
from os.path import abspath, basename, dirname, exists, join, splitext
from re import IGNORECASE, search, sub
from threading import Lock, Thread
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen
from twisted.internet import reactor

from .downloader import _log, getOption, load_settings, save_settings


class CoverHelper:
	"""Writes the picture of the running programme for LCD4linux."""

	COVER_FILE = "/tmp/cover/bild.jpg"  # Fixed path, LCD4linux shows this file during playback.
	LOGO_DIR = join(dirname(abspath(__file__)), "logos")
	LOGO_ALIASES = {"daserste": "ard", "rbtv": "radio_bremen", "sportschau": "ard", "meinefavoriten": "favorites", "info": "zdfinfo", "neo": "zdfneo"}
	MAX_WIDTH = 768
	PAGE_LIMIT = 1536 * 1024
	IMAGE_LIMIT = 10 * 1024 * 1024
	CHUNK_SIZE = 64 * 1024
	TIMEOUT = 10
	CACHE_SIZE = 20

	def __init__(self):
		self.lock = Lock()
		self.request = None
		self.saved = False
		self.cache = {}

	def getEnabled(self):
		return load_settings().get("lcd4linux_cover", True)

	def setEnabled(self, enabled):
		settings = load_settings()
		settings["lcd4linux_cover"] = bool(enabled)
		save_settings(settings)

	def start(self, website="", channel="", callback=None):
		"""Load the picture of the web page, or the channel logo without one. Does not block.

		The callback gets the picture and the returned request in the GUI thread. The old file stays until the new one is there.
		"""
		request = object()
		if callback or self.getEnabled():
			with self.lock:
				self.request = request
			Thread(target=self.load, args=(request, website, channel, callback), daemon=True).start()
		return request

	def stop(self, request):
		"""Remove the file, unless another screen has taken over."""
		with self.lock:
			if request is self.request and request is not None:
				self.request = None
				if self.saved:
					self.saved = False
					self.removeFile(self.COVER_FILE)

	def removeFile(self, fileName):
		try:
			if exists(fileName):
				remove(fileName)
		except OSError as error:
			_log(f"Cover: {error}")

	def load(self, request, website, channel, callback):
		data = None
		if website:
			try:
				data = self.loadWebsite(website)
			except Exception as error:  # Also broken pages and pictures, the logo is used then.
				_log(f"Cover: {website}: {error}")
		if data is None:
			try:
				with open(self.findLogo(channel), "rb") as file:
					data = self.toJpeg(file.read(), logo=True)
			except Exception as error:
				_log(f"Cover: logo for {channel}: {error}")
		if data:
			if self.getEnabled():
				self.save(request, data)
			if callback:
				reactor.callFromThread(callback, data, request)

	def loadWebsite(self, website):
		with self.lock:
			data = self.cache.pop(website, None)
		if data is None:
			data = self.toJpeg(self.fetchImage(website))
		with self.lock:
			self.cache[website] = data  # The newest at the end.
			while len(self.cache) > self.CACHE_SIZE:
				self.cache.pop(next(iter(self.cache)))
		return data

	def saveForDownload(self, fileName, website):
		"""Save the picture beside a download. Blocks, for the download thread."""
		if website and getOption("download_picture"):
			try:
				data = self.loadWebsite(website)
				with open(f"{splitext(fileName)[0]}.jpg", "wb") as file:
					file.write(data)
			except Exception as error:  # A download without a picture is still complete.
				_log(f"Cover: {website}: {error}")

	def save(self, request, data):
		tempFile = f"{self.COVER_FILE}.tmp"
		with self.lock:
			if request is self.request:  # The player can be closed or show another channel by now.
				try:
					makedirs(dirname(self.COVER_FILE), exist_ok=True)
					with open(tempFile, "wb") as file:
						file.write(data)
					self.saved = True
					replace(tempFile, self.COVER_FILE)  # In one step, so LCD4linux never reads a part of the picture.
				except OSError as error:
					_log(f"Cover: {error}")
					self.removeFile(tempFile)

	def openUrl(self, url):
		if not url.startswith(("http://", "https://")):
			raise ValueError(f"no web address: {url[:80]}")
		url = quote(url, safe="%/:=&?~#+!$,;'@()*[]|")
		return urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=self.TIMEOUT)

	def fetchImage(self, website):
		imageUrl = self.findImageUrl(website)
		smallUrl = imageUrl.replace("1920x1080", "1280x720")  # ZDF sends PNG files of several MB in full size.
		try:
			data = self.readImage(smallUrl)
		except Exception:
			if smallUrl == imageUrl:
				raise
			data = self.readImage(imageUrl)
		return data

	def readImage(self, url):
		with self.openUrl(url) as response:
			data = response.read(self.IMAGE_LIMIT + 1)
		if len(data) > self.IMAGE_LIMIT:
			raise ValueError("picture too large")
		return data

	def findImageUrl(self, website):
		page = b""
		imageUrl = ""
		with self.openUrl(website) as response:
			while not imageUrl and len(page) < self.PAGE_LIMIT:
				chunk = response.read(self.CHUNK_SIZE)
				if not chunk:
					break
				# The tag can be split between two parts.
				start = max(0, len(page) - 4096)
				page += chunk
				imageUrl = self.parseImageUrl(page[start:].decode("utf-8", "replace"))
			website = response.geturl()
		if not imageUrl:
			raise ValueError("no picture on the page")
		return urljoin(website, imageUrl)

	def parseImageUrl(self, text):
		tag = search(r"<meta\b[^>]*\b(?:property|name)=[\"']og:image[\"'][^>]*>", text, IGNORECASE)
		content = search(r"\bcontent=(?:\"([^\"]+)\"|'([^']+)')", tag.group(0), IGNORECASE) if tag else None
		url = unescape(content.group(1) or content.group(2)).strip() if content else ""
		return "" if "{{" in url else url  # Phoenix has pages with an unfilled template.

	def findLogo(self, channel):
		name = sub(r"[^a-z0-9]", "", channel.lower())
		for alias, logo in self.LOGO_ALIASES.items():
			if name.startswith(alias):
				name = logo.replace("_", "")
		logos = {splitext(basename(x))[0].replace("_", ""): x for x in glob(join(self.LOGO_DIR, "*.png"))}
		matches = [x for x in logos if name.startswith(x)]
		return logos[max(matches, key=len)] if matches else join(self.LOGO_DIR, "alle.png")

	def toJpeg(self, data, logo=False):
		try:
			from PIL import Image  # LCD4linux needs it as well, without LCD4linux it can be missing.
		except ImportError:
			return data
		with Image.open(BytesIO(data)) as image:
			image.draft("RGB", (self.MAX_WIDTH, self.MAX_WIDTH))
			image = image.convert("RGBA")
			image.thumbnail((self.MAX_WIDTH, self.MAX_WIDTH))
			if logo:  # Small and 5:3, put it on a 16:9 picture in its own color.
				size = (self.MAX_WIDTH, self.MAX_WIDTH * 9 // 16)
				color = Image.alpha_composite(Image.new("RGBA", (1, 1), "black"), image.crop((0, 0, 1, 1))).convert("RGB").getpixel((0, 0))
				image = image.resize((image.width * size[1] // image.height, size[1]))
				cover = Image.new("RGB", size, color)
				cover.paste(image, ((size[0] - image.width) // 2, 0), image)
			else:
				cover = Image.new("RGB", image.size)
				cover.paste(image, mask=image)
			output = BytesIO()
			cover.save(output, "JPEG", quality=85)
		return output.getvalue()


coverHelper = CoverHelper()
