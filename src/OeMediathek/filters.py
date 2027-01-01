# MediathekViewWeb has no field for the language, for audio description or for sign language.
# They are recognized by words in the title, the topic and the description.
from re import IGNORECASE, compile as reCompile

from .downloader import load_settings, save_settings


class ProgramFilter:
	"""Decides which programmes are shown. Without arguments it is the standard of the plugin."""

	AUDIO_DESCRIPTION = reCompile(r"audio-?\s?des[ck]ription|h(?:ö|oe)r(?:fassung|film)\b|\bmit AD\b|\((?-i:AD)\)", IGNORECASE)
	SIGN_LANGUAGE = reCompile(r"gebärdensprach|\bÖGS\b|\bDGS\b", IGNORECASE)
	# Only the note in brackets: "Tagesschau mit Gebärdensprache" is a programme of its own.
	NOTE = reCompile(r"[(\[][^)\]]*(?:audio-?\s?des[ck]ription|hörfassung|gebärdensprache|\bÖGS\b|\bDGS\b|(?-i:\bAD\b))[^)\]]*[)\]]", IGNORECASE)
	# These words are also sent to the server, otherwise there are only a few matches on a page.
	WORDS = {"audio": ("Audiodeskription", "Hörfassung"), "sign": ("Gebärdensprache", "ÖGS")}

	ORIGINAL = reCompile(r"\(\s*(?:OV|OmU|OmeU|OmdU)\s*\)|\boriginal(?:version|fassung|ton)\b|\bOmU\b|\bin originalsprache\b", IGNORECASE)
	CHANNELS = {"ARTE.FR": "fr", "ARTE.EN": "en", "ARTE.ES": "es", "ARTE.PL": "pl", "ARTE.IT": "it"}
	NAMES = {"en": "englisch|english", "fr": "französisch|fran[cç]ais|french", "es": "spanisch|español|spanish", "it": "italienisch|italiano|italian", "pl": "polnisch|polski|polish"}
	TAGS = {language: reCompile(rf"[(\[]\s*(?:(?:OV|OmU)[ ,/-]*)?(?:in |auf )?(?:{names})\s*(?:[ ,/-]*(?:OV|OmU))?\s*[)\]]", IGNORECASE) for language, names in NAMES.items()}
	# Only short ones: there are also programmes about trailers, and a series called "Trailer.AT".
	TRAILER = reCompile(r"\b(?:vorschau)?(?:trailer|teaser)\b(?! park)|^vorschau(?::| folge\b| [\"„])", IGNORECASE)
	TRAILER_SECONDS = 360
	WORD = reCompile(r"[^\W\d_]+")
	COMMON_WORDS = {
		"de": set("der die das und ist nicht ein eine mit von für auf den dem zu sich auch wie im wird hat sind als aus bei nach über zum zur dass werden wurde".split()),
		"en": set("the and of with that are this from they his her their which have you your been would there what about".split()),
		"fr": set("les est une et pour dans pas qui sur avec sont mais cette vous nous ont fait aux ses leur".split()),
		"es": set("los las del una por con para que sus pero como esta está más sobre también entre desde".split()),
		"it": set("gli della che non sono nel anche come più alla delle dei questo essere suo loro".split()),
		"pl": set("nie jest się na że jak ale po przez oraz tego który które jego".split())
	}

	def __init__(self, versions="hide", language="all", trailers="all"):
		self.versions = versions
		self.trailers = trailers
		self.language = language
		self.foreign = language not in ("all", "de")

	def getQueries(self, channel, category):
		words = self.WORDS.get(self.versions, ())
		if self.versions == "audio" and (channel == "KiKA" or category):
			words += ("AD",)  # KiKA only writes "(AD)", but elsewhere this finds too much else.
		return [{"fields": ["title", "description"], "query": x} for x in words]

	def isSpecialVersion(self, title):
		return bool(self.NOTE.search(title))

	def isTrailer(self, title, topic, seconds):
		return seconds <= self.TRAILER_SECONDS and bool(self.TRAILER.search(title) or topic.lower() in ("trailer", "teaser"))

	def getLanguage(self, title, topic, description, channel):
		"""-> de, en, fr, es, it, pl or "original" (another language, but not known which one)"""
		head = f"{title} {topic}"
		language = self.CHANNELS.get(channel.upper()) or next((x for x in self.TAGS if self.TAGS[x].search(head)), None)
		if not language:
			words = self.WORD.findall(f"{head} {description[:600]}".lower())
			counts = {name: sum(x in common for x in words) for name, common in self.COMMON_WORDS.items()}
			best = max((x for x in counts if x != "de"), key=counts.get)
			if counts[best] >= 3 and counts[best] > 2 * counts["de"]:
				language = best
			else:
				language = "original" if self.ORIGINAL.search(head) else "de"
		return language

	def isVisible(self, title, topic, description, channel, seconds=0):
		if self.versions == "hide":
			visible = not self.isSpecialVersion(title)
		elif self.versions in self.WORDS:
			pattern = self.AUDIO_DESCRIPTION if self.versions == "audio" else self.SIGN_LANGUAGE
			visible = bool(pattern.search(f"{title} {topic}"))
		else:
			visible = True
		if visible and self.trailers == "hide":
			visible = not self.isTrailer(title, topic, seconds)
		if visible and self.language != "all":
			language = self.getLanguage(title, topic, description, channel)
			visible = language != "de" if self.language == "foreign" else language == self.language
		return visible


class FilterHelper:
	"""The filter chosen by the user, for all lists except the favorites."""

	CHOICES = {
		"versions": ("Fassungen", (
			("Nur normale", "hide"),
			("Alle Fassungen", "all"),
			("Nur Hörfassungen", "audio"),
			("Nur Gebärdensprache", "sign")
		)),
		"trailers": ("Trailer", (
			("Ohne Trailer", "hide"),
			("Mit Trailern", "all")
		)),
		"language": ("Sprache", (
			("Alle Sprachen", "all"),
			("Deutsch", "de"),
			("Nicht Deutsch", "foreign"),
			("Englisch", "en"),
			("Französisch", "fr"),
			("Spanisch", "es"),
			("Italienisch", "it"),
			("Polnisch", "pl")
		))
	}
	SETTINGS = {"versions": "filter_versions", "trailers": "filter_trailers", "language": "filter_language"}

	def getValue(self, name):
		choices = self.CHOICES[name][1]
		value = load_settings().get(self.SETTINGS[name])
		return value if value in [x[1] for x in choices] else choices[0][1]

	def setValue(self, name, value):
		settings = load_settings()
		settings[self.SETTINGS[name]] = value
		save_settings(settings)

	def getText(self, name):
		value = self.getValue(name)
		return next(x[0] for x in self.CHOICES[name][1] if x[1] == value)

	def getFilter(self, searchTerm=""):
		trailers = "all" if ProgramFilter.TRAILER.search(searchTerm or "") else self.getValue("trailers")  # Who searches for trailers wants to see them.
		return ProgramFilter(self.getValue("versions"), self.getValue("language"), trailers)

	def isActive(self):
		return bool(self.getActiveText())

	def getActiveText(self):
		"""What differs from the standard, for the status line."""
		return ", ".join([self.getText(x) for x in self.CHOICES if self.getValue(x) != self.CHOICES[x][1][0][1]])


filterHelper = FilterHelper()
