import json
from pathlib import Path
from PySide6.QtCore import QObject, QSettings
import pytest
from desktop.editor_commands import EditorCommands, atomic_project_write


class Window(QObject):
    def __init__(self, root):
        super().__init__()
        self.prefs=QSettings(str(root/'prefs.ini'),QSettings.IniFormat)
        self.path=str(root/'中文.jypaper')
        self.choices=0
    def choose_save_path(self, name):
        self.choices+=1
        return self.path
    def choose_open_path(self):
        return self.path


def test_save_and_save_as_keep_one_path_and_atomic_content(qapp,tmp_path):
    window=Window(tmp_path);bridge=EditorCommands(window)
    assert bridge.saveProject('{"course_name":"first"}',False)['success']
    assert window.choices==1
    assert bridge.saveProject('{"course_name":"second"}',False)['success']
    assert window.choices==1
    assert json.loads(Path(window.path).read_text())['course_name']=='second'
    window.path=str(tmp_path/'另存为.jypaper')
    assert bridge.saveProject('{}',True)['success']
    assert window.choices==2
    assert (tmp_path/'中文.jypaper').exists()


def test_invalid_write_preserves_existing_file_and_cancel_preserves_target(qapp,tmp_path):
    window=Window(tmp_path);bridge=EditorCommands(window)
    assert bridge.saveProject('{}',False)['success']
    with pytest.raises(ValueError):atomic_project_write(window.path,'not json')
    assert Path(window.path).read_text()=='{}'
    old=bridge.current_path;window.path=''
    assert bridge.saveProject('{}',True)['cancelled']
    assert bridge.current_path==old


def test_failed_open_does_not_replace_save_target_and_new_clears_it(qapp,tmp_path):
    window=Window(tmp_path);bridge=EditorCommands(window)
    assert bridge.saveProject('{}',False)['success']
    old=bridge.current_path
    window.path=str(tmp_path/'broken.jypaper');Path(window.path).write_text('broken')
    assert not bridge.readProject()['success'];assert bridge.current_path==old
    window.path=str(old);result=bridge.readProject();assert result['success']
    bridge.newDocument();assert bridge.current_path is None
    assert not bridge.acceptOpen('invalid')
    assert bridge.acceptOpen(result['token']);assert bridge.current_path==old
    assert not bridge.acceptOpen(result['token'])


def test_oversized_and_nonobject_projects_are_rejected(qapp,tmp_path):
    window=Window(tmp_path);bridge=EditorCommands(window)
    assert not bridge.saveProject('[]',False)['success']
    assert not bridge.saveProject('{"data":"'+'x'*16777216+'"}',False)['success']
    assert not Path(window.path).exists()


def test_draft_command_availability_is_bridged_without_filesystem_paths(qapp,tmp_path):
    bridge=EditorCommands(Window(tmp_path))
    bridge.updateState(json.dumps({'busy':True,'canSaveDraft':False,'canRecoverDraft':True,'path':'C:/ignore'}))
    assert bridge.state['busy'] and bridge.state['canRecoverDraft']
    assert 'canSaveDraft' not in bridge.state
    assert 'path' not in bridge.state
    bridge.updateState('{}')
    assert not bridge.state['canRecoverDraft']
