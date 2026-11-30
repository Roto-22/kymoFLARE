"""Contratos estructurales de la GUI para CI sin biblioteca Qt; NO sustituyen prueba gráfica."""
import ast
from pathlib import Path
S=Path(__file__).resolve().parents[1]/'flamefront'/'gui.py'

def test_v05_ast():ast.parse(S.read_text(encoding='utf8'))

def test_campaign_dock_and_tree():
    src=S.read_text()
    for name in ('create_campaign_dock','new_campaign','open_campaign','refresh_campaign_tree',
                 'add_videos_dialog','import_project_dialog','copy_profile_dialog',
                 'open_campaign_tree_item','preview_run_in_app'):
        assert f'def {name}(' in src
    assert 'QDockWidget(' in src
    assert 'itemDoubleClicked.connect(self.open_campaign_tree_item)' in src

def test_color_label_wrapped():
    src=S.read_text()
    assert "seg.addRow(self.help_label('Mapa cromático:" in src
    assert "label.setWordWrap(True)" in src
    assert 'QSizePolicy.Policy.Ignored' in src
    assert "seg.addRow(QLabel('Izquierdo:" not in src

def test_player_icons_and_timeline():
    src=S.read_text()
    for name in ('begin','stepback','back10','reverse','play','stepnext','next10','end'):
        assert f"compact('{name}'" in src
    assert 'seek.addWidget(self.slider,1)' in src
    assert 'media_icon(' in src

def test_autosave_before_case_change():
    src=S.read_text()
    segment=src[src.index('    def load_project('):src.index('    def load_controls(')]
    assert 'project.verify_input()' in segment
    assert 'if self.project:self.save_settings()' in segment
    assert 'self.auto_save.stop()' in segment
    assert 'self.debounce.stop()' in segment

def test_busy_guard():
    src=S.read_text()
    assert "if self.busy:return self.msg('Termina o cancela el análisis antes de cambiar de ensayo.')" in src
