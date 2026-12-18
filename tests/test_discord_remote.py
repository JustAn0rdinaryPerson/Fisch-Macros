"""Discord remote control (/stop, /pause, /resume, /screenshot): off by default and locked down."""
import json

from test_discord import TOKEN, FakeRest, _hub

GUILD, OWNER, OTHER = "555555555555555555", "777777777777777777", "888888888888888888"


def _ask(hub, name, user=OWNER, guild=GUILD, channel=None):
    FakeRest.full.clear()
    channel = channel or hub.config.channel("ask")
    hub.handle_interaction({"type": 2, "id": "111111111111111111", "token": "t" * 40, "guild_id": guild,
                            "channel_id": channel, "member": {"user": {"id": user}}, "data": {"name": name}})
    return FakeRest.full[-1]


def _remote_hub(home, monkeypatch):
    from fisch_macro.discord import hub as hubmod
    monkeypatch.setattr(hubmod, "CONTROL_GAP_S", 0)
    monkeypatch.setattr(hubmod, "SCREENSHOT_GAP_S", 0)
    hub, _hook = _hub(home)
    done = []
    hub.control = lambda name: done.append(name) or f"did {name}"
    hub.snapshot = lambda: b"\x89PNG fake"
    return hub, done


def test_remote_control_is_off_by_default(home, monkeypatch):
    hub, done = _remote_hub(home, monkeypatch)
    text, private, _pic = _ask(hub, "stop")
    assert "off" in text and private and done == []
    from fisch_macro.settings import schema
    assert schema.setting("discord.remote").default is False


def test_only_the_owner_in_their_server_and_channels(home, monkeypatch):
    hub, done = _remote_hub(home, monkeypatch)
    hub.remote = True
    hub.owner_only = False                       # "anyone can ask" never opens up control
    assert "owner" in _ask(hub, "stop", user=OTHER)[0]
    assert "server I was set up in" in _ask(hub, "stop", guild="999999999999999999")[0]
    assert "Fischy Macro channels" in _ask(hub, "stop", channel="123456789012345678")[0]
    assert done == []
    text, private, pic = _ask(hub, "pause")
    assert text == "did pause" and private and pic is None and done == ["pause"]


def test_screenshot_is_private_and_attached(home, monkeypatch):
    hub, _done = _remote_hub(home, monkeypatch)
    hub.remote = True
    text, private, pic = _ask(hub, "screenshot")
    assert pic == b"\x89PNG fake" and private
    hub.snapshot = lambda: None
    text, _p, pic = _ask(hub, "screenshot")
    assert pic is None and "isn't open" in text


def test_commands_are_rate_limited(home, monkeypatch):
    hub, done = _remote_hub(home, monkeypatch)
    from fisch_macro.discord import hub as hubmod
    monkeypatch.setattr(hubmod, "CONTROL_GAP_S", 60)
    hub.remote = True
    _ask(hub, "pause")
    assert "too many" in _ask(hub, "resume")[0] and done == ["pause"]


def test_control_commands_are_admin_only_and_only_added_when_on(home, monkeypatch):
    from fisch_macro.discord import layout
    names = {c["name"] for c in layout.commands(False)}
    assert not names & layout.CONTROL
    added = [c for c in layout.commands(True) if c["name"] in layout.CONTROL]
    assert {c["name"] for c in added} == {"stop", "pause", "resume", "screenshot"}
    assert all(c["default_member_permissions"] == "0" for c in added)
    assert "start" not in layout.CONTROL         # the macro can never be started from Discord


def test_turning_it_on_updates_the_servers_commands(home, monkeypatch):
    import threading
    hub, _done = _remote_hub(home, monkeypatch)
    puts = []
    orig = FakeRest.call

    def call(self, method, path, body=None, auth=True, raw=None):
        if method == "PUT":
            puts.append([c["name"] for c in body])
        return orig(self, method, path, body, auth)
    monkeypatch.setattr(FakeRest, "call", call)
    hub.sync_commands()                          # already matches (off): nothing sent
    hub.remote = True
    hub.sync_commands()
    for t in threading.enumerate():
        if t.name == "discord-commands":
            t.join(5)
    assert puts and "screenshot" in puts[-1] and hub.config.get("commands_remote") is True


def test_picture_upload_is_multipart_to_discord_only():
    from fisch_macro.discord import api
    body, ctype = api.multipart({"type": 4, "data": {"content": "x"}}, b"PNGDATA", "roblox.png")
    assert ctype.startswith("multipart/form-data; boundary=fischy")
    boundary = ctype.split("boundary=")[1]
    assert body.count(f"--{boundary}".encode()) == 3 and b"PNGDATA" in body
    payload = body.split(b"\r\n\r\n", 1)[1].split(b"\r\n", 1)[0]
    assert json.loads(payload)["type"] == 4

    sent = []

    class Opener:
        def open(self, req, timeout):
            sent.append((req.full_url, req.get_header("Content-type"), req.get_header("Authorization")))

            class R:
                def read(self, _n=-1):
                    return b""

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False
            return R()
    api.Rest(TOKEN, opener=Opener()).reply("111111111111111111", "t" * 40, "pic", private=True, picture=b"PNG")
    url, ctype, auth = sent[0]
    assert url.startswith("https://discord.com/api/v10/interactions/111111111111111111/")
    assert ctype.startswith("multipart/form-data") and auth is None      # interaction replies need no token


def test_app_runs_remote_commands_on_the_session(home, qapp):
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    ctx.set("general.engine", "demo")
    ctx.apply_engine_mode()
    bridge = ctx.discord
    assert bridge._control("stop") == "The macro is already stopped."
    assert bridge._control("pause") == "The macro isn't running."
    ctx.controller.start()
    assert bridge._control("resume") == "It isn't paused."
    assert bridge._control("pause") == "Pausing the macro." and ctx.controller.paused
    assert bridge._control("pause") == "Already paused."
    assert bridge._control("resume").startswith("Resuming") and not ctx.controller.paused
    ended = []
    ctx.controller.session_ended.connect(lambda s, reason: ended.append(reason))
    assert bridge._control("stop") == "Stopping the macro."
    assert not ctx.controller.running and ended == ["stopped from Discord"]
    ctx.shutdown()
