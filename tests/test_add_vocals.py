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


def completed(fmt="mp3", plan_warnings=None, render_warnings=None, exports=None):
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
    if plan_warnings is not None:
        run["plan"]["warnings"] = plan_warnings
    if render_warnings is not None:
        run["render"]["warnings"] = render_warnings
    if exports is not None:
        run["exports"] = exports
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
        if url.endswith("/export"):
            return self.fake_response(202, {"exeId": "av1", "export": {"state": "running", "count": 0}})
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


def test_progress_lines_speak_of_the_beat_and_vocals_never_songs_or_a_mashup(
    tmp_path, fake_response, monkeypatch, downloads, capsys
):
    stages = ["generating", "preparing", "planning", "rendering"]
    install(monkeypatch, Api(fake_response, [record(s) for s in stages] + [completed()]))

    audial.add_vocals(beat(tmp_path), "words", results_folder=str(tmp_path))

    lines = [line for line in capsys.readouterr().out.splitlines() if "Status:" in line]
    text = "\n".join(lines)
    for words in (
        "writing and singing the vocals",
        "reading the beat and the vocals",
        "lining the vocals up with the beat",
        "mixing the vocals onto the beat",
    ):
        assert f"Status: {words}" in text
    assert "mashup" not in text.lower() and "song" not in text.lower()


def test_mashup_progress_words_are_unchanged():
    assert mashup_mod._STAGES == {
        "preparing": "analysing both songs and splitting their stems",
        "planning": "lining up the songs",
        "rendering": "making the mashup",
    }


def test_warnings_are_the_renders_reworded_list_never_the_plans(tmp_path, fake_response, monkeypatch, downloads):
    done = completed(
        plan_warnings=["Song A's key is unknown, so neither song was shifted."],
        render_warnings=["The beat\u2019s key is unknown, so the vocals were not shifted.", 7],
    )
    install(monkeypatch, Api(fake_response, [done]))

    result = audial.add_vocals(beat(tmp_path), "words", results_folder=str(tmp_path))

    assert result["warnings"] == ["The beat\u2019s key is unknown, so the vocals were not shifted."]


def test_warnings_is_an_empty_list_when_there_are_none(tmp_path, fake_response, monkeypatch, downloads):
    install(monkeypatch, Api(fake_response, [completed(plan_warnings=["Song B's tempo is changed by 9%."])]))

    result = audial.add_vocals(beat(tmp_path), "words", results_folder=str(tmp_path))

    assert result["warnings"] == []


def test_cli_prints_the_warnings_and_how_to_get_the_ableton_project(capsys):
    with mock.patch("audial.cli.commands.add_vocals",
                    return_value=dict(CLI_RESULT, warnings=["The vocals started 40 ms late."])):  # fmt: skip
        _cli(["add-vocals", "beat.mp3", "--lyrics", "hello"])
    out = capsys.readouterr().out
    assert "Note: The vocals started 40 ms late." in out
    assert "audial mashup-export av1" in out


def test_mashup_export_makes_the_ableton_project_of_an_add_vocals_run(tmp_path, fake_response, monkeypatch, downloads):
    zipped = {"filename": "My Beat Project.zip", "url": f"{STORE}%2Fexport%2FMy%20Beat%20Project.zip"}
    records = [completed(exports={"als": {"state": "idle", "count": 1, "file": zipped, "warnings": []}})]
    api = Api(fake_response, records)
    install(monkeypatch, api)

    project = audial.mashup_export("av1", results_folder=str(tmp_path))

    url, body = api.posts[-1]
    assert url.endswith("/functions/mashup/av1/export")
    assert body == {"userId": "test-user-id", "format": "als"}
    assert project["ableton_project"].endswith("My Beat Project.zip")


def test_the_docs_say_how_to_get_the_ableton_project_the_limits_and_the_codes():
    doc = audial.add_vocals.__doc__
    assert "mashup_export(" in doc
    assert "30 s" in doc and "6 min" in doc
    for code in ("ADD_VOCALS_NOT_AVAILABLE", "BEAT_LENGTH_UNKNOWN", "SONG_TOO_SHORT", "SONG_TOO_LONG",
                 "GENERATION_FAILED", "NO_VOCALS"):  # fmt: skip
        assert code in doc
    assert "warnings" in doc


def test_cli_help_says_4_credits_and_names_mashup_export(capsys):
    with pytest.raises(SystemExit):
        _cli(["--help"])
    top = capsys.readouterr().out
    assert "(4 credits)" in " ".join(top.split()[top.split().index("add-vocals"):][:40])
    with pytest.raises(SystemExit):
        _cli(["add-vocals", "--help"])
    own = " ".join(capsys.readouterr().out.split())
    assert "4 credits" in own and "audial mashup-export" in own
    assert "30 s" in own and "6 min" in own


def test_a_lyrics_file_that_is_not_utf8_says_so_plainly(tmp_path, capsys):
    lyrics = tmp_path / "lyrics.txt"
    lyrics.write_bytes("caf\u00e9 au lait".encode("cp1252"))
    with mock.patch("audial.cli.commands.add_vocals", return_value=CLI_RESULT) as run:
        with pytest.raises(SystemExit) as raised:
            _cli(["add-vocals", "beat.mp3", "--lyrics-file", str(lyrics)])
    assert raised.value.code == 1
    assert "Save the lyrics file as UTF-8 text." in capsys.readouterr().err
    run.assert_not_called()


@pytest.mark.parametrize("link", ["https://example.com/beat.mp3", "http://example.com/b", "HTTPS://x.io/beat.wav"])
def test_a_link_as_the_beat_is_refused_before_anything_is_sent(link, fake_response, monkeypatch):
    api = Api(fake_response, [completed()])
    install(monkeypatch, api)
    with pytest.raises(AudialError) as raised:
        audial.add_vocals(link, "words")
    assert str(raised.value) == (
        "Give the beat as a file on this computer; links aren't taken \u2014 download it first."
    )
    assert api.posts == []


def test_waits_as_long_as_a_mashup_by_default():
    import inspect

    from audial.api.constants import ADD_VOCALS_DEFAULT_MAX_WAIT, MASHUP_DEFAULT_MAX_WAIT

    assert ADD_VOCALS_DEFAULT_MAX_WAIT == MASHUP_DEFAULT_MAX_WAIT == 2100
    assert inspect.signature(audial.add_vocals).parameters["max_wait"].default == 2100


def test_a_timeout_names_the_run_id_as_a_mashup_timeout_does(tmp_path, fake_response, monkeypatch):
    install(monkeypatch, Api(fake_response, [record("generating")]))
    with pytest.raises(AudialAPIError) as raised:
        audial.add_vocals(beat(tmp_path), "words", max_wait=0)
    assert str(raised.value) == "Add Vocals timed out after 0s. It may still finish: look for run av1 later."
