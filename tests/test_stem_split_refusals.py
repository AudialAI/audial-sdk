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


# --- through the real proxy (2.5.2): only the HTTP post is mocked -----------------------------------

import requests  # noqa: E402

from audial.api.proxy import AudialProxy  # noqa: E402

from conftest import FakeResponse  # noqa: E402


def _split_over_http(audio_file, tmp_path, post, **kwargs):
    """stem_split with the real AudialProxy.run_stem_splitter; the other calls are stubbed (each
    test stubs get_execution itself)."""
    patches = [
        mock.patch.object(AudialProxy, "upload_file", return_value={"filename": "song.mp3", "url": "https://s/song.mp3"}),
        mock.patch.object(AudialProxy, "create_execution", return_value={"exeId": "exe-1"}),
        mock.patch.object(AudialProxy, "run_primary_analysis", return_value={"bpm": 120, "key": "F#min"}),
        mock.patch("audial.api.proxy.get_user_id", return_value="u1"),
        mock.patch.object(requests.Session, "post", side_effect=post),
        mock.patch.object(MODULE.time, "sleep"),
    ]
    for p in patches:
        p.start()
    try:
        return stem_split(audio_file, results_folder=str(tmp_path), **kwargs)
    finally:
        for p in reversed(patches):
            p.stop()


def test_a_veraudio_403_from_the_api_is_raised_without_polling(audial_env, audio_file, tmp_path):
    answer = FakeResponse(403, {"code": "VERAUDIO_NOT_AVAILABLE", "error": SENTENCE})
    polls = []
    with mock.patch.object(AudialProxy, "get_execution", side_effect=lambda *a, **k: polls.append(1)):
        with pytest.raises(AudialAPIError) as raised:
            _split_over_http(audio_file, tmp_path, lambda *a, **k: answer, stems=["vocals"], algorithm="veraudio1.1")
    assert SENTENCE in str(raised.value)
    assert raised.value.status_code == 403
    assert raised.value.code == "VERAUDIO_NOT_AVAILABLE"
    assert polls == []


def test_a_400_from_the_api_is_raised_with_its_status_and_code(audial_env, audio_file, tmp_path):
    answer = FakeResponse(400, {"code": "INVALID_INPUT", "error": "needs a mode: write Cmaj or Cmin"})
    polls = []
    with mock.patch.object(AudialProxy, "get_execution", side_effect=lambda *a, **k: polls.append(1)):
        with pytest.raises(AudialAPIError) as raised:
            _split_over_http(audio_file, tmp_path, lambda *a, **k: answer)
    assert polls == []
    assert raised.value.status_code == 400
    assert raised.value.code == "INVALID_INPUT"
    assert "needs a mode" in str(raised.value)


def test_a_request_that_got_no_answer_still_goes_on_to_polling(audial_env, audio_file, tmp_path):
    def timeout(*a, **k):
        raise requests.exceptions.ReadTimeout("read timed out")

    polls = []

    def poll(*a, **k):
        polls.append(1)
        return {"exeId": "exe-1", "state": "failed", "error": "stop: polled"}

    with mock.patch.object(AudialProxy, "get_execution", side_effect=poll):
        with pytest.raises(AudialError, match="stop: polled"):
            _split_over_http(audio_file, tmp_path, timeout)
    assert polls == [1]


def test_a_gateway_timeout_goes_on_to_polling_like_no_answer(audial_env, audio_file, tmp_path):
    polls = []

    def poll(*a, **k):
        polls.append(1)
        return {"exeId": "exe-1", "state": "failed", "error": "stop: polled"}

    with mock.patch.object(AudialProxy, "get_execution", side_effect=poll):
        with pytest.raises(AudialError, match="stop: polled"):
            _split_over_http(audio_file, tmp_path, lambda *a, **k: FakeResponse(504, text="Gateway Timeout"))
    assert polls == [1]
