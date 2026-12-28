import sys
import types
import urllib.error

import pytest

from storyreel import llm, youtube


def test_reply_with_line_breaks_inside_strings_and_markdown(monkeypatch):
    reply = 'Sure!\n```json\n{"title": "**The Door**", "hook": "Knock.", "story": "First line.\nSecond [line](http://x.y)."}\n```'
    monkeypatch.setattr(llm, "complete", lambda *a: reply)
    story = llm.write_story("door")
    assert story.title == "The Door"
    assert story.body == "First line.\nSecond line."


def test_broken_json_is_explained():
    with pytest.raises(llm.LLMError, match="broken JSON"):
        llm.parse_json_reply('{"title": "a",}')


def test_unreachable_server_names_the_address(monkeypatch):
    def refuse(*a, **k):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(llm.urllib.request, "urlopen", refuse)
    with pytest.raises(llm.LLMError, match="could not reach http://localhost:1"):
        llm._post("http://localhost:1/v1/chat/completions", {}, {})


class RefreshError(Exception):
    pass


def test_expired_sign_in_asks_again(monkeypatch, tmp_path):
    """The Google libraries are replaced, so this runs without the youtube extra."""

    class Old:
        expired, refresh_token, valid = True, "r", False

        def refresh(self, request):
            raise RefreshError("invalid_grant")

    class New:
        valid = True

        def to_json(self):
            return "{}"

    flow = types.SimpleNamespace(run_local_server=lambda port: New())
    fakes = {
        "google.auth.exceptions": types.SimpleNamespace(RefreshError=RefreshError),
        "google.auth.transport.requests": types.SimpleNamespace(Request=object),
        "google.oauth2.credentials": types.SimpleNamespace(Credentials=types.SimpleNamespace(from_authorized_user_file=lambda *a: Old())),
        "google_auth_oauthlib.flow": types.SimpleNamespace(
            InstalledAppFlow=types.SimpleNamespace(from_client_secrets_file=lambda *a: flow)
        ),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)
    token, secret = tmp_path / "token.json", tmp_path / "client_secret.json"
    token.write_text("{}")
    secret.write_text("{}")
    monkeypatch.setattr(youtube, "TOKEN", token)

    assert isinstance(youtube._credentials(secret), New)


def test_missing_video_is_reported_before_sign_in(monkeypatch, tmp_path):
    for name in ("googleapiclient.discovery", "googleapiclient.http"):
        monkeypatch.setitem(sys.modules, name, types.SimpleNamespace(build=None, MediaFileUpload=None))
    with pytest.raises(RuntimeError, match="video not found"):
        youtube.upload(tmp_path / "none.mp4", "t")
