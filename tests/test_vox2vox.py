"""
Unit tests for audial.vox2vox (the voice of a recording changed to another
voice) and its proxy/HTTP layer.

The HTTP layer (requests.Session methods on AudialProxy, and
audial.utils.file_utils.download_file) is mocked throughout -- no real
network calls are made.
"""

import os
from unittest import mock

import pytest

import audial
from audial.api.constants import (
    FILETYPE_ORIGINAL,
    FILETYPE_REFERENCE,
    STATUS_FUNCTIONS,
    VOX2VOX_CONSENT_SENTENCE,
)
from audial.api.exceptions import (
    AudialAPIError,
    AudialError,
    AudialValidationError,
    SubscriptionRequiredError,
)
from audial.api.proxy import AudialProxy
from audial.functions.vox2vox import vox2vox

CONSENT_MESSAGE = (
    'Vocal to Vocal needs consent: set consent=True to confirm '
    '"This is my voice, or I have permission from the person whose voice it is."'
)


@pytest.fixture
def take(tmp_path):
    path = tmp_path / "take.wav"
    path.write_bytes(b"RIFF....WAVEfmt ")
    return str(path)


@pytest.fixture
def voice(tmp_path):
    path = tmp_path / "voice.wav"
    path.write_bytes(b"RIFF....WAVEfmt ")
    return str(path)


def _refused_before_upload(call):
    """Run `call` with the whole proxy replaced; it must raise before building one."""
    with mock.patch("audial.functions.vox2vox.AudialProxy") as mock_proxy:
        with pytest.raises(AudialValidationError) as excinfo:
            call()
    mock_proxy.assert_not_called()
    mock_proxy.return_value.upload_execution_file.assert_not_called()
    mock_proxy.return_value.run_vox2vox.assert_not_called()
    return excinfo.value


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

def test_exported_from_the_package():
    assert audial.vox2vox is vox2vox
    assert "vox2vox" in audial.__all__
    from audial.functions import vox2vox as from_functions
    assert from_functions is vox2vox


def test_status_name():
    assert STATUS_FUNCTIONS["vox2vox"] == "vox2vox"


def test_consent_sentence_is_the_contract_text():
    assert VOX2VOX_CONSENT_SENTENCE == (
        "This is my voice, or I have permission from the person whose voice it is."
    )


# ---------------------------------------------------------------------------
# Checks before upload (they mirror the API's)
# ---------------------------------------------------------------------------

def test_consent_is_required(take, voice, tmp_path):
    error = _refused_before_upload(lambda: vox2vox(take, voice, results_folder=str(tmp_path)))
    assert str(error) == CONSENT_MESSAGE


@pytest.mark.parametrize("consent", [False, None, 1, "true", "yes"])
def test_consent_must_be_the_boolean_true(take, voice, tmp_path, consent):
    error = _refused_before_upload(
        lambda: vox2vox(take, voice, consent=consent, results_folder=str(tmp_path))
    )
    assert str(error) == CONSENT_MESSAGE


def test_validation_error_is_an_audial_error():
    assert issubclass(AudialValidationError, AudialError)


@pytest.mark.parametrize("mode", ["sing", "Singing", "", None, 1])
def test_mode_must_be_singing_or_speech(take, voice, tmp_path, mode):
    error = _refused_before_upload(
        lambda: vox2vox(take, voice, consent=True, mode=mode, results_folder=str(tmp_path))
    )
    assert str(error) == 'mode must be one of "singing", "speech"'


@pytest.mark.parametrize("quality", ["best", "", None, 30])
def test_quality_must_be_fast_standard_or_high(take, voice, tmp_path, quality):
    error = _refused_before_upload(
        lambda: vox2vox(take, voice, consent=True, quality=quality, results_folder=str(tmp_path))
    )
    assert str(error) == 'quality must be one of "fast", "standard", "high"'


@pytest.mark.parametrize("pitch", [25, -25, 100, 1.5, "12", "Auto", None, True, False])
def test_pitch_must_be_auto_or_a_whole_number_from_minus_24_to_24(take, voice, tmp_path, pitch):
    error = _refused_before_upload(
        lambda: vox2vox(take, voice, consent=True, pitch=pitch, results_folder=str(tmp_path))
    )
    assert str(error) == 'pitch must be "auto" or a whole number of semitones from -24 to 24'


@pytest.mark.parametrize("seed", [-1, 2147483648, 1.0, "7", True])
def test_seed_must_be_an_integer_from_0_to_2147483647(take, voice, tmp_path, seed):
    error = _refused_before_upload(
        lambda: vox2vox(take, voice, consent=True, seed=seed, results_folder=str(tmp_path))
    )
    assert str(error) == "seed must be a whole number from 0 to 2147483647"


@pytest.mark.parametrize("separate", [None, 1, "true"])
def test_separate_must_be_a_boolean(take, voice, tmp_path, separate):
    error = _refused_before_upload(
        lambda: vox2vox(take, voice, consent=True, separate=separate, results_folder=str(tmp_path))
    )
    assert str(error) == "separate must be True or False"


def test_missing_recording(voice, tmp_path):
    missing = str(tmp_path / "nope.wav")
    error = _refused_before_upload(
        lambda: vox2vox(missing, voice, consent=True, results_folder=str(tmp_path))
    )
    assert str(error) == f"File not found: {missing}"


def test_missing_voice(take, tmp_path):
    missing = str(tmp_path / "nope.wav")
    error = _refused_before_upload(
        lambda: vox2vox(take, missing, consent=True, results_folder=str(tmp_path))
    )
    assert str(error) == f"File not found: {missing}"


@pytest.mark.parametrize("name", ["take.mid", "TAKE.MIDI"])
def test_a_midi_recording_is_refused_by_its_name(voice, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"not even a real midi file")
    error = _refused_before_upload(
        lambda: vox2vox(str(path), voice, consent=True, results_folder=str(tmp_path))
    )
    assert str(error) == f"source_file must be audio (wav, mp3, flac…); {name} is a MIDI file"


def test_a_midi_voice_is_refused_by_its_header(take, tmp_path):
    path = tmp_path / "voice.wav"          # named like audio, but it is a MIDI file
    path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x01\x00\x01\x01\xe0")
    error = _refused_before_upload(
        lambda: vox2vox(take, str(path), consent=True, results_folder=str(tmp_path))
    )
    assert str(error) == "reference_file must be audio (wav, mp3, flac…); voice.wav is a MIDI file"


# ---------------------------------------------------------------------------
# AudialProxy.run_vox2vox
# ---------------------------------------------------------------------------

TAKE = {"filename": "take.wav", "url": "https://storage.example/take.wav"}
VOICE = {"filename": "voice.wav", "url": "https://storage.example/voice.wav"}


def test_run_vox2vox_request_body(fake_response):
    proxy = AudialProxy()
    proxy.session.post = mock.MagicMock(
        return_value=fake_response(200, {"exeId": "exe-789", "state": "created"})
    )

    response = proxy.run_vox2vox(
        original_file=TAKE,
        reference_file=VOICE,
        consent=True,
        mode="speech",
        pitch=-12,
        quality="high",
        seed=7,
        separate=True,
    )

    assert response == {"exeId": "exe-789", "state": "created"}
    assert proxy.session.post.call_args.args[0] == f"{proxy.base_url}/functions/run/vox2vox"
    assert proxy.session.post.call_args.kwargs["json"] == {
        "userId": "test-user-id",
        "original": {"filename": "take.wav", "url": "https://storage.example/take.wav"},
        "vox2vox": {
            "reference": {"filename": "voice.wav", "url": "https://storage.example/voice.wav"},
            "consent": True,
            "mode": "speech",
            "pitch": -12,
            "quality": "high",
            "seed": 7,
            "separate": True,
        },
    }


def test_run_vox2vox_leaves_out_an_unset_seed(fake_response):
    proxy = AudialProxy()
    proxy.session.post = mock.MagicMock(
        return_value=fake_response(200, {"exeId": "exe-789", "state": "created"})
    )

    proxy.run_vox2vox(original_file=TAKE, reference_file=VOICE, consent=True)

    assert proxy.session.post.call_args.kwargs["json"]["vox2vox"] == {
        "reference": {"filename": "voice.wav", "url": "https://storage.example/voice.wav"},
        "consent": True,
        "mode": "singing",
        "pitch": "auto",
        "quality": "standard",
        "separate": False,
    }


def test_run_vox2vox_keeps_the_api_error_code(fake_response):
    proxy = AudialProxy()
    proxy.session.post = mock.MagicMock(
        return_value=fake_response(
            400,
            {
                "code": "AUDIO_INVALID",
                "reason": "too_short",
                "field": "vox2vox.reference",
                "error": "The voice recording is too short: send at least 3 seconds.",
            },
        )
    )

    with pytest.raises(AudialAPIError) as excinfo:
        proxy.run_vox2vox(original_file=TAKE, reference_file=VOICE, consent=True)

    assert excinfo.value.status_code == 400
    assert excinfo.value.code == "AUDIO_INVALID"
    assert "The voice recording is too short" in str(excinfo.value)


def test_run_vox2vox_402_raises_subscription_required(fake_response):
    proxy = AudialProxy()
    proxy.session.post = mock.MagicMock(
        return_value=fake_response(402, {"error": "Subscribe to use Vocal to Vocal.", "code": "SUBSCRIPTION_REQUIRED"})
    )

    with pytest.raises(SubscriptionRequiredError):
        proxy.run_vox2vox(original_file=TAKE, reference_file=VOICE, consent=True)


# ---------------------------------------------------------------------------
# vox2vox(): upload, submit, poll, download
# ---------------------------------------------------------------------------

def _completed(separated=False, warnings=None):
    generated = {"voxwav": {"filename": "vox.wav", "url": "https://storage.example/vox.wav"}}
    if separated:
        generated["mixwav"] = {"filename": "mix.wav", "url": "https://storage.example/mix.wav"}
    return {
        "exeId": "exe-789",
        "type": "vox2vox",
        "state": "completed",
        "params": {"reference": VOICE, "mode": "singing", "pitch": "auto", "quality": "standard",
                   "separate": separated, "consentAt": "2026-12-01T10:00:00.000Z"},
        "generated": generated,
        "generation_metadata": {
            "duration_s": 31.2,
            "sample_rate": 44100,
            "pitch_shift_applied": -12,
            "engine_version": "vox-1",
            "separated": separated,
            "warnings": warnings if warnings is not None else [],
        },
    }


def _run(take, voice, tmp_path, polls, **kwargs):
    downloaded = []
    with mock.patch(
        "audial.functions.vox2vox.AudialProxy.upload_execution_file",
        side_effect=[dict(TAKE, type="audio/wav"), dict(VOICE, type="audio/wav")],
    ) as mock_upload, mock.patch(
        "audial.functions.vox2vox.AudialProxy.run_vox2vox",
        return_value={"exeId": "exe-789", "state": "created"},
    ) as mock_run, mock.patch(
        "audial.functions.vox2vox.AudialProxy.get_execution", side_effect=polls,
    ), mock.patch(
        "audial.functions.vox2vox.download_file",
        side_effect=lambda url, dest: downloaded.append((url, dest)) or dest,
    ), mock.patch("audial.functions.vox2vox.time.sleep", return_value=None):
        result = vox2vox(take, voice, consent=True, results_folder=str(tmp_path), **kwargs)
    return result, mock_upload, mock_run, downloaded


def test_uploads_the_recording_as_original_and_the_voice_as_reference(take, voice, tmp_path):
    _, mock_upload, _, _ = _run(take, voice, tmp_path, [_completed()])

    assert mock_upload.call_count == 2
    first, second = mock_upload.call_args_list
    assert first.args[0] == take and first.args[2] == FILETYPE_ORIGINAL == "original"
    assert second.args[0] == voice and second.args[2] == FILETYPE_REFERENCE == "reference"
    # Both into the same placeholder execution folder.
    assert first.args[1] == second.args[1]


def test_passes_the_options_to_the_run(take, voice, tmp_path):
    _, _, mock_run, _ = _run(
        take, voice, tmp_path, [_completed()],
        mode="speech", pitch=5, quality="fast", seed=0, separate=True,
    )

    assert mock_run.call_args.kwargs == {
        "original_file": dict(TAKE, type="audio/wav"),
        "reference_file": dict(VOICE, type="audio/wav"),
        "consent": True,
        "mode": "speech",
        "pitch": 5,
        "quality": "fast",
        "seed": 0,
        "separate": True,
    }


def test_downloads_the_vocal_into_the_runs_folder(take, voice, tmp_path):
    polls = [{"exeId": "exe-789", "state": "processing"}, _completed()]
    result, _, _, downloaded = _run(take, voice, tmp_path, polls)

    folder = os.path.join(str(tmp_path), "exe-789_vox2vox")
    assert result["execution"]["state"] == "completed"
    assert result["files"] == {"folder": folder, "files": {"vox.wav": os.path.join(folder, "vox.wav")}}
    assert result["vocal"] == os.path.join(folder, "vox.wav")
    assert result["mix"] is None
    assert downloaded == [("https://storage.example/vox.wav", os.path.join(folder, "vox.wav"))]


def test_a_separated_run_also_downloads_the_mix(take, voice, tmp_path):
    result, _, _, _ = _run(take, voice, tmp_path, [_completed(separated=True)], separate=True)

    folder = os.path.join(str(tmp_path), "exe-789_vox2vox")
    assert set(result["files"]["files"]) == {"vox.wav", "mix.wav"}
    assert result["vocal"] == os.path.join(folder, "vox.wav")
    assert result["mix"] == os.path.join(folder, "mix.wav")


def test_returns_the_generation_metadata(take, voice, tmp_path):
    warning = "The voice recording is longer than 15 s, so its clearest 15 s were used."
    result, _, _, _ = _run(take, voice, tmp_path, [_completed(warnings=[warning])])

    assert result["metadata"]["engine_version"] == "vox-1"
    assert result["metadata"]["duration_s"] == 31.2
    assert result["pitch_shift_applied"] == -12
    assert result["warnings"] == [warning]


def test_metadata_keys_are_present_without_metadata(take, voice, tmp_path):
    bare = _completed()
    del bare["generation_metadata"]
    result, _, _, _ = _run(take, voice, tmp_path, [bare])

    assert result["metadata"] == {}
    assert result["warnings"] == []
    assert result["pitch_shift_applied"] is None


def test_on_progress_sees_every_poll(take, voice, tmp_path):
    seen = []
    polls = [{"exeId": "exe-789", "state": "processing", "stems": {"state": "running", "exeId": "c1"}},
             _completed()]
    _run(take, voice, tmp_path, polls, on_progress=seen.append)

    assert [s.get("state") for s in seen] == ["created", "processing", "completed"]


def test_a_failed_run_raises_its_plain_sentence(take, voice, tmp_path):
    failed = {"exeId": "exe-789", "state": "failed",
              "error": "We couldn't separate the vocal from this recording.",
              "workerError": "raw text"}
    with pytest.raises(AudialAPIError) as excinfo:
        _run(take, voice, tmp_path, [failed])

    assert str(excinfo.value) == "vox2vox failed: We couldn't separate the vocal from this recording."


def test_a_cancelled_run_stops_polling(take, voice, tmp_path):
    """A run cancelled from the web app is over: say so instead of polling until max_wait."""
    import itertools
    seen = []
    polls = [{"exeId": "exe-789", "state": "cancelled"}]
    polls += [{"exeId": "exe-789", "state": "processing"}] * 30
    with mock.patch("audial.functions.vox2vox.time.time", side_effect=itertools.count(0, 60)):
        with pytest.raises(AudialAPIError) as excinfo:
            _run(take, voice, tmp_path, polls, on_progress=seen.append)

    assert str(excinfo.value) == "vox2vox was cancelled"
    assert [s.get("state") for s in seen] == ["created", "cancelled"]


def test_a_run_already_cancelled_when_submitted_is_not_polled(take, voice, tmp_path):
    import itertools
    with mock.patch("audial.functions.vox2vox.time.time", side_effect=itertools.count(0, 1000)), \
            mock.patch(
        "audial.functions.vox2vox.AudialProxy.upload_execution_file",
        side_effect=[dict(TAKE, type="audio/wav"), dict(VOICE, type="audio/wav")],
    ), mock.patch(
        "audial.functions.vox2vox.AudialProxy.run_vox2vox",
        return_value={"exeId": "exe-789", "state": "cancelled"},
    ), mock.patch("audial.functions.vox2vox.AudialProxy.get_execution") as poll, \
            mock.patch("audial.functions.vox2vox.time.sleep", return_value=None):
        with pytest.raises(AudialAPIError, match="^vox2vox was cancelled$"):
            vox2vox(take, voice, consent=True, results_folder=str(tmp_path))

    poll.assert_not_called()


def test_times_out(take, voice, tmp_path):
    import itertools
    # Every clock reading is 1000 s after the last, so the first check is past max_wait.
    with mock.patch("audial.functions.vox2vox.time.time", side_effect=itertools.count(0, 1000)):
        with pytest.raises(AudialAPIError, match="vox2vox timed out after 900s"):
            _run(take, voice, tmp_path, [{"exeId": "exe-789", "state": "processing"}] * 5)


def test_default_wait_covers_a_long_conversion():
    import inspect
    params = inspect.signature(vox2vox).parameters
    assert params["max_wait"].default == 900
    assert params["poll_interval"].default == 5
    # Everything after the two files is keyword-only.
    assert params["consent"].kind is inspect.Parameter.KEYWORD_ONLY


# ---------------------------------------------------------------------------
# CLI: audial vox2vox RECORDING --voice REF --consent [...]
# ---------------------------------------------------------------------------

CLI_RESULT = {
    "execution": {"exeId": "exe-789", "state": "completed"},
    "files": {"folder": "out/exe-789_vox2vox", "files": {"vox.wav": "out/exe-789_vox2vox/vox.wav",
                                                         "mix.wav": "out/exe-789_vox2vox/mix.wav"}},
    "vocal": "out/exe-789_vox2vox/vox.wav",
    "mix": "out/exe-789_vox2vox/mix.wav",
    "metadata": {"pitch_shift_applied": -12},
    "pitch_shift_applied": -12,
    "warnings": ["The voice recording is longer than 15 s, so its clearest 15 s were used."],
}


def _cli(argv):
    import sys
    from audial.cli import commands
    with mock.patch.object(sys, "argv", ["audial"] + argv), \
            mock.patch("audial.cli.commands.warmup_reporter", return_value=None):
        return commands.cli()


def test_cli_defaults(take, voice):
    with mock.patch("audial.cli.commands.vox2vox", return_value=CLI_RESULT) as run:
        _cli(["vox2vox", take, "--voice", voice, "--consent"])

    assert run.call_args.args == (take, voice)
    kwargs = run.call_args.kwargs
    assert kwargs["consent"] is True
    assert kwargs["mode"] == "singing"
    assert kwargs["pitch"] == "auto"
    assert kwargs["quality"] == "standard"
    assert kwargs["seed"] is None
    assert kwargs["separate"] is False


def test_cli_options(take, voice, tmp_path):
    with mock.patch("audial.cli.commands.vox2vox", return_value=CLI_RESULT) as run:
        _cli(["vox2vox", take, "--voice", voice, "--consent", "--speech", "--pitch", "-12",
              "--quality", "high", "--seed", "7", "--separate", "--results-folder", str(tmp_path)])

    kwargs = run.call_args.kwargs
    assert kwargs["mode"] == "speech"
    assert kwargs["pitch"] == -12
    assert kwargs["quality"] == "high"
    assert kwargs["seed"] == 7
    assert kwargs["separate"] is True
    assert kwargs["results_folder"] == str(tmp_path)


def test_cli_prints_the_files_and_the_warnings(take, voice, capsys):
    with mock.patch("audial.cli.commands.vox2vox", return_value=CLI_RESULT):
        _cli(["vox2vox", take, "--voice", voice, "--consent"])

    out = capsys.readouterr().out
    assert "Vocal: out/exe-789_vox2vox/vox.wav" in out
    assert "With music: out/exe-789_vox2vox/mix.wav" in out
    assert "Pitch shift applied: -12 semitones" in out
    assert "The voice recording is longer than 15 s" in out
    assert "Vocal to Vocal results:" in out
    assert "Vox2Vox" not in out


def test_cli_without_consent_says_how_to_give_it(take, voice, capsys):
    with mock.patch("audial.cli.commands.vox2vox") as run:
        with pytest.raises(SystemExit) as excinfo:
            _cli(["vox2vox", take, "--voice", voice])

    assert excinfo.value.code == 1
    run.assert_not_called()
    assert capsys.readouterr().err.strip() == (
        'Error: Vocal to Vocal needs consent: pass --consent to confirm '
        '"This is my voice, or I have permission from the person whose voice it is."'
    )


@pytest.mark.parametrize("pitch", ["up", "1.5", "auto12"])
def test_cli_refuses_a_pitch_that_is_not_auto_or_a_number(take, voice, pitch, capsys):
    with mock.patch("audial.cli.commands.vox2vox") as run:
        with pytest.raises(SystemExit) as excinfo:
            _cli(["vox2vox", take, "--voice", voice, "--consent", "--pitch", pitch])

    assert excinfo.value.code == 2          # argparse's usage error
    run.assert_not_called()
    assert 'pitch must be "auto" or a whole number of semitones' in capsys.readouterr().err


@pytest.mark.parametrize("slot, label", [("recording", "The recording"), ("voice", "--voice")])
def test_cli_names_the_argument_of_a_midi_file(take, voice, tmp_path, slot, label, capsys):
    """The CLI's error names what was typed (--voice), not the Python parameter (reference_file)."""
    midi = tmp_path / f"{slot}.mid"
    midi.write_bytes(b"MThd\x00\x00\x00\x06")
    recording, ref = (str(midi), voice) if slot == "recording" else (take, str(midi))
    with mock.patch("audial.cli.commands.vox2vox") as run:
        with pytest.raises(SystemExit) as excinfo:
            _cli(["vox2vox", recording, "--voice", ref, "--consent"])

    assert excinfo.value.code == 1
    run.assert_not_called()
    err = capsys.readouterr().err
    assert err.strip() == f"Error: {label} must be audio (wav, mp3, flac…); {slot}.mid is a MIDI file"
    assert "source_file" not in err and "reference_file" not in err


def test_cli_voice_is_required(take):
    with pytest.raises(SystemExit) as excinfo:
        _cli(["vox2vox", take, "--consent"])
    assert excinfo.value.code == 2


def test_cli_reports_a_refusal(take, voice, capsys):
    with mock.patch("audial.cli.commands.vox2vox",
                    side_effect=AudialValidationError('mode must be one of "singing", "speech"')):
        with pytest.raises(SystemExit) as excinfo:
            _cli(["vox2vox", take, "--voice", voice, "--consent"])

    assert excinfo.value.code == 1
    assert 'Error: mode must be one of "singing", "speech"' in capsys.readouterr().err


def test_cli_refuses_bad_input_before_the_cold_start_check(take, voice, capsys):
    """A refusal costs no network call: the inputs are checked before the status preflight."""
    import sys
    from audial.cli import commands
    with mock.patch.object(sys, "argv", ["audial", "vox2vox", take, "--voice", voice, "--consent",
                                         "--pitch", "30"]), \
            mock.patch("audial.cli.commands.warmup_reporter") as preflight, \
            mock.patch("audial.functions.vox2vox.AudialProxy") as proxy:
        with pytest.raises(SystemExit) as excinfo:
            commands.cli()

    assert excinfo.value.code == 1
    preflight.assert_not_called()
    proxy.assert_not_called()
    assert 'Error: pitch must be "auto" or a whole number of semitones from -24 to 24' in capsys.readouterr().err
