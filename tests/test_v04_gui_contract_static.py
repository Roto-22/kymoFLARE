"""Static guard for interface design. Not a substitute for running PySide6 GUI."""
from pathlib import Path
import ast

SOURCE=Path(__file__).resolve().parents[1]/'flamefront'/'gui.py'


def test_gui_syntax_import_free():
    ast.parse(SOURCE.read_text(encoding='utf8'))


def test_tabs_and_timeline_contract():
    s=SOURCE.read_text()
    assert "('geometry','Geometría')" in s
    assert "('color','Color')" in s
    assert "('tracking','Seguimiento')" in s
    assert "('runs','Ejecuciones')" in s
    assert 'seek.addWidget(self.slider,1)' in s
    assert 'self.slider=ScrollSafeSlider' in s


def test_locale_wheel_and_shortcuts_contract():
    s=SOURCE.read_text()
    assert 'b.setLocale(QLocale.c())' in s
    assert 'class ScrollSafeDoubleSpinBox' in s
    assert 'class ScrollSafeComboBox' in s
    assert 'shortcut.setContext(Qt.ApplicationShortcut)' in s
    assert "('Space',self.toggle_play)" in s
    assert "('Ctrl+G',lambda:self.pick('ruler'))" in s


def test_preview_does_not_eagerly_replot_maps_each_frame():
    s=SOURCE.read_text()
    assert 'now-self._last_maps_at>=.35' in s
    assert 'if should_update:' in s
