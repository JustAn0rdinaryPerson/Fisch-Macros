"""Shared page scaffolding and the generic settings page."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from fisch_macro.settings import schema
from fisch_macro.ui.widgets import SettingRow, label


class Page(QScrollArea):
    """A scrollable page with a heading, on a transparent background so the sea shows through."""

    def __init__(self, ctx, title: str, intro: str = "", max_width: int | None = None, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.pal = ctx.palette
        self.setObjectName("PageScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("PageBody")
        self.setWidget(holder)
        self.viewport().setAutoFillBackground(False)
        holder.setAutoFillBackground(False)
        outer = QHBoxLayout(holder)
        outer.setContentsMargins(24, 20, 24, 88)
        inner = QWidget()
        inner.setObjectName("Transparent")
        if max_width:
            inner.setMaximumWidth(max_width)
        outer.addWidget(inner, 1)
        if max_width:
            outer.addStretch(0)
        self.content = QVBoxLayout(inner)
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.heading = label(title, "H1")
        head.addWidget(self.heading)
        self.head_extra = head
        head.addStretch(1)
        self.content.addLayout(head)
        if intro:
            self.content.addWidget(label(intro, "Faint", wrap=True))


class SettingsBlock(QWidget):
    """Rows for one or more settings groups, kept in sync with the store."""

    def __init__(self, ctx, group_keys: list[str], show_titles: bool = True, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Transparent")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.rows: dict[str, SettingRow] = {}
        for key in group_keys:
            g = schema.group(key)
            if show_titles:
                lay.addSpacing(4)
                lay.addWidget(label(g.title, "H2"))
                if g.intro:
                    lay.addWidget(label(g.intro, "Faint", wrap=True))
            for s in g.settings:
                row = SettingRow(s, ctx.palette)
                row.changed.connect(ctx.set)
                self.rows[s.path] = row
                lay.addWidget(row)
        self.refresh()
        ctx.values_reloaded.connect(self.refresh)
        ctx.setting_changed.connect(self._one_changed)

    def refresh(self) -> None:
        for path, row in self.rows.items():
            row.set_value(self.ctx.get(path))

    def _one_changed(self, path: str, value) -> None:
        row = self.rows.get(path)
        if row is not None and row._value != value:
            row.set_value(value)


class SettingsPage(Page):
    def __init__(self, ctx, title: str, intro: str, group_keys: list[str], top: QWidget | None = None,
                 parent=None):
        super().__init__(ctx, title, intro, max_width=860, parent=parent)
        if top is not None:
            self.content.addWidget(top)
        self.block = SettingsBlock(ctx, group_keys)
        self.content.addWidget(self.block)
        self.content.addStretch(1)
