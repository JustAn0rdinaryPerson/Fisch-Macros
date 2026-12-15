"""Help page: basic setup steps and answers to common questions, with a search box.

The text lives in data/help.json so it is easy to update without touching code.
"""
from __future__ import annotations

import html
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QPushButton, QVBoxLayout, QWidget

from fisch_macro.paths import resource_dir
from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, label


def load_help() -> dict:
    return json.loads((resource_dir() / "data" / "help.json").read_text(encoding="utf-8"))


class Question(QWidget):
    """A question that opens to show its answer."""

    def __init__(self, q: str, a: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        self.q, self.a = q, a
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.button = QPushButton("▸  " + q)
        self.button.setObjectName("Link")
        self.button.setFlat(True)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setStyleSheet("text-align: left; font-weight: 600;")
        self.button.clicked.connect(lambda: self.set_open(not self.answer.isVisible()))
        lay.addWidget(self.button)
        self.answer = label(a, "Muted", wrap=True)
        self.answer.setContentsMargins(22, 0, 0, 6)
        self.answer.hide()
        lay.addWidget(self.answer)

    def set_open(self, on: bool) -> None:
        self.answer.setVisible(on)
        self.button.setText(("▾  " if on else "▸  ") + self.q)

    def matches(self, words: list[str]) -> bool:
        text = (self.q + " " + self.a).casefold()
        return all(w in text for w in words)


class HelpPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Help", "How to set everything up, and answers to common questions.",
                         max_width=860, parent=parent)
        data = load_help()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search help, for example: shake, hotkeys, monitor")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.content.addWidget(self.search)

        setup = Card("Set up in 7 steps")
        self.steps: list[tuple[QWidget, str]] = []
        for i, step in enumerate(data["setup"], start=1):
            w = label(f"<b>{i}. {html.escape(step['title'])}</b><br>{html.escape(step['text'])}", "", wrap=True)
            setup.body.addWidget(w)
            self.steps.append((w, (step["title"] + " " + step["text"]).casefold()))
        self.setup_card = setup
        self.content.addWidget(setup)

        faq = Card("Questions")
        self.questions = [Question(item["q"], item["a"]) for item in data["faq"]]
        for q in self.questions:
            faq.body.addWidget(q)
        self.none = label("Nothing found. Try another word, or open an issue on the project's GitHub page.",
                          "Faint", wrap=True)
        self.none.hide()
        faq.body.addWidget(self.none)
        self.content.addWidget(faq)
        self.content.addStretch(1)

    def filter(self, text: str) -> None:
        words = text.casefold().split()
        shown_steps = 0
        for w, body in self.steps:
            ok = all(x in body for x in words)
            w.setVisible(ok)
            shown_steps += ok
        self.setup_card.setVisible(shown_steps > 0)
        shown = 0
        for q in self.questions:
            ok = q.matches(words)
            q.setVisible(ok)
            q.set_open(ok and bool(words))
            shown += ok
        self.none.setVisible(shown == 0 and shown_steps == 0)
