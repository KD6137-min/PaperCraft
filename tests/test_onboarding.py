from PySide6.QtCore import QSettings
from desktop.onboarding import OnboardingPreferences, SEEN_KEY


def test_onboarding_is_persisted_in_existing_preferences_file(qapp, tmp_path):
    path = str(tmp_path / 'preferences.ini')
    prefs = QSettings(path, QSettings.IniFormat)
    bridge = OnboardingPreferences(prefs)
    assert bridge.hasSeen() is False
    assert bridge.finish('unexpected') is False
    assert not prefs.contains(SEEN_KEY)
    assert bridge.finish('skipped') is True
    again = OnboardingPreferences(QSettings(path, QSettings.IniFormat))
    assert again.hasSeen() is True
    assert again.finish('completed') is True
    assert prefs.value('onboarding/outcome') == 'completed'
