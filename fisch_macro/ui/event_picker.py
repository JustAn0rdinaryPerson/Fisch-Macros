"""Picking which server events give an alert: a count, a Choose button and a searchable checklist."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from fisch_macro.core import events


class EventPicker(QWidget):
    changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value: list[str] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.button = QPushButton("Choose events")
        self.button.setObjectName("Outline")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.open_dialog)
        self.count = QLabel()
        self.count.setObjectName("Muted")
        lay.addWidget(self.button)
        lay.addWidget(self.count, 1)

    def set_value(self, value: list[str]) -> None:
        self._value = list(value)
        names = [events.name_of(i) for i in self._value]
        total = len(events.catalog())
        self.count.setText(f"{len(names)} of {total} picked" + (f": {', '.join(names[:3])}" if names else "")
                           + ("..." if len(names) > 3 else ""))
        self.count.setToolTip("\n".join(names))

    def open_dialog(self) -> None:
        dlg = EventDialog(self._value, self.window())
        if dlg.exec() == QDialog.Accepted:
            self.changed.emit(dlg.picked())


class EventDialog(QDialog):
    def __init__(self, picked: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Events to alert on")
        self.resize(520, 620)
        lay = QVBoxLayout(self)
        intro = QLabel("Tick the events you want an alert for. Ticking a group ticks everything in it.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search events")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        chosen = set(picked)
        self.items: dict[str, QTreeWidgetItem] = {}
        for gid, title in events.groups():
            top = QTreeWidgetItem([title])
            top.setFlags(top.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
            self.tree.addTopLevelItem(top)
            for e in events.catalog():
                if e.group != gid:
                    continue
                item = QTreeWidgetItem([e.name])
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(0, Qt.Checked if e.id in chosen else Qt.Unchecked)
                item.setData(0, Qt.UserRole, e.id)
                item.setToolTip(0, "Banner words: " + "; ".join(e.phrases))
                top.addChild(item)
                self.items[e.id] = item
            top.setExpanded(True)
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        for text, state in (("Tick all", Qt.Checked), ("Clear all", Qt.Unchecked)):
            b = QPushButton(text)
            b.setObjectName("Outline")
            b.clicked.connect(lambda _c=False, s=state: self._set_all(s))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _set_all(self, state) -> None:
        for item in self.items.values():
            if not item.isHidden():
                item.setCheckState(0, state)

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            visible = 0
            for j in range(top.childCount()):
                child = top.child(j)
                hide = bool(needle) and needle not in child.text(0).lower()
                child.setHidden(hide)
                visible += not hide
            top.setHidden(visible == 0)

    def picked(self) -> list[str]:
        return [i for i, item in self.items.items() if item.checkState(0) == Qt.Checked]
