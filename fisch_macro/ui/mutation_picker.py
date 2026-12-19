"""Picking what Auto Appraise stops on: only the mutations the Appraiser can give, with their chance."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from fisch_macro.core import appraise


class MutationPicker(QWidget):
    changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value: list[str] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.button = QPushButton("Choose mutations")
        self.button.setObjectName("Outline")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.open_dialog)
        self.count = QLabel()
        self.count.setObjectName("Muted")
        self.count.setWordWrap(True)
        lay.addWidget(self.button)
        lay.addWidget(self.count, 1)

    def set_value(self, value: list[str]) -> None:
        self._value = list(value)
        names = self._value
        self.count.setText(", ".join(names) if names else "None picked yet")
        self.count.setToolTip("\n".join(names))

    def open_dialog(self) -> None:
        dlg = MutationDialog(self._value, self.window())
        if dlg.exec() == QDialog.Accepted:
            self.changed.emit(dlg.picked())


class MutationDialog(QDialog):
    def __init__(self, picked: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Mutations to stop on")
        self.resize(440, 600)
        lay = QVBoxLayout(self)
        intro = QLabel("Tick what Auto Appraise should stop on. Only what the Appraiser can give is listed. "
                       "The chance is per try, before Mutation Surge or Appraiser's Luck.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search, for example Scorched")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        chosen = {p.casefold() for p in picked}
        self.items: dict[str, QListWidgetItem] = {}
        rows = [(a, "attribute") for a in appraise.attributes()]
        rows += [(name, f"~{chance:g}% per try") for name, chance in appraise.pool()]
        for name, note in rows:
            item = QListWidgetItem(f"{name}   ·   {note}")
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if name.casefold() in chosen else Qt.Unchecked)
            item.setData(Qt.UserRole, name)
            self.list.addItem(item)
            self.items[name] = item
        self.list.itemActivated.connect(self._flip)
        lay.addWidget(self.list, 1)
        self.search.returnPressed.connect(self._tick_only_match)

        row = QHBoxLayout()
        clear = QPushButton("Clear all")
        clear.setObjectName("Outline")
        clear.clicked.connect(lambda: [i.setCheckState(Qt.Unchecked) for i in self.items.values()])
        row.addWidget(clear)
        row.addStretch(1)
        lay.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for b in buttons.buttons():           # Enter in the search box ticks a match, it doesn't close
            b.setAutoDefault(False)
            b.setDefault(False)
        lay.addWidget(buttons)
        self.search.setFocus()

    @staticmethod
    def _flip(item: QListWidgetItem) -> None:
        item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def _visible(self) -> list[QListWidgetItem]:
        return [i for i in self.items.values() if not i.isHidden()]

    def _tick_only_match(self) -> None:
        """Enter in the search box ticks the one mutation it found, and clears the search."""
        shown = self._visible()
        if len(shown) == 1:
            shown[0].setCheckState(Qt.Checked)
            self.search.clear()

    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for name, item in self.items.items():
            item.setHidden(bool(needle) and needle not in name.casefold())

    def picked(self) -> list[str]:
        return [n for n, item in self.items.items() if item.checkState() == Qt.Checked]
