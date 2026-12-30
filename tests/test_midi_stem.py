"""
generate_midi(stem=..., bpm=...) for the MIDI engine.

The engine makes MIDI from one separated stem and must be told which one. The SDK sends `stem` when
given (accounts still on the old MIDI tool ignore it) and sends `bpm` only when the caller gives one,
so the API can use the tempo it detects instead of a made-up 120. The proxy is mocked; no network.
"""

import sys
from unittest import mock

import pytest

from audial.api.exceptions import AudialError
from audial.functions.midi import MIDI_STEMS, generate_midi

MIDI_MODULE = sys.modules["audial.functions.midi"]
RUN = {"exeId": "exe-1", "state": "completed", "midi": {}}


def _run(audio_file, tmp_path, **kwargs):
    proxy = mock.MagicMock()
    proxy.create_execution.return_value = {"exeId": "exe-1"}
    proxy.upload_file.return_value = {"filename": "bass.wav", "url": "https://storage.example/up"}
    proxy.run_generate_midi.return_value = RUN
    proxy.get_execution.side_effect = AudialError("stop polling: only the request is under test")
    with mock.patch.object(MIDI_MODULE, "AudialProxy", mock.MagicMock(return_value=proxy)):
        with pytest.raises(AudialError, match="stop polling"):
            generate_midi(audio_file, results_folder=str(tmp_path), **kwargs)
    return proxy


def _request(proxy):
    (_exe, request), _ = proxy.run_generate_midi.call_args
    return request


def test_the_stem_is_sent(audio_file, tmp_path):
    assert _request(_run(audio_file, tmp_path, stem="bass"))["stem"] == "bass"


def test_no_bpm_means_none_is_sent(audio_file, tmp_path):
    request = _request(_run(audio_file, tmp_path, stem="drums"))
    assert "bpm" not in request


def test_a_given_bpm_is_sent(audio_file, tmp_path):
    assert _request(_run(audio_file, tmp_path, stem="vocals", bpm=128))["bpm"] == 128


def test_without_a_stem_none_is_sent(audio_file, tmp_path):
    assert "stem" not in _request(_run(audio_file, tmp_path))


@pytest.mark.parametrize("stem", ["piano", "Bass", "full mix", ""])
def test_an_unknown_stem_is_refused_before_any_upload(audio_file, tmp_path, stem):
    proxy = mock.MagicMock()
    with mock.patch.object(MIDI_MODULE, "AudialProxy", mock.MagicMock(return_value=proxy)):
        with pytest.raises(ValueError, match="bass, drums, vocals or other"):
            generate_midi(audio_file, results_folder=str(tmp_path), stem=stem)
    proxy.upload_file.assert_not_called()


def test_the_four_stems():
    assert MIDI_STEMS == ("bass", "drums", "vocals", "other")


def test_the_cli_passes_the_stem(monkeypatch):
    import argparse
    from audial.cli import commands

    parser = argparse.ArgumentParser()
    commands.setup_generate_midi_parser(parser.add_subparsers())
    args = parser.parse_args(["generate-midi", "bass.wav", "--stem", "bass"])
    seen = {}
    monkeypatch.setattr(commands, "generate_midi", lambda **kw: seen.update(kw) or {"files": {"files": {}, "folder": "."}})
    commands.generate_midi_command(args)
    assert seen["stem"] == "bass" and seen["bpm"] is None


def test_the_cli_refuses_an_unknown_stem():
    import argparse
    from audial.cli import commands

    parser = argparse.ArgumentParser()
    commands.setup_generate_midi_parser(parser.add_subparsers())
    with pytest.raises(SystemExit):
        parser.parse_args(["generate-midi", "x.wav", "--stem", "piano"])


def test_a_stem_request_starts_its_own_run(audio_file, tmp_path):
    proxy = _run(audio_file, tmp_path, stem="bass")
    proxy.create_execution.assert_not_called()
    (exe, request), _ = proxy.run_generate_midi.call_args
    assert exe is None and "exeId" not in request
    proxy.get_execution.assert_called_with("exe-1")


def test_a_refused_stem_request_raises_at_once(audio_file, tmp_path):
    from audial.api.exceptions import AudialAPIError

    proxy = mock.MagicMock()
    proxy.upload_file.return_value = {"filename": "bass.wav", "url": "https://storage.example/up"}
    proxy.run_generate_midi.side_effect = AudialAPIError("This stem is 12:00 long.")
    with mock.patch.object(MIDI_MODULE, "AudialProxy", mock.MagicMock(return_value=proxy)):
        with pytest.raises(AudialError, match="12:00"):
            generate_midi(audio_file, results_folder=str(tmp_path), stem="bass")
    proxy.get_execution.assert_not_called()


def test_the_proxy_leaves_exe_id_out_when_there_is_none(monkeypatch):
    from audial.api import proxy as proxy_module

    monkeypatch.setattr(proxy_module, "get_user_id", lambda *_: "u1")
    monkeypatch.setattr(proxy_module, "get_auth_headers", lambda *_: {})
    p = proxy_module.AudialProxy("k")
    response = mock.MagicMock(status_code=200)
    response.json.return_value = {"exeId": "exe-1", "state": "processing"}
    p.session = mock.MagicMock()
    p.session.post.return_value = response
    p.run_generate_midi(None, {"userId": "u1", "files": [], "stem": "bass"})
    assert "exeId" not in p.session.post.call_args.kwargs["json"]
