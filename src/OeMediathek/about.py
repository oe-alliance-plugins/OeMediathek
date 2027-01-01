from Components.ActionMap import ActionMap
from Components.Label import Label
from Screens.Screen import Screen

from . import __version__
from .cover import coverHelper
from .display import LcdIconSummaryMixin, layoutHelper


class OeMediathekAboutScreen(LcdIconSummaryMixin, Screen):
	"""For skinners: the widgets "title_label", "names", "values" and "hint_label"."""

	SKIN = """
		<screen name="OeMediathekAboutScreen" position="%d,%d" size="%d,%d" flags="wfNoBorder">
			<eLabel position="0,0" size="%d,%d" backgroundColor="#33000000" zPosition="-6" />
			<widget name="title_label" position="%d,%d" size="%d,%d" font="Regular;%d" halign="center" valign="center" foregroundColor="#FFFFFF" backgroundColor="#33000000" transparent="1" />
			<eLabel position="%d,%d" size="%d,%d" backgroundColor="#44FFFFFF" zPosition="-4" />
			<widget name="names" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#AAAAAA" backgroundColor="#33000000" transparent="1" />
			<widget name="values" position="%d,%d" size="%d,%d" font="Regular;%d" foregroundColor="#FFFFFF" backgroundColor="#33000000" transparent="1" />
			<eLabel position="%d,%d" size="%d,%d" backgroundColor="#44FFFFFF" zPosition="-4" />
			<widget name="hint_label" position="%d,%d" size="%d,%d" font="Regular;%d" halign="center" valign="center" foregroundColor="#AAAAAA" backgroundColor="#33000000" transparent="1" />
		</screen>"""
	# Values of the skin in 1280x720.
	LAYOUT = (
		240, 160, 800, 400,
		800, 400,
		27, 12, 746, 44, 28,
		27, 66, 746, 2,
		27, 84, 170, 250, 22,
		205, 84, 568, 250, 22,
		27, 346, 746, 2,
		27, 358, 746, 30, 19
	)

	def __init__(self, session):
		fullHd = layoutHelper.base[0] == 1920
		self.skin = layoutHelper.skin(self.SKIN % tuple(x * 3 // 2 if fullHd else x for x in self.LAYOUT))
		Screen.__init__(self, session)
		lines = (
			("Version", __version__),
			("Lizenz", "GPLv3"),
			("Autor", "boingbasti"),
			("Mitwirkende", "atvcaptain, jbleyel, Masta2002, WXbet"),
			("Inhalte", "mediathekviewweb.de, zdf.de"),
			("Bild für LCD", coverHelper.COVER_FILE if coverHelper.getEnabled() else "ausgeschaltet"),
			("Quellcode", "github.com/oe-alliance-plugins/OeMediathek"),
			("Original", "github.com/boingbasti/e2-oe-mediathek")
		)
		self["title_label"] = Label("Über ÖR Mediathek")
		self["names"] = Label("\n".join(x[0] for x in lines))
		self["values"] = Label("\n".join(x[1] for x in lines))
		self["hint_label"] = Label("EXIT = Schließen")
		self["actions"] = ActionMap(["OkCancelActions"], {
			"ok": self.close,
			"cancel": self.close
		}, -1)
