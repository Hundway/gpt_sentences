import os
import anki.hooks
import aqt
import aqt.toolbar
import aqt.gui_hooks
from aqt.qt import QMenu, QAction
from aqt import mw
from . import dialog


def editor_action() -> None:
    assert mw is not None
    tool_menu = QAction("GPT Sentences", mw)
    tool_menu.triggered.connect(generate_story)
    mw.form.menuTools.addAction(tool_menu)

def generate_story():
    dialog.Dialog()

def main() -> None:
    aqt.gui_hooks.profile_did_open.append(editor_action)

main()
