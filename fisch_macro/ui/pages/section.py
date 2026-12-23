"""A sidebar section: a heading and a row of tabs, each tab one page.

The sidebar has a few sections instead of one entry per page; the pages that belong together sit
as tabs inside one section (for example Rod, Cast, shake & reel and Detection under Fishing setup).

A tab's page is built the first time it is shown. Building every page before the window opened made the
app take many seconds to launch, so a page must read its current state when it is made instead of
counting on signals sent before then.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from fisch_macro.ui.widgets import label


class Section(QWidget):
    def __init__(self, ctx, title: str, tabs: list[tuple[str, object]], parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        self.ctx = ctx
        self.title = title
        self.tabs = tabs
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.stack = QStackedWidget()
        self.stack.setObjectName("Transparent")
        self.group = QButtonGroup(self)
        self.tab_buttons: list[QPushButton] = []
        self.pages: list[QWidget | None] = [None] * len(tabs)     # None until the tab is first shown
        self._toggles: dict = {}
        if len(tabs) > 1:
            head = QVBoxLayout()
            head.setContentsMargins(10, 18, 10, 4)
            head.setSpacing(14)
            self.heading = label(title, "H1")
            head.addWidget(self.heading)
            row = QHBoxLayout()
            row.setSpacing(6)
            for i, (text, _factory) in enumerate(tabs):
                b = QPushButton(text.replace("&", "&&"))     # a lone & would underline the next letter
                b.setObjectName("Tab")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)   # never squeeze a tab name
                self.group.addButton(b, i)
                self.tab_buttons.append(b)
                row.addWidget(b)
            row.addStretch(1)
            self.tab_row = row
            head.addLayout(row)
            lay.addLayout(head)
        for _tab in tabs:
            blank = QWidget()
            blank.setObjectName("Transparent")
            self.stack.addWidget(blank)         # holds the tab's place until its page is built
        lay.addWidget(self.stack, 1)
        self.group.idClicked.connect(self.show_tab)
        if self.tab_buttons:
            self.tab_buttons[0].setChecked(True)

    def _build(self, index: int) -> None:
        """Makes a tab's page and puts it where its blank was. Does nothing if it is already there."""
        if self.pages[index] is not None:
            return
        page = self.tabs[index][1](self.ctx)
        if getattr(page, "heading", None) is not None:
            if len(self.tabs) == 1:
                page.heading.setText(self.title)    # the page is named after its sidebar entry
            else:
                page.heading.hide()                 # the section heading and the tab already name it
                self._lift_view_toggle(page)
        self.pages[index] = page
        blank = self.stack.widget(index)
        self.stack.insertWidget(index, page)
        self.stack.removeWidget(blank)
        blank.deleteLater()

    def _lift_view_toggle(self, page) -> None:
        """Moves a tab's Advanced switch up to the end of the tab row, so the page starts right away."""
        toggle = getattr(page, "view_toggle", None)
        if toggle is None:
            return
        holder = QWidget()
        holder.setObjectName("Transparent")
        box = QHBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        box.addWidget(page.view_label)
        box.addWidget(toggle)
        self.tab_row.addWidget(holder)
        self._toggles[page] = holder

    def show_tab(self, index: int) -> None:
        self._build(index)
        self.stack.setCurrentIndex(index)
        if self.tab_buttons:
            self.tab_buttons[index].setChecked(True)
        current = self.stack.widget(index)
        for page, holder in self._toggles.items():
            holder.setVisible(page is current)

    def tab_names(self) -> list[str]:
        return [b.text().replace("&&", "&") for b in self.tab_buttons] or [self.title]

    def current_tab(self) -> int:
        return self.stack.currentIndex()
