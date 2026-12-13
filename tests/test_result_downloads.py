"""
master() and generate_midi() save the result file itself.

The API's `GET /files/{user}/execution/{exe}/{type}/{name}` answers JSON `{"url": ...}` pointing at
the file. Up to 2.0.2 both functions wrote that JSON to disk as `*_mastered.mp3` / `*.mid` and
reported success (a 177-byte "mp3"). The proxy and HTTP are mocked; no network calls are made.
"""

import json
import sys
from unittest import mock

import pytest

from audial.api.exceptions import AudialError
from audial.functions.master import master
from audial.functions.midi import generate_midi

# The package's `master` and `generate_midi` attributes are the functions; patch their modules.
MASTER_MODULE = sys.modules["audial.functions.master"]
MIDI_MODULE = sys.modules["audial.functions.midi"]

STORAGE_URL = "https://storage.example/result-file"
FILE_BYTES = b"ID3\x04\x00 real audio or MIDI bytes"


class _Response:
    def __init__(self, status_code=200, body=b"", content_type="application/octet-stream"):
        self.status_code = status_code
        self._body = body
        self.headers = {"content-type": content_type, "content-length": str(len(body))}
        self.text = body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self._body)

    def iter_content(self, chunk_size=1024):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _api_answers_with_a_link(url, *args, **kwargs):
    """The API file route answers JSON with the file's link; the link answers the bytes."""
    if url == STORAGE_URL:
        return _Response(200, FILE_BYTES, "audio/mpeg")
    if "/files/" in url and "/execution/" in url:
        body = json.dumps({"url": STORAGE_URL}).encode()
        return _Response(200, body, "application/json; charset=utf-8")
    raise AssertionError(f"unexpected GET {url}")


def _proxy(run_method, run_result):
    proxy = mock.MagicMock()
    proxy.create_execution.return_value = {"exeId": "exe-1"}
    proxy.upload_file.return_value = {"filename": "mix.wav", "url": "https://storage.example/up"}
    getattr(proxy, run_method).return_value = run_result
    return mock.MagicMock(return_value=proxy)


def _saved_files(result):
    return list(result["files"]["files"].values())


def test_master_saves_the_file_the_api_links_to(audio_file, tmp_path):
    run = {"exeId": "exe-1", "state": "completed", "master": {"filename": "mix_mastered.mp3"}}
    with mock.patch.object(MASTER_MODULE, "AudialProxy", _proxy("run_mastering", run)), \
            mock.patch("requests.get", side_effect=_api_answers_with_a_link):
        result = master(audio_file, reference_file=audio_file, results_folder=str(tmp_path))

    [saved] = _saved_files(result)
    with open(saved, "rb") as f:
        assert f.read() == FILE_BYTES


def test_generate_midi_saves_the_file_the_api_links_to(audio_file, tmp_path):
    run = {
        "exeId": "exe-1",
        "state": "completed",
        "midi": {"mix_midimid": {"filename": "mix_midi.mid", "url": STORAGE_URL}},
    }
    with mock.patch.object(MIDI_MODULE, "AudialProxy", _proxy("run_generate_midi", run)), \
            mock.patch("requests.get", side_effect=_api_answers_with_a_link):
        result = generate_midi(audio_file, results_folder=str(tmp_path))

    [saved] = _saved_files(result)
    with open(saved, "rb") as f:
        assert f.read() == FILE_BYTES


def test_master_reports_a_link_it_cannot_download(audio_file, tmp_path):
    run = {"exeId": "exe-1", "state": "completed", "master": {"filename": "mix_mastered.mp3"}}

    def storage_refuses(url, *args, **kwargs):
        if url == STORAGE_URL:
            return _Response(403, b"AccessDenied", "application/xml")
        return _api_answers_with_a_link(url)

    with mock.patch.object(MASTER_MODULE, "AudialProxy", _proxy("run_mastering", run)), \
            mock.patch("requests.get", side_effect=storage_refuses):
        with pytest.raises(AudialError):
            master(audio_file, reference_file=audio_file, results_folder=str(tmp_path))
