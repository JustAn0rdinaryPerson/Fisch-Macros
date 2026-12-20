"""The Discord bot: fish prices, server setup, posting, commands and the live connection (all faked, no network)."""
import json
import time

import pytest

from fisch_macro.core import worth
from fisch_macro.core.stats import CatchRecord, SessionStats

TOKEN = "MTIzNDU2Nzg5MDEyMzQ1Njc4.GAbcde.ThisIsNotARealTokenJustAShapeForTests12345"


# ------------------------------------------------------------------ prices
def test_fish_value_follows_the_wiki_example():
    carp = worth.find_fish("grey carp")
    assert carp and carp.rarity == "Uncommon"
    assert worth.value(carp, 5.8) == 92                    # ceil(15.71 x 5.8)
    assert worth.value(carp, 5.8, ["Shiny"]) == 171        # ceil(92 x 1.85), the wiki's worked example


def test_catch_names_are_split_into_mutations_and_fish():
    assert worth.split_name("Shiny Albino Grey Carp") == (["Shiny", "Albino"], "Grey Carp")
    assert worth.split_name("Carp") == ([], "Carp")
    p = worth.price("Shiny Grey Carp", 5.8)
    assert p.value == 171 and p.mutations == ["Shiny"] and p.label == "Shiny Grey Carp"
    assert worth.price("Not A Fish", 3).value is None
    assert worth.price("Carp", None).value is None
    assert worth.price("Megalodon", 60000).rare
    assert worth.money(1234567) == "C$1,234,567"


def test_wiki_data_files_are_complete():
    from fisch_macro.paths import resource_dir
    fish = json.loads((resource_dir() / "data" / "fish.json").read_text(encoding="utf-8"))["fish"]
    muts = json.loads((resource_dir() / "data" / "mutations.json").read_text(encoding="utf-8"))["mutations"]
    assert len(fish) > 1500 and len(muts) > 300
    assert all(f["base_kg"] > 0 and f["base_value"] >= 0 for f in fish)
    assert len({f["name"].lower() for f in fish}) == len(fish)


# ------------------------------------------------------------------ token and addresses
def test_token_checks_and_invite_link():
    from fisch_macro.discord import api
    assert api.valid_token(TOKEN) and not api.valid_token("hello") and not api.valid_token(TOKEN + " x")
    assert api.app_id_from_token(TOKEN) == "123456789012345678"
    url = api.invite_url("123456789012345678")
    assert url.startswith("https://discord.com/oauth2/authorize?client_id=123456789012345678")
    assert f"permissions={api.PERMISSIONS}" in url and api.PERMISSIONS == 3088   # view, send, manage channels
    assert api.invite_url("x") == ""
    assert api.plain("@everyone [link](https://x) **bold**") == "\\@everyone \\[link\\]\\(https\\://x\\) \\*\\*bold\\*\\*"


class FakeResp:
    def __init__(self, body=b"{}"):
        self.body = body

    def read(self, _n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_rest_only_calls_discord_and_waits_when_told(monkeypatch):
    import io
    import urllib.error
    from fisch_macro.discord import api
    calls, slept = [], []

    class Opener:
        def open(self, req, timeout):
            calls.append((req.get_method(), req.full_url, req.get_header("Authorization")))
            if len(calls) == 1:
                raise urllib.error.HTTPError(req.full_url, 429, "slow", {}, io.BytesIO(b'{"retry_after": 0.5}'))
            return FakeResp(b'{"id": "42"}')

    rest = api.Rest(TOKEN, opener=Opener(), sleep=slept.append)
    assert rest.send("123456789012345678", "hi") == "42"
    assert slept == [0.5] and len(calls) == 2
    assert all(u.startswith("https://discord.com/api/v10/channels/123456789012345678/messages") for _m, u, _a in calls)
    assert calls[0][2] == f"Bot {TOKEN}"
    with pytest.raises(api.DiscordError):
        rest.call("GET", "https://evil.example/x")
    with pytest.raises(api.DiscordError):
        rest.call("GET", "/../../x")
    with pytest.raises(api.DiscordError):
        rest.send("123; DROP", "x")

    class Denied:
        def open(self, req, timeout):
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b""))
    with pytest.raises(api.DiscordError) as err:
        api.Rest(TOKEN, opener=Denied()).call("GET", "/users/@me")
    assert err.value.status == 401 and TOKEN not in str(err.value)


# ------------------------------------------------------------------ server setup
class FakeRest:
    """Stands in for Discord: keeps channels and records every call."""

    def __init__(self, *_a, **_k):
        pass

    channels: list = []
    calls: list = []
    sent: list = []
    edits: list = []
    replies: list = []
    next_id = 1000

    @classmethod
    def reset(cls):
        cls.channels, cls.calls, cls.sent, cls.edits, cls.replies, cls.next_id = [], [], [], [], [], 1000
        cls.full = []

    def call(self, method, path, body=None, auth=True):
        FakeRest.calls.append((method, path))
        if path == "/users/@me":
            return {"id": "123456789012345678", "username": "Parallax Bot"}
        if path == "/users/@me/guilds":
            return [{"id": "555555555555555555", "name": "My server"}]
        if path.endswith("/channels") and method == "GET":
            return list(FakeRest.channels)
        if path.endswith("/channels") and method == "POST":
            FakeRest.next_id += 1
            ch = dict(body, id=str(100000000000000000 + FakeRest.next_id))
            FakeRest.channels.append(ch)
            return ch
        if path.startswith("/guilds/") and method == "GET":
            return {"id": "555555555555555555", "name": "My server", "owner_id": "777777777777777777"}
        return None

    def send(self, cid, text):
        FakeRest.sent.append((cid, text))
        return str(900000000000000000 + len(FakeRest.sent))

    def edit(self, cid, mid, text):
        FakeRest.edits.append((cid, mid, text))

    full: list = []          # (text, private, picture) for every reply

    def reply(self, iid, itoken, text, private=False, picture=None):
        FakeRest.replies.append(text)
        FakeRest.full.append((text, private, picture))


def test_setup_makes_channels_once_and_adds_commands():
    from fisch_macro.discord import layout
    FakeRest.reset()
    out = layout.set_up(FakeRest(), "555555555555555555", "123456789012345678")
    assert out["owner_id"] == "777777777777777777" and set(out["channels"]) == set(layout.KEYS)
    names = {c["name"] for c in FakeRest.channels}
    assert {"ask-the-bot", "event-alerts", "fish-worth", "logs", "catches", "Parallax"} <= names
    assert ("PUT", "/applications/123456789012345678/guilds/555555555555555555/commands") in FakeRest.calls
    again = layout.set_up(FakeRest(), "555555555555555555", "123456789012345678")
    assert again["made"] == [] and again["channels"] == out["channels"]       # safe to run again
    assert not any(m == "DELETE" for m, _p in FakeRest.calls)                 # never deletes anything


class FakeGateway:
    started = 0

    def __init__(self, token, on_interaction, on_status):
        self.on_interaction = on_interaction

    def start(self):
        FakeGateway.started += 1

    def stop(self):
        pass


class FakeWebhook:
    def __init__(self, url="https://discord.com/api/webhooks/1/x"):
        self.url, self.posted = url, []

    def loader(self):
        return self.url

    def post(self, text, on_result=None, wait=False):
        self.posted.append(text)
        return True


def _hub(home, ready=True):
    from fisch_macro.discord.api import Config
    from fisch_macro.discord.hub import DiscordHub
    FakeRest.reset()
    hook = FakeWebhook()
    hub = DiscordHub(config=Config(), webhook=hook, rest_factory=FakeRest, gateway_factory=FakeGateway)
    if ready:
        assert hub.save_token(TOKEN).startswith("https://discord.com/oauth2/authorize?client_id=123456789012345678")
        hub.set_up("555555555555555555")
    return hub, hook


def _drain(hub):
    deadline = time.time() + 5
    while (hub._q.unfinished_tasks or not hub._q.empty()) and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.1)


def test_hub_falls_back_to_the_webhook_until_the_bot_is_set_up(home, monkeypatch):
    from fisch_macro.discord import hub as hubmod
    monkeypatch.setattr(hubmod, "CHANNEL_GAP_S", 0)
    hub, hook = _hub(home, ready=False)
    assert hub.post("event!", channel="alerts") and hook.posted == ["event!"]
    assert not hub.post("a catch", channel="catches")                 # webhook only ever got alerts
    hub, hook = _hub(home)
    assert hub.config.ready and FakeGateway.started
    assert hub.post("event!", channel="alerts") and hook.posted == []
    _drain(hub)
    alerts_id = hub.config.channel("alerts")
    assert (alerts_id, "event!") in FakeRest.sent
    hub.enabled["catches"] = False
    assert not hub.post("a catch", channel="catches")
    hub.shutdown()


def test_worth_board_is_one_message_kept_up_to_date(home, monkeypatch):
    from fisch_macro.discord import hub as hubmod
    monkeypatch.setattr(hubmod, "CHANNEL_GAP_S", 0)
    hub, _ = _hub(home)
    before = len(FakeRest.sent)
    hub.board("worth", "total 1")
    _drain(hub)
    hub.board("worth", "total 2")
    hub.board("worth", "total 3")
    _drain(hub)
    assert len(FakeRest.sent) == before + 1                           # one message...
    assert FakeRest.edits and FakeRest.edits[-1][2] == "total 3"      # ...edited to the newest total
    hub.new_board("worth")
    hub.board("worth", "new run")
    _drain(hub)
    assert FakeRest.sent[-1][1] == "new run"
    hub.shutdown()


def test_commands_answer_only_the_owner_in_their_server(home):
    hub, _ = _hub(home)
    stats = SessionStats(rod="Steady Rod")
    stats.resume_clock(time.time() - 3600)
    stats.record(CatchRecord(time.time(), True, reel_s=3, fish="Shiny Grey Carp", kg=5.8))
    stats.record(CatchRecord(time.time(), False, reason="escaped"))
    from fisch_macro.discord.answers import Live
    hub.source.live = lambda: Live(stats=stats, running=True, rod="Steady Rod")

    def ask(name, user="777777777777777777", guild="555555555555555555", options=()):
        FakeRest.replies.clear()
        hub.handle_interaction({"type": 2, "id": "111111111111111111", "token": "t" * 40, "guild_id": guild,
                                "member": {"user": {"id": user}},
                                "data": {"name": name, "options": [dict(name=k, value=v) for k, v in options]}})
        return FakeRest.replies[-1]

    assert "C$171" in ask("worth")
    assert "Caught **1**" in ask("stats") and "Steady Rod" in ask("stats")
    assert "Only the server owner" in ask("stats", user="1234567890123456789")
    assert "only answer in the server" in ask("stats", guild="999999999999999999")
    hub.owner_only = False
    assert "Caught **1**" in ask("stats", user="1234567890123456789")
    assert "C$171" in ask("price", options=[("fish", "grey carp"), ("kg", 5.8), ("mutations", "Shiny")])
    assert "C$171" in ask("ask", options=[("question", "how much is a Shiny Grey Carp at 5.8 kg worth?")])
    assert "got away" in ask("ask", options=[("question", "why did fish get away?")])
    assert "/stats" in ask("help")
    hub.shutdown()


def test_history_questions(home):
    from fisch_macro.core.history import History
    from fisch_macro.discord import answers
    h = History(home / "history.db")
    now = time.time()
    for fish, kg, ok in (("Grey Carp", 5.8, 1), ("Megalodon", 60000, 1), ("Carp", 2, 0)):
        h.add_catch(CatchRecord(now, bool(ok), fish=fish, kg=kg, reason="" if ok else "escaped"), "Default",
                    "Steady Rod", "", False)
    s = SessionStats(rod="Steady Rod")
    s.records.append(CatchRecord(now, True))
    s._active_seconds = 1800
    h.add(s, "stopped by you", demo=False)
    h.close()
    src = answers.Source(history_path=home / "history.db")
    assert "2 fish caught, 1 got away" in answers.today(src)
    assert answers.best(src).index("Megalodon") < answers.best(src).index("Grey Carp")
    assert "caught it 1 time" in answers.fish_info(src, "megalodon")
    assert "stopped by you" in answers.sessions(src)
    assert "Steady Rod" in answers.rods(src)
    assert "I don't know a fish" in answers.fish_info(src, "zzzz")
    assert answers.ask(src, "what's the weather") .startswith("I'm not sure")
    assert "today" in answers.ask(src, "how much have i made today").lower()


# ------------------------------------------------------------------ live connection
class FakeWS:
    def __init__(self, frames):
        self.frames, self.sent, self.closed = list(frames), [], False

    def recv(self, timeout=None):
        if not self.frames:
            raise TimeoutError
        f = self.frames.pop(0)
        if isinstance(f, Exception):
            raise f
        return json.dumps(f)

    def send(self, text):
        self.sent.append(json.loads(text))

    def close(self):
        self.closed = True


def test_gateway_identifies_without_intents_and_passes_commands_on():
    from fisch_macro.discord.gateway import Gateway
    got, status = [], []

    class Closed(Exception):
        class rcvd:
            code = 4004
    ws = FakeWS([{"op": 10, "d": {"heartbeat_interval": 45000}},
                 {"op": 0, "s": 1, "t": "READY", "d": {"user": {"username": "Parallax Bot"}}},
                 {"op": 0, "s": 2, "t": "INTERACTION_CREATE", "d": {"type": 2, "id": "1"}},
                 Closed()])
    gw = Gateway(TOKEN, got.append, lambda t, ok: status.append((t, ok)), connect=lambda url: ws)
    gw.run()                                            # ends: 4004 means the token is wrong
    time.sleep(0.1)
    ident = ws.sent[0]
    assert ident["op"] == 2 and ident["d"]["intents"] == 0 and ident["d"]["token"] == TOKEN
    assert got == [{"type": 2, "id": "1"}]
    assert ("Online as Parallax Bot.", True) in status and "token is wrong" in gw.fatal
    with pytest.raises(ValueError):
        from fisch_macro.discord.gateway import _check_url
        _check_url("wss://evil.example/")


# ------------------------------------------------------------------ in the app
def test_app_posts_catches_and_page_builds(home, qapp, monkeypatch):
    from fisch_macro.discord import hub as hubmod
    monkeypatch.setattr(hubmod, "CHANNEL_GAP_S", 0)
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.discord import discord_page
    ctx = AppContext()
    hub = ctx.discord.hub
    assert ctx.notifier is hub
    posted = []
    monkeypatch.setattr(hub, "post", lambda text, on_result=None, wait=False, channel="alerts":
                        posted.append((channel, text)) or True)
    monkeypatch.setattr(hub, "bot_on", lambda channel: True)
    ctx.controller.engine.demo = False
    ctx.controller.stats.record(CatchRecord(time.time(), True, fish="Megalodon", kg=60000, reel_s=4))
    ctx.discord._catch(ctx.controller.stats.records[-1])
    chans = [c for c, _t in posted]
    assert "catches" in chans and "rare" in chans
    assert any("Megalodon" in t and "C$" in t for c, t in posted if c == "catches")
    ctx.discord._catch(CatchRecord(time.time(), False, reason="shake timeout"))
    assert posted[-1][0] == "lost" and "shake timeout" in posted[-1][1]
    ctx.controller.engine.demo = True                       # demo catches stay out by default
    n = len(posted)
    ctx.discord._catch(CatchRecord(time.time(), True, fish="Carp", kg=2))
    assert len(posted) == n
    import logging
    ctx.discord._log_line("12:00  Discord bot couldn't post", logging.WARNING)   # never loops its own errors
    ctx.discord._log_line("12:00  Could not find the reel", logging.WARNING)
    ctx.discord._log_line("12:00  Cast", logging.INFO)
    ctx.discord._flush_logs()
    assert posted[-1][0] == "logs" and "reel" in posted[-1][1] and "Discord" not in posted[-1][1]
    page = discord_page(ctx)
    assert not page.setup_button.isEnabled()                # needs a token first
    hub.shutdown()


# ------------------------------------------------------------------ the easy way: webhooks, no bot
HOOK_A = "https://discord.com/api/webhooks/111111/" + "a" * 40
HOOK_B = "https://discord.com/api/webhooks/222222/" + "b" * 40


class FakeHookSender:
    def __init__(self):
        self.sent, self.edits, self.kept = [], [], 0

    def send(self, url, text):
        self.sent.append((url, text))

    def send_kept(self, url, text):
        self.kept += 1
        self.sent.append((url, text))
        return f"9000{self.kept}"

    def edit(self, url, mid, text):
        self.edits.append((url, mid, text))


def test_webhooks_are_kept_encrypted_and_checked(home):
    from fisch_macro import notify
    hooks = notify.Webhooks()
    with pytest.raises(notify.NotifyError):
        hooks.set("catches", "https://example.com/api/webhooks/1/abc")
    hooks.set("catches", HOOK_A)
    raw = hooks.path.read_text(encoding="utf-8")
    assert HOOK_A not in raw and "a" * 40 not in raw
    assert notify.Webhooks().get("catches") == HOOK_A
    hooks.set("catches", "")
    assert notify.Webhooks().all() == {}


def test_without_a_bot_posts_go_to_each_channels_webhook(home, monkeypatch):
    from fisch_macro import notify
    from fisch_macro.discord import hub as hubmod
    from fisch_macro.discord.api import Config
    monkeypatch.setattr(hubmod, "CHANNEL_GAP_S", 0)
    hooks, sender, main = notify.Webhooks(), FakeHookSender(), FakeWebhook(url="")
    hub = hubmod.DiscordHub(config=Config(), webhook=main, rest_factory=FakeRest, gateway_factory=FakeGateway,
                            hooks=hooks, hook_sender=sender)
    assert not hub.post("a catch", channel="catches")              # nothing set up yet
    hooks.set("catches", HOOK_A)
    hooks.set(hubmod.EVERYTHING, HOOK_B)
    assert hub.post("a catch", channel="catches")
    assert hub.post("hourly", channel="hourly")                    # falls back to the "everything" hook
    assert not hub.can_post("ask")                                 # questions need the bot
    hub.board("worth", "total 1")
    _drain(hub)
    hub.board("worth", "total 2")
    _drain(hub)
    assert (HOOK_A, "a catch") in sender.sent and (HOOK_B, "hourly") in sender.sent
    assert sender.kept == 1 and sender.edits == [(HOOK_B, "90001", "total 2")]
    assert main.posted == []
    hub.enabled["catches"] = False
    assert not hub.post("a catch", channel="catches")
    hub.shutdown()


def test_webhook_edit_only_takes_message_ids(monkeypatch):
    from fisch_macro import notify
    calls = []
    monkeypatch.setattr(notify, "_call", lambda method, url, text: calls.append((method, url)) or b'{"id": "123456"}')
    assert notify.send_kept(HOOK_A, "hi") == "123456" and calls[-1] == ("POST", HOOK_A + "?wait=true")
    notify.edit(HOOK_A, "123456", "hi")
    assert calls[-1] == ("PATCH", HOOK_A + "/messages/123456")
    with pytest.raises(notify.NotifyError):
        notify.edit(HOOK_A, "../../evil", "hi")


def test_two_factor_error_says_what_to_do():
    from fisch_macro.discord.api import _http_error
    assert "2FA" in str(_http_error(403, 60003))
