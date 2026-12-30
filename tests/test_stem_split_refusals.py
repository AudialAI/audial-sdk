"""
stem_split passes the API's refusal on at once (2.5.1).

Until 2.5.0 a refused run_stem_splitter call (a 403 VERAUDIO_NOT_AVAILABLE, a 400 for a bad key)
was swallowed, and the SDK polled an execution that would never get stems for up to 15 minutes. A
run whose record says `failed` was swallowed the same way by the polling loop. The proxy is mocked.
"""

import sys
from unittest import mock

import pytest

from audial.api.exceptions import AudialAPIError, AudialError
from audial.functions.stem_split import stem_split

MODULE = sys.modules["audial.functions.stem_split"]
SENTENCE = "Veraudio stem models are not available on this account yet."


def _proxy(analysis=None):
    proxy = mock.MagicMock()
    proxy.upload_file.return_value = {"filename": "song.mp3", "url": "https://storage.example/song.mp3"}
    proxy.create_execution.return_value = {"exeId": "exe-1"}
    proxy.run_primary_analysis.return_value = analysis if analysis is not None else {"bpm": 120, "key": "Amin"}
    return proxy


def _split(proxy, audio_file, tmp_path, **kwargs):
    with mock.patch.object(MODULE, "AudialProxy", mock.MagicMock(return_value=proxy)), mock.patch.object(
        MODULE.time, "sleep"
    ):
        return stem_split(audio_file, results_folder=str(tmp_path), **kwargs)


def test_a_refusal_is_raised_with_its_sentence_and_code_without_polling(audial_env, audio_file, tmp_path):
    proxy = _proxy()
    proxy.run_stem_splitter.side_effect = AudialAPIError(
        f"API error: 403 - {SENTENCE}", status_code=403, code="VERAUDIO_NOT_AVAILABLE"
    )
    with pytest.raises(AudialAPIError) as raised:
        _split(proxy, audio_file, tmp_path, algorithm="veraudio1.1")
    assert SENTENCE in str(raised.value)
    assert raised.value.code == "VERAUDIO_NOT_AVAILABLE"
    assert raised.value.status_code == 403
    proxy.get_execution.assert_not_called()


def test_a_failed_run_is_raised_at_the_first_poll(audial_env, audio_file, tmp_path):
    proxy = _proxy()
    proxy.run_stem_splitter.return_value = {"exeId": "exe-2", "state": "processing"}
    proxy.get_execution.return_value = {"exeId": "exe-2", "state": "failed", "error": "out of memory"}
    with pytest.raises(AudialError, match="out of memory"):
        _split(proxy, audio_file, tmp_path)
    assert proxy.get_execution.call_count == 1


def test_a_missing_key_is_sent_with_a_mode(audial_env, audio_file, tmp_path):
    proxy = _proxy(analysis={"bpm": 120})
    proxy.run_stem_splitter.side_effect = AudialAPIError("stop: only the request is under test", status_code=400)
    with pytest.raises(AudialAPIError):
        _split(proxy, audio_file, tmp_path)
    (_exe, original, *_), _ = proxy.run_stem_splitter.call_args
    assert original["key"] == "Cmaj"
