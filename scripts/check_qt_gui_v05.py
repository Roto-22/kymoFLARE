"""Smoke test: creates the Qt window without display using offscreen platform."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from flamefront.gui import MainWindow
app=QApplication.instance() or QApplication([])
window=MainWindow()
assert window.windowTitle().startswith("kymoFLARE")
assert window.config_tabs.count() == 4
assert window.campaign_tree is not None
window.close()
print("PASS: Qt offscreen window, campaign explorer, 4 configuration tabs")
