"""stem_split sends the algorithm it was given as splitStemsRequest.modelName.

Until 2.4.1 the proxy always sent "primaudio", so `algorithm` (and the CLI's --algorithm) did nothing.
HTTP is mocked at requests.Session.post.
"""
from unittest import mock

from audial.api.proxy import AudialProxy

from conftest import FakeResponse

ORIGINAL = {"filename": "song.mp3", "url": "https://storage/song.mp3", "bpm": 120, "key": "C"}


def _sent(algorithm=None):
    proxy = AudialProxy(api_key="aud_test")
    with mock.patch("audial.api.proxy.get_user_id", return_value="u1"), mock.patch.object(
        proxy.session, "post", return_value=FakeResponse(200, {"exeId": "e1"})
    ) as post:
        kwargs = {} if algorithm is None else {"algorithm": algorithm}
        proxy.run_stem_splitter("e1", ORIGINAL, ["vocals"], **kwargs)
    return post.call_args.kwargs["json"]["splitStemsRequest"]["modelName"]


def test_the_algorithm_given_is_sent():
    assert _sent("quintessound") == "quintessound"
    assert _sent("veraudio1.5") == "veraudio1.5"


def test_primaudio_stays_the_default():
    assert _sent() == "primaudio"


# --- Veraudio (2.5.0): the three new stem models -------------------------------------------------

import argparse  # noqa: E402

import pytest  # noqa: E402

from audial.api.exceptions import AudialAPIError, AudialAuthError  # noqa: E402
from audial.cli.commands import setup_stem_split_parser  # noqa: E402


def _cli(*argv):
    parser = argparse.ArgumentParser()
    setup_stem_split_parser(parser.add_subparsers(dest="command"))
    return parser.parse_args(["stem-split", "song.mp3", *argv])


@pytest.mark.parametrize("name", ["veraudio1.1", "veraudio1.3", "veraudio1.5"])
def test_the_cli_takes_each_veraudio_model(name):
    assert _cli("--algorithm", name).algorithm == name


def test_the_cli_still_refuses_an_unknown_model():
    with pytest.raises(SystemExit):
        _cli("--algorithm", "veraudio2")


def test_veraudio_refused_for_the_account_says_why_not_authentication():
    sentence = "Veraudio stem models are not available on this account yet."
    proxy = AudialProxy(api_key="aud_test")
    refused = FakeResponse(403, {"code": "VERAUDIO_NOT_AVAILABLE", "error": sentence})
    with mock.patch("audial.api.proxy.get_user_id", return_value="u1"), mock.patch.object(
        proxy.session, "post", return_value=refused
    ):
        with pytest.raises(AudialAPIError) as raised:
            proxy.run_stem_splitter("e1", ORIGINAL, ["vocals"], algorithm="veraudio1.5")
    assert not isinstance(raised.value, AudialAuthError)
    assert sentence in str(raised.value)
