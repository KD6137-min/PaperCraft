"""Small, local-only WebChannel bridge for first-use tour preferences.

The off-the-record browser profile and loopback port change between launches,
so browser localStorage is not suitable for the first-use flag. Reuse the
installation's existing preferences file, without adding registry/cache data.
"""
from PySide6.QtCore import QFile, QIODevice, QObject, QSettings, Slot
from PySide6.QtWebChannel import QWebChannel

SEEN_KEY = 'onboarding/seen'


class OnboardingPreferences(QObject):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings

    @Slot(result=bool)
    def hasSeen(self):
        return self.settings.value(SEEN_KEY, False, type=bool)

    @Slot(str, result=bool)
    def finish(self, outcome):
        if outcome not in ('completed', 'skipped'):
            return False
        self.settings.setValue(SEEN_KEY, True)
        self.settings.setValue('onboarding/outcome', outcome)
        self.settings.sync()
        return self.settings.status() == QSettings.NoError


def install_onboarding(page, settings):
    """Expose only two tour methods, never files, settings paths or project data."""
    channel = QWebChannel(page)
    preferences = OnboardingPreferences(settings, channel)
    channel.registerObject('onboarding', preferences)
    page.setWebChannel(channel)
    # Inject the bundled Qt implementation instead of permitting qrc/file/remote
    # scripts through the application's otherwise strict request interceptor.
    resource = QFile(':/qtwebchannel/qwebchannel.js')
    if not resource.open(QIODevice.ReadOnly):
        raise RuntimeError('无法加载本机引导通信组件')
    source = bytes(resource.readAll()).decode('utf-8')
    resource.close()
    script = source + """
Object.defineProperty(window, '__paperOnboardingBridge', {value: new Promise(resolve => {
    new QWebChannel(qt.webChannelTransport, channel => resolve(channel.objects.onboarding));
})});
"""
    return channel, preferences, script
