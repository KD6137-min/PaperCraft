def test_windows_version_source_matches_web_and_application(tmp_path):
    from app import APP_VERSION
    from tools.version_metadata import windows_resource
    from web.assets import version_info
    assert "StringStruct('ProductVersion','"+APP_VERSION+"')" in windows_resource()
    assert version_info()['version']==APP_VERSION
