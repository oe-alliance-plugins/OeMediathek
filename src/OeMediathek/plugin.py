# Loaded at the start of enigma2: only the menu entries. ui.py is loaded when the plugin is opened.
from Plugins.Plugin import PluginDescriptor


def main(session, **kwargs):
	from .ui import main as openMain  # Only loaded when needed.
	openMain(session)


def mainFromEventInfo(session, **kwargs):
	from .ui import eventInfoHelper  # Only loaded when needed.
	eventInfoHelper.openSearch(session, eventInfoHelper.resolveRunningShow(session))


def mainFromEventInfoUpcoming(session, **kwargs):
	from .ui import eventInfoHelper  # Only loaded when needed.
	eventInfoHelper.openUpcomingSearch(session)


def Plugins(**kwargs):
	return [PluginDescriptor(
		name="ÖR Mediathek",
		description="Alle öffentlich-rechtlichen Mediatheken",
		where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
		icon="plugin.png",
		fnc=main,
	), PluginDescriptor(
		name="ÖR Mediathek: laufende Sendung suchen",
		description="Sucht die aktuell laufende Sendung in der Mediathek",
		where=[PluginDescriptor.WHERE_EVENTINFO],
		icon="plugin.png",
		fnc=mainFromEventInfo,
	), PluginDescriptor(
		name="ÖR Mediathek: kommende Sendung suchen",
		description="Zeigt kommende Sendungen des aktuellen Senders zur Mediathek-Suche",
		where=[PluginDescriptor.WHERE_EVENTINFO],
		icon="plugin.png",
		fnc=mainFromEventInfoUpcoming,
	)]
