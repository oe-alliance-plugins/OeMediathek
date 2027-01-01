# -*- coding: utf-8 -*-
from os import makedirs
from os.path import abspath, dirname, join
from re import search, sub

from enigma import ePicLoad, ePoint, eSize, eTimer, getDesktop, gPixmapPtr

from Screens.Screen import Screen

from .cover import coverHelper
from .downloader import getOption, get_live_tv_background, load_settings, save_settings


# Some images do not provide pixmap support for their front display.
try:
	from Components.Pixmap import Pixmap
	from Tools.LoadPixmap import LoadPixmap
except ImportError:
	Pixmap = LoadPixmap = None


class DisplayHelper:
	ICON_PATH = join(dirname(abspath(__file__)), "display_icon.png")

	def getMode(self):
		return load_settings().get("lcd_icon_mode", "menu")

	def setMode(self, mode):
		settings = load_settings()
		settings["lcd_icon_mode"] = mode
		save_settings(settings)

	def getModeLabel(self):
		return {"off": "Aus", "always": "Immer", "menu": "Menü"}.get(self.getMode(), "Aus")

	def showSettings(self, screen, pickerClass):
		def modeChosen(value):
			if value is not None:
				self.setMode(value)
			screen._refresh()

		choices = [("Aus", "off"), ("Immer", "always"), ("Nur im Plugin", "menu")]
		screen.session.openWithCallback(modeChosen, pickerClass, title="Icon auf Frontdisplay:", choices=choices)

	def getIconX(self, iconWidth=220, displayWidth=400):
		return (displayWidth - iconWidth) // 2

	def getSummaryClass(self, duringPlayback=False):
		try:
			if duringPlayback and self.getMode() != "always":
				return None
			desktop = getDesktop(1)
			# SWIG desktop wrappers can be falsey despite referencing a valid display.
			if desktop is not None:
				displaySize = desktop.size()
				if displaySize.width() >= 400 and displaySize.height() >= 240:
					return OeStreamPlayerSummary
		except Exception:
			pass
		return None


displayHelper = DisplayHelper()


class LayoutHelper:
	"""The skins are made for 1920x1080 or 1280x720, other sizes (WQHD) are scaled from there."""

	# Right panel of the lists in 1920x1080: picture, text, MiniTV.
	PANELS = {
		(True, False): ((0, 0, 670, 377), (0, 395, 670, 345), None),
		(False, True): (None, (0, 0, 670, 345), (0, 363, 670, 377)),
		(True, True): ((111, 0, 448, 252), (0, 262, 670, 216), (111, 488, 448, 252))
	}

	def __init__(self):
		size = getDesktop(0).size()
		self.width, self.height = size.width(), size.height()
		self.base = (1920, 1080) if self.width > 1280 else (1280, 720)

	def skin(self, skin):
		return skin.replace("<screen ", f'<screen resolution="{self.base[0]},{self.base[1]}" ', 1)

	def point(self, x, y):
		return ePoint(x * self.width // self.base[0], y * self.height // self.base[1])

	def size(self, width, height):
		return eSize(width * self.width // self.base[0], height * self.height // self.base[1])

	def panelSkin(self, skin, textWidget, picture=False):
		"""Make room for the picture and the MiniTV beside a list."""
		miniTv = getOption("mini_tv") and get_live_tv_background()
		panel = self.PANELS.get((picture, miniTv))
		if panel:
			start = skin.index(f'<widget name="{textWidget}"')
			end = skin.index("/>", start) + 2
			widget = skin[start:end]
			left, top = (int(x) for x in search(r'position="(\d+),(\d+)"', widget).groups())

			def place(area):
				x, y, width, height = (x if self.base[0] == 1920 else x * 2 // 3 for x in area)
				return f'position="{left + x},{top + y}" size="{width},{height}"'

			pictureArea, textArea, miniTvArea = panel
			widget = sub(r'position="[^"]*" size="[^"]*"', place(textArea), widget, count=1)
			if pictureArea and miniTvArea:  # Little room is left for the text.
				widget = sub(r'font="Regular;\d+"', f'font="Regular;{26 if self.base[0] == 1920 else 18}"', widget, count=1)
			if pictureArea:
				widget += f'<widget name="picture" {place(pictureArea)} zPosition="1"/>'
			if miniTvArea:
				widget += f'<widget source="session.VideoPicture" render="Pig" {place(miniTvArea)} backgroundColor="#FF000000" zPosition="3"/>'
			skin = skin[:start] + widget + skin[end:]
		return skin


layoutHelper = LayoutHelper()


class ListPictureMixin:
	"""Picture of the selected programme beside the list, also for LCD4linux."""

	PICTURE_FILE = "/tmp/OeMediathek/picture.jpg"

	def initPicture(self):
		self["picture"] = Pixmap()
		self.pictureEntry = None
		self.pictureRequest = None
		self.pictureTimer = eTimer()
		self.pictureTimer.callback.append(self.loadPicture)
		self.onExecBegin.append(self.reloadPicture)  # The player removes the file for LCD4linux.
		self.onClose.append(self.closePicture)

	def closePicture(self):
		self.pictureTimer.stop()
		coverHelper.stop(self.pictureRequest)
		self.pictureRequest = self.pictureEntry = None

	def selectPicture(self, website="", channel=""):
		if getOption("list_pictures"):
			entry = (website, channel)
			if entry != self.pictureEntry:
				self.pictureEntry = entry
				self["picture"].hide()
				self.pictureTimer.start(400, True)  # Not for every entry while scrolling.

	def clearPicture(self):
		if self.pictureEntry:
			self.closePicture()
			self["picture"].hide()

	def reloadPicture(self):
		if self.pictureEntry:
			self.pictureTimer.start(400, True)

	def loadPicture(self):
		if self.pictureEntry and self.execing:
			website, channel = self.pictureEntry
			self.pictureRequest = coverHelper.start(website, channel, self.pictureLoaded)

	def pictureLoaded(self, data, request):
		widget = self["picture"].instance
		if request is self.pictureRequest and self.pictureEntry and widget:
			makedirs(dirname(self.PICTURE_FILE), exist_ok=True)
			with open(self.PICTURE_FILE, "wb") as file:
				file.write(data)
			size = widget.size()
			loader = ePicLoad()
			loader.setPara((size.width(), size.height(), 1, 1, False, 1, "#FF000000"))
			if loader.startDecode(self.PICTURE_FILE, 0, 0, False) == 0:
				picture = loader.getData()
				if picture is not None:
					widget.setPixmap(gPixmapPtr())
					widget.setPixmap(picture)
					self["picture"].show()


class LcdIconSummaryMixin:
	def createSummary(self):
		return displayHelper.getSummaryClass()


class LcdPlayerSummaryMixin:
	def createSummary(self):
		summaryClass = displayHelper.getSummaryClass(duringPlayback=True)
		if summaryClass is None:
			try:
				summaryClass = super().createSummary()
			except Exception:
				pass
		return summaryClass


class OeStreamPlayerSummary(Screen):
	"""Frontdisplay summary; skins may override the existing 'icon' widget."""

	def __init__(self, session, parent):
		Screen.__init__(self, session, parent)
		self.duringPlayback = isinstance(parent, LcdPlayerSummaryMixin)
		self.visible = None
		self.skin = (
			'<screen position="0,0" size="400,240" backgroundColor="#000000">'
			f'<widget name="icon" position="{displayHelper.getIconX()},10" size="220,220" alphatest="blend" transparent="1" />'
			'</screen>'
		)
		if Pixmap is not None:
			self["icon"] = Pixmap()
			self.onLayoutFinish.append(self.setIcon)
			self.pollTimer = eTimer()
			self.pollTimer.callback.append(self.poll)
			self.pollTimer.start(1000, False)
			self.onClose.append(self.pollTimer.stop)

	def setIcon(self):
		if Pixmap is None or LoadPixmap is None:
			return
		try:
			pixmap = LoadPixmap(displayHelper.ICON_PATH)
			if pixmap is not None:
				self["icon"].instance.setPixmap(pixmap)
		except Exception:
			pass
		self.poll()

	def poll(self):
		try:
			mode = displayHelper.getMode()
			visible = mode == "always" or (mode == "menu" and not self.duringPlayback)
		except Exception:
			visible = False
		if visible != self.visible:
			self.visible = visible
			try:
				if visible:
					self["icon"].show()
				else:
					self["icon"].hide()
			except Exception:
				pass
