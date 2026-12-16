"""
Unit tests for audial.mashup and audial.mashup_export.

The HTTP layer (requests.Session on AudialProxy) and download_file are mocked:
no real network calls are made.
"""

import os
import sys

import pytest

import audial
from audial.api.exceptions import (
    AudialAPIError,
    AudialAuthError,
    AudialError,
    SubscriptionRequiredError,
)
from audial.api.proxy import AudialProxy

# The module, not the function of the same name that audial.functions exports.
mashup_mod = sys.modules["audial.functions.mashup"]

STORE = "https://storage.googleapis.com/bucket/test-user-id/execution/mx1"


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
    return saved


def completed(exports=None):
    run = {
        "stage": "completed",
        "plan": {
            "tempo": {"a_bpm": 101.87, "b_bpm": 130},
            "key": {"a": "Dmaj", "b": "Dmaj", "compat": "same", "b_semitones": 0},
            "warnings": ["Song B's tempo is changed by 22%, so it may sound processed."],
        },
        "render": {
            "state": "idle",
            "count": 1,
            "duration_s": 59.999,
            "edits": {"tempo_bpm": 101.87},
            "files": {
                "mashup": f"{STORE}%2Fmashup%2Fmashup.mp3",
                "mashup_vocal": f"{STORE}%2Fmashup%2Fmashup_vocal.mp3",
            },
        },
    }
    if exports is not None:
        run["exports"] = exports
    return {"exeId": "mx1", "state": "completed", "mashupRun": run}


class Api:
    """A fake Audial API behind AudialProxy's session: answers by URL, records calls."""

    def __init__(self, fake_response, records, start=None, export=None, uploads=None):
        self.fake_response = fake_response
        self.records = list(records)
        self.start = start or fake_response(202, {"exeId": "mx1", "state": "processing"})
        self.export = export or fake_response(
            202, {"exeId": "mx1", "export": {"state": "running", "count": 0}}
        )
        self.uploads = uploads
        self.posts = []

    def post(self, url, headers=None, json=None, files=None, timeout=None):
        self.posts.append((url, json))
        if url.endswith("/upload"):
            name = files["file"][0]
            if self.uploads is not None:
                return self.uploads
            return self.fake_response(200, {"filename": name, "url": f"{STORE}/upload/{name}"})
        if url.endswith("/export"):
            return self.export
        return self.start

    def get(self, url, headers=None, timeout=None):
        record = self.records.pop(0) if len(self.records) > 1 else self.records[0]
        return self.fake_response(200, record)


def install(monkeypatch, api):
    real_init = AudialProxy.__init__

    def init(self, api_key=None):
        real_init(self, api_key=api_key)
        self.session.post = api.post
        self.session.get = api.get

    monkeypatch.setattr(AudialProxy, "__init__", init)


def song(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"ID3song")
    return str(path)


def test_two_files_are_uploaded_mixed_and_downloaded(tmp_path, fake_response, monkeypatch, downloads):
    processing = {"exeId": "mx1", "state": "processing", "mashupRun": {"stage": "preparing"}}
    api = Api(fake_response, [processing, completed()])
    install(monkeypatch, api)

    result = audial.mashup(
        song(tmp_path, "beat.mp3"), song(tmp_path, "vocal.mp3"), results_folder=str(tmp_path / "out")
    )

    [up_a, up_b, start] = api.posts
    assert up_a[0].endswith("/files/test-user-id/upload") and up_b[0].endswith("/upload")
    assert start[0].endswith("/functions/mashup")
    assert start[1] == {
        "userId": "test-user-id",
        "songA": {"original": {"filename": "beat.mp3", "url": f"{STORE}/upload/beat.mp3"}},
        "songB": {"original": {"filename": "vocal.mp3", "url": f"{STORE}/upload/vocal.mp3"}},
        "format": "mp3",
    }
    folder = str(tmp_path / "out" / "mx1_mashup")
    assert result["mashup_id"] == "mx1"
    assert result["mashup"] == os.path.join(folder, "mashup.mp3")
    assert result["vocal"] == os.path.join(folder, "mashup_vocal.mp3")
    assert result["files"] == {
        "folder": folder,
        "files": {"mashup.mp3": result["mashup"], "mashup_vocal.mp3": result["vocal"]},
    }
    assert result["tempo"] == {"bpm": 101.87, "song_a_bpm": 101.87, "song_b_bpm": 130}
    assert result["key"]["match"] == "same"
    assert result["duration_s"] == 59.999
    assert result["warnings"] == ["Song B's tempo is changed by 22%, so it may sound processed."]
    assert "ableton_project" not in result


def test_an_analysis_id_is_reused_without_an_upload(tmp_path, fake_response, monkeypatch, downloads):
    api = Api(fake_response, [completed()])
    install(monkeypatch, api)

    audial.mashup("-P8kJ_MbP2JmCG_XmiKF", song(tmp_path, "vocal.wav"), format="wav",
                  results_folder=str(tmp_path))  # fmt: skip

    start = api.posts[-1][1]
    assert start["songA"] == {"exeId": "-P8kJ_MbP2JmCG_XmiKF"}
    assert start["songB"]["original"]["filename"] == "vocal.wav"
    assert start["format"] == "wav"


def test_bad_inputs_are_refused_before_anything_is_sent(tmp_path, fake_response, monkeypatch):
    api = Api(fake_response, [completed()])
    install(monkeypatch, api)
    with pytest.raises(AudialError, match="File not found"):
        audial.mashup(str(tmp_path / "missing.mp3"), song(tmp_path, "b.mp3"))
    with pytest.raises(AudialError, match="format"):
        audial.mashup(song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"), format="flac")
    assert api.posts == []


@pytest.mark.parametrize(
    "status, body, error, code",
    [
        (403, {"error": "Mashups are not open to this account yet.", "code": "MASHUP_NOT_AVAILABLE"},
         AudialAPIError, "MASHUP_NOT_AVAILABLE"),
        (400, {"error": "Song B is too short for a mashup.", "code": "SONG_TOO_SHORT"},
         AudialAPIError, "SONG_TOO_SHORT"),
        (402, {"error": "No free runs left.", "code": "SUBSCRIPTION_REQUIRED"},
         SubscriptionRequiredError, "SUBSCRIPTION_REQUIRED"),
        (403, {}, AudialAuthError, None),
    ],
)  # fmt: skip
def test_a_refusal_says_why(tmp_path, fake_response, monkeypatch, status, body, error, code):
    api = Api(fake_response, [completed()], start=fake_response(status, body))
    install(monkeypatch, api)
    with pytest.raises(error) as raised:
        audial.mashup(song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"))
    if code:
        assert raised.value.code == code
        assert body["error"] in str(raised.value)


def test_a_failed_mashup_raises_with_its_code(tmp_path, fake_response, monkeypatch, downloads):
    failed = {
        "exeId": "mx1",
        "state": "failed",
        "error": "Song B has no vocals to use.",
        "mashupRun": {"stage": "preparing", "errorCode": "NO_VOCALS"},
    }
    install(monkeypatch, Api(fake_response, [failed]))
    with pytest.raises(AudialAPIError, match="no vocals") as raised:
        audial.mashup(song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"))
    assert raised.value.code == "NO_VOCALS"
    assert downloads == []


def test_a_cancelled_mashup_raises(tmp_path, fake_response, monkeypatch):
    cancelled = {"exeId": "mx1", "state": "cancelled", "mashupRun": {"stage": "planning"}}
    install(monkeypatch, Api(fake_response, [cancelled]))
    with pytest.raises(AudialAPIError, match="cancelled"):
        audial.mashup(song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"))


def test_waiting_too_long_names_the_mashup(tmp_path, fake_response, monkeypatch):
    processing = {"exeId": "mx1", "state": "processing", "mashupRun": {"stage": "rendering"}}
    install(monkeypatch, Api(fake_response, [processing]))
    with pytest.raises(AudialAPIError, match="mx1"):
        audial.mashup(song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"), max_wait=0)


ZIP = {"filename": "Mashup Project.zip", "url": f"{STORE}%2Fexport%2FMashup%20Project.zip"}


def test_the_ableton_project_comes_with_the_mashup(tmp_path, fake_response, monkeypatch, downloads):
    records = [
        completed(),
        completed(exports={"als": {"state": "running", "count": 0}}),
        completed(exports={"als": {"state": "idle", "count": 1, "file": ZIP, "warnings": []}}),
    ]
    api = Api(fake_response, records)
    install(monkeypatch, api)

    result = audial.mashup(
        song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"), ableton_project=True,
        results_folder=str(tmp_path),
    )  # fmt: skip

    url, body = api.posts[-1]
    assert url.endswith("/functions/mashup/mx1/export")
    assert body == {"userId": "test-user-id", "format": "als"}
    assert result["ableton_project"] == str(tmp_path / "mx1_mashup" / "Mashup Project.zip")
    assert set(result["files"]["files"]) == {"mashup.mp3", "mashup_vocal.mp3", "Mashup Project.zip"}


def test_a_refused_project_still_returns_the_mashup(tmp_path, fake_response, monkeypatch, downloads):
    refusal = fake_response(
        403, {"error": "Ableton projects are not open to this account yet.", "code": "ALS_NOT_AVAILABLE"}
    )
    install(monkeypatch, Api(fake_response, [completed()], export=refusal))

    result = audial.mashup(
        song(tmp_path, "a.mp3"), song(tmp_path, "b.mp3"), ableton_project=True,
        results_folder=str(tmp_path),
    )  # fmt: skip

    assert result["mashup"].endswith("mashup.mp3")
    assert "ALS_NOT_AVAILABLE" in result["ableton_project_error"]
    assert "ableton_project" not in result


def test_export_waits_for_a_new_file_and_ignores_an_old_one(tmp_path, fake_response, monkeypatch, downloads):
    old = {"filename": "old.zip", "url": f"{STORE}/old.zip"}
    records = [
        completed(exports={"als": {"state": "idle", "count": 1, "file": old, "requestedAt": 5}}),
        completed(exports={"als": {"state": "idle", "count": 2, "file": ZIP}}),
    ]
    export = fake_response(202, {"exeId": "mx1", "export": {"state": "idle", "count": 1, "file": old}})
    install(monkeypatch, Api(fake_response, records, export=export))

    project = audial.mashup_export("mx1", results_folder=str(tmp_path))

    assert project["ableton_project"].endswith("Mashup Project.zip")
    assert [os.path.basename(d) for _u, d in downloads] == ["Mashup Project.zip"]


def test_a_failed_export_raises(tmp_path, fake_response, monkeypatch):
    records = [completed(exports={"als": {"state": "idle", "count": 0, "error": "The project could not be made."}})]
    install(monkeypatch, Api(fake_response, records))
    with pytest.raises(AudialAPIError, match="could not be made"):
        audial.mashup_export("mx1")


def test_export_needs_a_mashup_id():
    with pytest.raises(AudialError):
        audial.mashup_export("../etc")
