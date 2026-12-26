"""
Affiliate program: audial.affiliate_* and `audial affiliate ...`.

HTTP is mocked at requests.Session.get/post.
"""

import json
import sys
from unittest import mock

import pytest

import audial
from audial.api.exceptions import AudialAPIError, AudialAuthError, AudialError
from audial.cli import commands

from conftest import FakeResponse

BASE = "https://api.test.invalid/api"

TERMS = {"version": "2026-12-26", "summary": ["10% off", "20% for 12 months"],
         "url": "https://www.audialmusic.ai/affiliates/terms"}
STATUS = {"joined": True, "terms": TERMS, "code": "CAPFRET", "codeActive": False,
          "payouts": {"state": "needs-setup"}, "figures": {}, "history": []}


@pytest.fixture(autouse=True)
def base_url(monkeypatch):
    monkeypatch.setenv("AUDIAL_API_BASE_URL", BASE)


def test_terms_needs_no_sign_in_and_hits_terms_route(monkeypatch):
    monkeypatch.delenv("AUDIAL_API_KEY", raising=False)
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, TERMS)) as get:
        assert audial.affiliate_terms() == TERMS
    assert get.call_args.args[0] == f"{BASE}/affiliate/terms"


def test_status_gets_the_status_view():
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, STATUS)) as get:
        assert audial.affiliate_status() == STATUS
    assert get.call_args.args[0] == f"{BASE}/affiliate"


def test_join_requires_consent():
    with mock.patch("requests.Session.post") as post, mock.patch("requests.Session.get") as get:
        with pytest.raises(AudialError, match="accept_terms=True"):
            audial.affiliate_join()
        with pytest.raises(AudialError):
            audial.affiliate_join(code="capfret", accept_terms=False)
    post.assert_not_called()
    get.assert_not_called()


def test_join_sends_terms_version_and_code():
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, TERMS)), \
         mock.patch("requests.Session.post", return_value=FakeResponse(201, STATUS)) as post:
        assert audial.affiliate_join(code="capfret", accept_terms=True) == STATUS
    assert post.call_args.args[0] == f"{BASE}/affiliate"
    assert post.call_args.kwargs["json"] == {
        "acceptTerms": True, "termsVersion": "2026-12-26", "code": "capfret"}


def test_join_without_code_omits_it():
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, TERMS)), \
         mock.patch("requests.Session.post", return_value=FakeResponse(201, STATUS)) as post:
        audial.affiliate_join(accept_terms=True)
    assert post.call_args.kwargs["json"] == {"acceptTerms": True, "termsVersion": "2026-12-26"}


def test_api_error_code_surfaces():
    body = {"error": "That code is taken", "code": "CODE_TAKEN"}
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, TERMS)), \
         mock.patch("requests.Session.post", return_value=FakeResponse(409, body)):
        with pytest.raises(AudialAPIError, match="CODE_TAKEN") as info:
            audial.affiliate_join(code="capfret", accept_terms=True)
    assert info.value.code == "CODE_TAKEN" and info.value.status_code == 409


def test_coded_403_is_an_api_error_not_an_auth_error():
    body = {"error": "Not open to this account", "code": "AFFILIATES_NOT_AVAILABLE"}
    with mock.patch("requests.Session.get", return_value=FakeResponse(403, body)):
        with pytest.raises(AudialAPIError, match="AFFILIATES_NOT_AVAILABLE"):
            audial.affiliate_status()


def test_plain_403_is_an_auth_error():
    with mock.patch("requests.Session.get", return_value=FakeResponse(403, {})):
        with pytest.raises(AudialAuthError):
            audial.affiliate_status()


def test_payout_link_sends_country_and_returns_url():
    with mock.patch("requests.Session.post",
                    return_value=FakeResponse(200, {"url": "https://connect.test/x"})) as post:
        assert audial.affiliate_payout_link(country="US") == {"url": "https://connect.test/x"}
    assert post.call_args.args[0] == f"{BASE}/affiliate/payout-link"
    assert post.call_args.kwargs["json"] == {"country": "US"}


def test_payout_link_without_country_sends_empty_body():
    with mock.patch("requests.Session.post", return_value=FakeResponse(200, {"url": "u"})) as post:
        audial.affiliate_payout_link()
    assert post.call_args.kwargs["json"] == {}


def test_leave_requires_confirm():
    with mock.patch("requests.Session.post") as post:
        with pytest.raises(AudialError, match="confirm=True"):
            audial.affiliate_leave()
    post.assert_not_called()


def test_leave_confirmed_posts():
    left = dict(STATUS, joined=False, left=True)
    with mock.patch("requests.Session.post", return_value=FakeResponse(200, left)) as post:
        assert audial.affiliate_leave(confirm=True) == left
    assert post.call_args.args[0] == f"{BASE}/affiliate/leave"
    assert post.call_args.kwargs["json"] == {"confirm": True}


def test_cli_affiliate_status_json(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["audial", "affiliate", "status", "--json"])
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, STATUS)):
        commands.cli()
    assert json.loads(capsys.readouterr().out) == STATUS


def test_cli_join_without_agree_flag_exits_before_any_request(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["audial", "affiliate", "join", "--code", "capfret"])
    with mock.patch("requests.Session.post") as post, mock.patch("requests.Session.get") as get:
        with pytest.raises(SystemExit) as info:
            commands.cli()
    assert info.value.code == 1
    post.assert_not_called()
    get.assert_not_called()
    assert "accept_terms=True" in capsys.readouterr().err


def test_cli_terms_json(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["audial", "affiliate", "terms", "--json"])
    with mock.patch("requests.Session.get", return_value=FakeResponse(200, TERMS)):
        commands.cli()
    assert json.loads(capsys.readouterr().out) == TERMS
