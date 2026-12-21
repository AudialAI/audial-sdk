"""
Unit tests for audial.add_vocals and `audial add-vocals`.

The HTTP layer (requests.Session on AudialProxy) and download_file are mocked:
no real network calls are made.
"""

import os
import sys
from unittest import mock

import pytest

import audial
from audial.api.exceptions import AudialAPIError, AudialError
from audial.api.proxy import AudialProxy

mashup_mod = sys.modules["audial.functions.mashup"]
add_vocals_mod = sys.modules["audial.functions.add_vocals"]

STORE = "https://storage.googleapis.com/bucket/test-user-id/execution/av1"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(mashup_mod.time, "sleep", lambda s: None)


@pytest.fixture
def downloads(monkeypatch):
    saved = []

    def fake_download(url, destination):
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        with open(destination, "wb") as f:
            f.write(b"audio")
        saved.append((url, destination))
        return destination

    monkeypatch.setattr(mashup_mod, "download_file", fake_download)
    monkeypatch.setattr(add_vocals_mod, "download_file", fake_download)
    return saved


def record(stage, state="processing"):
    return {"exeId": "av1", "state": state, "mashupRun": {"mode": "add-vocals", "stage": stage}}


def completed(fmt="mp3"):
    run = {
        "mode": "add-vocals",
        "stage": "completed",
        "plan": {"tempo": {"a_bpm": 92.5}, "key": {"a": "Amin"}},
        "render": {
            "duration_s": 61.0,
            "files": {
                "mashup": f"{STORE}%2Fmashup%2Fmashup.{fmt}",
                "mashup_vocal": f"{STORE}%2Fmashup%2Fmashup_vocal.{fmt}",
            },
        },
    }
    return {"exeId": "av1", "state": "completed", "mashupRun": run}


class Api:
    def __init__(self, fake_response, records, start=None):
        self.fake_response = fake_response
        self.records = list(records)
        self.start = start or fake_response(202, {"exeId": "av1", "state": "processing"})
        self.posts = []

    def post(self, url, headers=None, json=None, files=None, timeout=None):
        self.posts.append((url, json))
        if url.endswith("/upload"):
            name = files["file"][0]
            return self.fake_response(200, {"filename": name, "url": f"{STORE}/upload/{name}"})
        return self.start

    def get(self, url, headers=None, timeout=None):
        rec = self.records.pop(0) if len(self.records) > 1 else self.records[0]
        return self.fake_response(200, rec)


def install(monkeypatch, api):
    real_init = AudialProxy.__init__

    def init(self, api_key=None):
        real_init(self, api_key=api_key)
        self.session.post = api.post
        self.session.get = api.get

    monkeypatch.setattr(AudialProxy, "__init__", init)


def beat(tmp_path, name="My Beat.mp3"):
    path = tmp_path / name
    path.write_bytes(b"ID3beat")
    return str(path)


def test_posts_beat_lyrics_prompt_language(tmp_path, fake_response, monkeypatch, downloads):
    api = Api(fake_response, [completed()])
    install(monkeypatch, api)

    audial.add_vocals(beat(tmp_path), "la la la", prompt="warm soul", vocal_language="fr",
                      results_folder=str(tmp_path / "out"))  # fmt: skip

    start_url, body = api.posts[-1]
    assert start_url.endswith("/functions/add-vocals")
    assert body == {
        "userId": "test-user-id",
        "beat": {"original": {"filename": "My Beat.mp3", "url": f"{STORE}/upload/My Beat.mp3"}},
        "lyrics": "la la la",
        "prompt": "warm soul",
        "vocalLanguage": "fr",
        "format": "mp3",
    }


def test_prompt_is_left_out_when_none_and_an_analysis_id_is_reused(tmp_path, fake_response, monkeypatch, downloads):
    api = Api(fake_response, [completed("wav")])
    install(monkeypatch, api)

    audial.add_vocals("-P8kJ_MbP2JmCG_XmiKF", "words", audio_format="wav", results_folder=str(tmp_path))

    assert len(api.posts) == 1
    body = api.posts[0][1]
    assert body["beat"] == {"exeId": "-P8kJ_MbP2JmCG_XmiKF"}
    assert "prompt" not in body
    assert body["vocalLanguage"] == "en" and body["format"] == "wav"


def test_uploads_a_local_beat_first(tmp_path, fake_response, monkeypatch, downloads):
    api = Api(fake_response, [completed()])
    install(monkeypatch, api)

    audial.add_vocals(beat(tmp_path), "words", results_folder=str(tmp_path))

    [upload, start] = api.posts
    assert upload[0].endswith("/files/test-user-id/upload")
    assert start[0].endswith("/functions/add-vocals")


def test_downloads_mix_and_vocal_with_beat_based_names(tmp_path, fake_response, monkeypatch, downloads):
    api = Api(fake_response, [record("generating"), completed()])
    install(monkeypatch, api)

    result = audial.add_vocals(beat(tmp_path), "words", results_folder=str(tmp_path / "out"))

    folder = str(tmp_path / "out" / "av1_add_vocals")
    assert result["exe_id"] == "av1"
    assert result["mix"] == os.path.join(folder, "My Beat_with_vocals.mp3")
    assert result["vocal"] == os.path.join(folder, "My Beat_vocals.mp3")
    assert result["bpm"] == 92.5 and result["key"] == "Amin"
    assert result["files_folder"] == folder
    assert os.path.isfile(result["mix"]) and os.path.isfile(result["vocal"])
    assert [u for u, _ in downloads] == [
        f"{STORE}%2Fmashup%2Fmashup.mp3",
        f"{STORE}%2Fmashup%2Fmashup_vocal.mp3",
    ]


def test_reports_stages_generating_to_completed_via_on_progress(tmp_path, fake_response, monkeypatch, downloads, capsys):
    stages = ["generating", "preparing", "planning", "rendering"]
    api = Api(fake_response, [record(s) for s in stages] + [completed()])
    install(monkeypatch, api)
    seen = []

    audial.add_vocals(beat(tmp_path), "words", results_folder=str(tmp_path),
                      on_progress=lambda r: seen.append((r.get("mashupRun") or {}).get("stage")))  # fmt: skip

    assert [s for s in seen if s] == stages + ["completed"]
    assert "writing and singing the vocals" in capsys.readouterr().out


def test_raises_audial_api_error_with_the_api_message_on_failure(tmp_path, fake_response, monkeypatch, downloads):
    failed = {
        "exeId": "av1",
        "state": "failed",
        "error": "The lyrics could not be sung.",
        "mashupRun": {"stage": "generating", "errorCode": "VOCALS_FAILED"},
    }
    install(monkeypatch, Api(fake_response, [failed]))
    with pytest.raises(AudialAPIError, match="could not be sung") as raised:
        audial.add_vocals(beat(tmp_path), "words")
    assert raised.value.code == "VOCALS_FAILED"
    assert str(raised.value) == "Add Vocals failed: The lyrics could not be sung. (VOCALS_FAILED)"
    assert downloads == []


def test_bad_inputs_are_refused_before_anything_is_sent(tmp_path, fake_response, monkeypatch):
    api = Api(fake_response, [completed()])
    install(monkeypatch, api)
    with pytest.raises(AudialError, match="lyrics"):
        audial.add_vocals(beat(tmp_path), "   ")
    with pytest.raises(AudialError, match="format"):
        audial.add_vocals(beat(tmp_path), "words", audio_format="flac")
    with pytest.raises(AudialError, match="File not found"):
        audial.add_vocals(str(tmp_path / "missing.mp3"), "words")
    assert api.posts == []


def _cli(argv):
    from audial.cli import commands
    with mock.patch.object(sys, "argv", ["audial"] + argv), \
            mock.patch("audial.cli.commands.warmup_reporter", return_value=None):
        return commands.cli()


CLI_RESULT = {"exe_id": "av1", "mix": "o/mix.mp3", "vocal": "o/vox.mp3", "bpm": 92.5, "key": "Amin",
              "files_folder": "o"}  # fmt: skip


def test_cli_reads_lyrics_file(tmp_path):
    lyrics = tmp_path / "lyrics.txt"
    lyrics.write_text("line one\nline two\n", encoding="utf-8")
    with mock.patch("audial.cli.commands.add_vocals", return_value=CLI_RESULT) as run:
        _cli(["add-vocals", "beat.mp3", "--lyrics-file", str(lyrics), "--style", "dreamy",
              "--language", "es", "--format", "wav"])  # fmt: skip
    assert run.call_args.args == ("beat.mp3", "line one\nline two\n")
    kwargs = run.call_args.kwargs
    assert kwargs["prompt"] == "dreamy"
    assert kwargs["vocal_language"] == "es"
    assert kwargs["audio_format"] == "wav"


def test_cli_takes_lyrics_text_and_defaults():
    with mock.patch("audial.cli.commands.add_vocals", return_value=CLI_RESULT) as run:
        _cli(["add-vocals", "beat.mp3", "--lyrics", "hello"])
    assert run.call_args.args == ("beat.mp3", "hello")
    kwargs = run.call_args.kwargs
    assert kwargs["prompt"] is None and kwargs["vocal_language"] == "en" and kwargs["audio_format"] == "mp3"


def test_cli_needs_lyrics():
    with pytest.raises(SystemExit):
        _cli(["add-vocals", "beat.mp3"])


def test_cancelled_and_timeout_messages_say_add_vocals_not_mashup(tmp_path, fake_response, monkeypatch):
    install(monkeypatch, Api(fake_response, [record("generating", "cancelled")]))
    with pytest.raises(AudialAPIError) as raised:
        audial.add_vocals(beat(tmp_path), "words")
    assert str(raised.value) == "Add Vocals was cancelled."

    install(monkeypatch, Api(fake_response, [record("rendering")]))
    with pytest.raises(AudialAPIError) as raised:
        audial.add_vocals(beat(tmp_path), "words", max_wait=0)
    assert "look for run av1 later" in str(raised.value)
    assert "mashup" not in str(raised.value).lower()


def test_mashup_failure_wording_is_unchanged():
    failed = {"state": "failed", "error": "Song B has no vocals to use.", "mashupRun": {"errorCode": "NO_VOCALS"}}
    assert str(mashup_mod._failure(failed)) == "mashup failed: Song B has no vocals to use. (NO_VOCALS)"
    assert str(mashup_mod._failure({"state": "cancelled"})) == "The mashup was cancelled."


def test_cli_preflight_names_generate_music(tmp_path):
    from audial import warmup

    names = []
    with mock.patch.object(warmup.WarmupReporter, "preflight",
                           lambda self, function, api_key=None: names.append(function)), \
            mock.patch("audial.cli.commands.add_vocals", return_value=CLI_RESULT), \
            mock.patch.object(sys, "argv", ["audial", "add-vocals", "beat.mp3", "--lyrics", "hi"]):
        from audial.cli import commands
        commands.cli()
    assert names == ["generate_music"]
