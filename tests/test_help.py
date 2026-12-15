"""Help page: content loads, every entry is filled in, search finds answers."""


def test_help_content_is_complete():
    from fisch_macro.ui.pages.help import load_help
    data = load_help()
    assert len(data["setup"]) == 7 and len(data["faq"]) >= 10
    for step in data["setup"]:
        assert step["title"].strip() and len(step["text"]) > 40
    for item in data["faq"]:
        assert item["q"].strip() and len(item["a"]) > 40
    text = str(data).lower()
    for bad in ("c:\\\\users", "@gmail", "http://"):
        assert bad not in text


def test_help_search(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.help import HelpPage
    page = HelpPage(AppContext())
    page.search.setText("SHAKE")
    shown = [q for q in page.questions if q.isVisibleTo(page)]
    assert shown and all("shake" in (q.q + q.a).lower() for q in shown)
    assert all(q.answer.isVisibleTo(page) for q in shown)        # matching answers open
    page.search.setText("zzzz nothing")
    assert page.none.isVisibleTo(page) and not page.setup_card.isVisibleTo(page)
    page.search.setText("")
    assert all(q.isVisibleTo(page) for q in page.questions) and not page.none.isVisibleTo(page)
