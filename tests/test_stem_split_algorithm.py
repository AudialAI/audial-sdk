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
