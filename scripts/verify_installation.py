"""Verifies the runtime modules, linked-video schema and Qt without touching user data."""
from pathlib import Path
import os,sys
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from flamefront import __version__
from flamefront.storage import Project
from flamefront.campaign import Campaign
from PySide6.QtWidgets import QApplication
from flamefront.gui import MainWindow

app=QApplication.instance() or QApplication([])
w=MainWindow()
assert w.windowTitle().startswith('kymoFLARE'),w.windowTitle()
assert w.config_tabs.count()==4
w.close()
print('PASS kymoFLARE',__version__,'GUI offscreen, schema imports, desktop identity')
