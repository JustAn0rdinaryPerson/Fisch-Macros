"""Shared page scaffolding and the generic settings page."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from fisch_macro.settings import schema
from fisch_macro.ui.widgets import SettingRow, ToggleSwitch, connect_alive, label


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
        outer.setContentsMargins(10, 14, 10, 28)
        inner = QWidget()
        inner.setObjectName("Transparent")
        if max_width:
            inner.setMaximumWidth(max_width)
        outer.addWidget(inner, 1)
        if max_width:
            outer.addStretch(0)
        self.content = QVBoxLayout(inner)
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.heading = label(title, "H1")
        head.addWidget(self.heading)
        self.head_extra = head
        head.addStretch(1)
        self.content.addLayout(head)
        if intro:
            self.content.addWidget(label(intro, "Faint", wrap=True))

    def add_view_toggle(self) -> None:
        """The Advanced switch in the page heading (general.show_advanced): off shows the Basic view."""
        if getattr(self, "view_toggle", None) is not None:
            return
        self.view_label = label("Advanced", "Muted")
        self.head_extra.addWidget(self.view_label)
        self.view_toggle = ToggleSwitch(self.pal)
        self.view_toggle.setToolTip("Shows every setting. Off shows only the few that most people need.")
        self.view_toggle.setAccessibleName("Show advanced settings")
        self.view_toggle.setChecked(bool(self.ctx.get("general.show_advanced")))
        self.view_toggle.toggled.connect(lambda on: self.ctx.get("general.show_advanced") != on
                                         and self.ctx.set("general.show_advanced", on))
        self.head_extra.addWidget(self.view_toggle)
        sync = lambda *_a: self.view_toggle.setChecked(bool(self.ctx.get("general.show_advanced")))  # noqa: E731
        connect_alive(self.ctx.setting_changed, self, lambda path, _v: path == "general.show_advanced" and sync())
        self.ctx.values_reloaded.connect(sync)


class SettingsBlock(QWidget):
    """Rows for one or more settings groups, kept in sync with the store. `extra`: single settings of other
    groups to show under the last one too; both places change the same value."""

    def __init__(self, ctx, group_keys: list[str], show_titles: bool = True, parent=None,
                 extra: tuple[str, ...] = ()):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Transparent")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.rows: dict[str, SettingRow] = {}
        self.off: set[str] = set()      # rows that don't apply right now (e.g. affixes on a normal rod)
        self.headers: list[tuple[list[QWidget], list[str]]] = []   # a group's title widgets and its rows
        for key in group_keys:
            g = schema.group(key)
            heads: list[QWidget] = []
            if show_titles:
                heads.append(label(g.title, "H2"))
                if g.intro:
                    heads.append(label(g.intro, "Faint", wrap=True))
                for w in heads:
                    lay.addWidget(w)
            settings = list(g.settings)
            if key == group_keys[-1]:
                settings += [schema.setting(path) for path in extra]
            for s in settings:
                row = SettingRow(s, ctx.palette)
                row.changed.connect(ctx.set)
                self.rows[s.path] = row
                lay.addWidget(row)
            self.headers.append((heads, [s.path for s in settings]))
        self.hidden_note = label("Some settings are hidden because they tune themselves or rarely need "
                                 "changing. Turn on Advanced (top right) to see them all.", "Faint", wrap=True)
        lay.addWidget(self.hidden_note)
        self.refresh()
        self.apply_view()
        ctx.values_reloaded.connect(self.refresh)
        ctx.values_reloaded.connect(self.apply_view)
        ctx.setting_changed.connect(self._one_changed)

    @property
    def has_advanced(self) -> bool:
        return any(not row.s.basic for row in self.rows.values())

    def apply_view(self) -> None:
        """Basic view: only the key settings. Advanced (general.show_advanced): every setting."""
        advanced = bool(self.ctx.get("general.show_advanced"))
        for path, row in self.rows.items():
            row.setVisible((advanced or row.s.basic) and path not in self.off)
        for heads, paths in self.headers:
            shown = any(self.rows[p].s.basic for p in paths) or advanced
            for w in heads:
                w.setVisible(shown)
        self.hidden_note.setVisible(not advanced and self.has_advanced)

    def refresh(self) -> None:
        for path, row in self.rows.items():
            row.set_value(self.ctx.get(path))

    def _one_changed(self, path: str, value) -> None:
        if path == "general.show_advanced":
            self.apply_view()
        row = self.rows.get(path)
        if row is not None and row._value != value:
            row.set_value(value)


class SettingsPage(Page):
    def __init__(self, ctx, title: str, intro: str, group_keys: list[str], top: QWidget | None = None,
                 parent=None, extra: tuple[str, ...] = ()):
        super().__init__(ctx, title, intro, max_width=920, parent=parent)
        if top is not None:
            self.content.addWidget(top)
        self.block = SettingsBlock(ctx, group_keys, extra=extra)
        self.content.addWidget(self.block)
        self.content.addStretch(1)
        if self.block.has_advanced:
            self.add_view_toggle()
