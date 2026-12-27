"""
Affiliate program: join, read your status, get the payout setup link, leave.

The person must agree to the terms themselves and finish Stripe's identity and
bank form themselves (``affiliate_payout_link``). The code is reserved when
they join and turns on once payout setup is complete.
"""

from typing import Any, Dict, Optional

from audial.api.exceptions import AudialError
from audial.api.proxy import AudialProxy

__all__ = [
    "affiliate_terms",
    "affiliate_status",
    "affiliate_join",
    "affiliate_payout_link",
    "affiliate_leave",
]


def affiliate_terms() -> Dict[str, Any]:
    """
    Read the current program terms (needs no sign-in).

    Returns:
        Dict[str, Any]: ``version``, ``summary`` (a list of plain sentences) and ``url``.
    """
    return AudialProxy().affiliate_terms()


def affiliate_status(api_key: Optional[str] = None) -> Dict[str, Any]:
    """
    Read the account's affiliate status.

    Returns:
        Dict[str, Any]: ``joined``, ``terms``, and once joined ``code``, ``link``,
            ``codeActive``, ``payouts`` (``state``, ``country``), ``figures``,
            ``nextPayout`` and ``history``. ``newerTerms`` appears when the terms
            have changed since the person agreed.

    Raises:
        AudialAuthError: If the credentials are rejected.
        AudialAPIError: For any other error, with the API's ``code``
            (for example ``AFFILIATES_NOT_AVAILABLE``).
    """
    return AudialProxy(api_key).affiliate_status()


def affiliate_join(
    code: Optional[str] = None,
    accept_terms: bool = False,
    api_key: Optional[str] = None,
    terms_version: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Join the affiliate program.

    Only pass ``accept_terms=True`` after the person has read and agreed to the
    terms (``affiliate_terms()``). Nothing is sent otherwise.

    Args:
        code (str, optional): The code to reserve (4-20 letters and digits). The
            API picks one when omitted.
        accept_terms (bool): The person agrees to the current terms.
        api_key (str, optional): API key override.
        terms_version (str, optional): The ``version`` that ``affiliate_terms()``
            returned and the person was shown. Sent as given, so the person
            agrees to exactly what they read; the API answers ``TERMS_OUTDATED``
            if the terms have changed since. When omitted, the current version
            is fetched and sent.

    Returns:
        Dict[str, Any]: The status view. The code turns on once payout setup is
            complete (see ``affiliate_payout_link``).

    Raises:
        AudialError: If ``accept_terms`` is not True (no request is made).
        AudialAPIError: ``CODE_INVALID``, ``CODE_TAKEN``, ``ALREADY_AFFILIATE``,
            ``TERMS_OUTDATED``, ``AFFILIATES_NOT_AVAILABLE`` ...
    """
    if accept_terms is not True:
        raise AudialError("Pass accept_terms=True once the person has agreed to the terms")
    proxy = AudialProxy(api_key)
    version = terms_version if terms_version is not None else proxy.affiliate_terms().get("version")
    body: Dict[str, Any] = {"acceptTerms": True, "termsVersion": version}
    if code:
        body["code"] = code
    return proxy.affiliate_join(body)


def affiliate_payout_link(
    country: Optional[str] = None, api_key: Optional[str] = None
) -> Dict[str, Any]:
    """
    Get Stripe's payout setup link. The person opens it and fills in the
    identity and bank form themselves.

    Args:
        country (str, optional): Two-letter country code of the bank account.

    Returns:
        Dict[str, Any]: ``{"url": ...}``.

    Raises:
        AudialAPIError: ``COUNTRY_NOT_SUPPORTED``, ``NOT_AFFILIATE``,
            ``RECONNECT_REQUIRED`` ...
    """
    return AudialProxy(api_key).affiliate_payout_link(country)


def affiliate_leave(confirm: bool = False, api_key: Optional[str] = None) -> Dict[str, Any]:
    """
    Leave the program. The code turns off at once and earning stops that day;
    what was already earned is paid after its hold.

    Raises:
        AudialError: If ``confirm`` is not True (no request is made).
        AudialAPIError: ``NOT_AFFILIATE`` ...
    """
    if confirm is not True:
        raise AudialError("Pass confirm=True to leave the affiliate program")
    return AudialProxy(api_key).affiliate_leave()
