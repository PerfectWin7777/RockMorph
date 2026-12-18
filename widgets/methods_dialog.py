"""
widgets/methods_dialog.py

"Methods and references" window.

Shows the runs of the session (core/run_log.py) and the Methods paragraph,
reference list and BibTeX written from them (core/methods.py). The user can
copy the text, save the recipe (JSON) and the BibTeX file, open a saved recipe
to rewrite its paragraph, or clear the log before the runs of a new figure.

Authors: RockMorph contributors / Tony
"""

from __future__ import annotations

from typing import List, Optional

from qgis.PyQt.QtCore import QCoreApplication, QObject, pyqtSignal  # type: ignore
from qgis.PyQt.QtWidgets import (  # type: ignore
    QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
    QMessageBox, QPushButton, QSplitter, QTabWidget, QTextEdit, QVBoxLayout,
)
from qgis.PyQt.QtCore import Qt  # type: ignore

from ..core.methods import TOOL_NAMES, methods_text, reference_list, to_bibtex
from ..core.run_capture import versions
from ..core.run_log import RUN_LOG, RunEntry, RunLog, entries_from_json


def tr(message: str) -> str:
    return QCoreApplication.translate("RockMorph", message)


class _LogRelay(QObject):
    """Brings run-log changes, which may come from worker threads, to the GUI thread."""

    changed = pyqtSignal()

    def notify(self) -> None:
        self.changed.emit()


class MethodsDialog(QDialog):
    """Non-modal window following the run log of the session."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("RockMorph — Methods and references"))
        self.resize(760, 620)
        # None = follow the session log; a list = a recipe opened from a file.
        self._loaded: Optional[List[RunEntry]] = None
        self._relay = _LogRelay(self)
        self._relay.changed.connect(self._refresh)
        self._build_ui()

    # -- UI -----------------------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self.source_label = QLabel()
        self.source_label.setWordWrap(True)
        layout.addWidget(self.source_label)

        splitter = QSplitter(Qt.Vertical)
        self.runs = QListWidget()
        splitter.addWidget(self.runs)
        self.tabs = QTabWidget()
        self.methods_view = QTextEdit(readOnly=True)
        self.references_view = QTextEdit(readOnly=True)
        self.bibtex_view = QTextEdit(readOnly=True)
        self.bibtex_view.setLineWrapMode(QTextEdit.NoWrap)
        self.tabs.addTab(self.methods_view, tr("Methods"))
        self.tabs.addTab(self.references_view, tr("References"))
        self.tabs.addTab(self.bibtex_view, tr("BibTeX"))
        splitter.addWidget(self.tabs)
        splitter.setSizes([140, 480])
        layout.addWidget(splitter, 1)

        note = QLabel(tr("A draft written from the parameters actually used: read it and adapt it "
                         "to your paper. References marked “complete this reference” need their "
                         "full citation."))
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QHBoxLayout()
        self.copy_btn = QPushButton(tr("Copy text"))
        self.copy_btn.setToolTip(tr("Copy the paragraph and the reference list."))
        self.copy_btn.clicked.connect(self._copy)
        self.save_recipe_btn = QPushButton(tr("Save recipe…"))
        self.save_recipe_btn.setToolTip(tr("Save every run (inputs and settings) as JSON."))
        self.save_recipe_btn.clicked.connect(self._save_recipe)
        self.save_bib_btn = QPushButton(tr("Save BibTeX…"))
        self.save_bib_btn.clicked.connect(self._save_bibtex)
        self.open_btn = QPushButton(tr("Open recipe…"))
        self.open_btn.setToolTip(tr("Rewrite the paragraph of a recipe saved earlier."))
        self.open_btn.clicked.connect(self._open_recipe)
        self.session_btn = QPushButton(tr("Back to session"))
        self.session_btn.clicked.connect(self._back_to_session)
        self.clear_btn = QPushButton(tr("Clear runs"))
        self.clear_btn.setToolTip(tr("Forget the runs of this session (e.g. before the runs of a new figure)."))
        self.clear_btn.clicked.connect(self._clear)
        for button in (self.copy_btn, self.save_recipe_btn, self.save_bib_btn, self.open_btn,
                       self.session_btn, self.clear_btn):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

    # -- content ------------------------------------------------------------------------

    def _entries(self) -> List[RunEntry]:
        return self._loaded if self._loaded is not None else RUN_LOG.entries()

    def _refresh(self) -> None:
        entries = self._entries()
        self.source_label.setText(
            tr("Recipe opened from a file: {0} run(s).").format(len(entries)) if self._loaded is not None
            else tr("Runs of this QGIS session: {0}. Every successful computation of a RockMorph "
                    "tool is added here.").format(len(entries)))
        self.runs.clear()
        for entry in entries:
            inputs = ", ".join(record.get("name", "") for record in entry.inputs.values())
            origin = tr("Processing") if entry.origin == "processing" else tr("panel")
            self.runs.addItem(f"{entry.started[11:19]}  {TOOL_NAMES.get(entry.tool, entry.tool)}"
                              f"  ({origin})  {inputs}")
        version_info = versions()
        self.methods_view.setPlainText(methods_text(entries, version_info) or
                                       tr("No run yet: compute something with a RockMorph tool."))
        refs = reference_list(entries)
        self.references_view.setPlainText("\n\n".join(ref.text() for ref in refs))
        self.bibtex_view.setPlainText(to_bibtex(refs))
        has_runs = bool(entries)
        for button in (self.copy_btn, self.save_recipe_btn, self.save_bib_btn):
            button.setEnabled(has_runs)
        self.session_btn.setVisible(self._loaded is not None)
        self.clear_btn.setEnabled(self._loaded is None and has_runs)

    # -- actions ------------------------------------------------------------------------

    def _copy(self) -> None:
        text = self.methods_view.toPlainText()
        references = self.references_view.toPlainText()
        if references:
            text += "\n\nReferences\n\n" + references
        QApplication.clipboard().setText(text)

    def _save_text(self, title: str, pattern: str, suffix: str, text: str) -> None:
        path, _ = QFileDialog.getSaveFileName(self, title, f"rockmorph_{suffix}", pattern)
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        except OSError as error:
            QMessageBox.warning(self, title, tr("Cannot write the file: {0}").format(error))

    def _save_recipe(self) -> None:
        log = RunLog()
        for entry in self._entries():
            log.add(entry)
        self._save_text(tr("Save recipe"), tr("JSON (*.json)"), "recipe.json", log.to_json(versions()))

    def _save_bibtex(self) -> None:
        self._save_text(tr("Save BibTeX"), tr("BibTeX (*.bib)"), "references.bib",
                        self.bibtex_view.toPlainText())

    def _open_recipe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Open recipe"), "", tr("JSON (*.json)"))
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                self._loaded = entries_from_json(handle.read())
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, tr("Open recipe"),
                                tr("This file is not a RockMorph recipe: {0}").format(error))
            return
        self._refresh()

    def _back_to_session(self) -> None:
        self._loaded = None
        self._refresh()

    def _clear(self) -> None:
        answer = QMessageBox.question(self, tr("Clear runs"),
                                      tr("Forget the {0} run(s) of this session?").format(len(RUN_LOG.entries())))
        if answer == QMessageBox.Yes:
            RUN_LOG.clear()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt name)
        # Follow the log only while the window is open.
        RUN_LOG.subscribe(self._relay.notify)
        self._refresh()
        super().showEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        RUN_LOG.unsubscribe(self._relay.notify)
        super().closeEvent(event)
