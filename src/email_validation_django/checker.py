"""One check per address with POST /v1/validate, and the decision.

One credit per completed check (``unknown`` results, malformed addresses and the sandbox test addresses are free).
A result is kept in Django's cache under a hash of the normalised address, so a form sent again is not charged again.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import unicodedata
from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import ValidationError
from django.core.signals import setting_changed
from django.core.validators import validate_email
from email_validation import EmailValidation, EmailValidationError

from ._hidden_key import HiddenKey

logger = logging.getLogger("email_validation_django")

#: The statuses a validator may fail on (``valid`` always passes).
FAILABLE = ("invalid", "disposable", "catch_all", "unknown")
US_BASE_URL = "https://api.email-validation.org"
EU_BASE_URL = "https://api-eu.email-validation.org"
#: The verdict when the check could not finish and the validator fails closed.
UNAVAILABLE = "unavailable"
#: The verdict for a ``valid`` address that fails only for its action (``STOP_ON_REMOVE``).
REFUSED = "refused"
#: How an ``invalid`` is kept in the cache.
_KEPT_INVALID = "invalid.2"
#: Behind the status in the cache where a validator stops on remove: the action was looked at, and was it ``remove``.
_KEPT_ACTION = ".3"
_KEPT_REMOVE = ".3.remove"
#: A full mailbox and a ``catch_all`` may soon be another answer: kept this long at most, whatever ``CACHE_TTL`` says.
ASK_AGAIN_S = 86_400

DEFAULTS: dict[str, Any] = {
    # your API key; by default the EV_API_KEY environment variable (never put it in code)
    "API_KEY": None,
    # the US endpoint; for EU data residency https://api-eu.email-validation.org (the same key works)
    "BASE_URL": None,
    # the statuses that fail; catch_all and unknown pass unless listed
    "FAIL_ON": ["invalid"],
    # also fail disposable (throwaway) addresses
    "BLOCK_DISPOSABLE": False,
    # True: also fail every address whose action is ``remove``, whatever its status (a known spam trap is ``valid``)
    "STOP_ON_REMOVE": False,
    # a check that cannot finish (timeout, no connection, 5xx or 429, no credits, no key) passes and logs a warning
    "FAIL_OPEN": True,
    # seconds the API may spend (5 to 15), and seconds this app waits: a few above it
    "TIMEOUT": 5,
    "CLIENT_TIMEOUT": 8,
    # the cache alias for results, and how long a result is kept (seconds; a full mailbox and a
    # catch_all 24 hours at most); unknown results are never kept
    "CACHE": "default",
    "CACHE_TTL": 3600,
    # replaces the HTTP transport of the SDK (a proxy, or a test's stub)
    "TRANSPORT": None,
}

_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+$")
# https, or plain http to this machine only: anywhere else the key would cross the network in clear
_SAFE_BASE_URL = re.compile(r"^(?:https://|http://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?(?:/|\Z))")
_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}\Z")
_REQUEST_ID = re.compile(r"^req_[A-Za-z0-9]{1,60}\Z")
_lock = threading.Lock()
_clients: dict[tuple[Any, ...], EmailValidation] = {}


def _shares_key(text: str, key: str) -> bool:
    """True when ``text`` holds 12 or more characters of the key in a row: such a value is never kept."""
    run = 12
    if len(key) < run:
        return key != "" and key in text
    return any(key[i : i + run] in text for i in range(len(key) - run + 1))


def _code_of(value: object, key: str) -> str:
    """Our error code as sent (lowercase, digits, ``_``), never cleaned into shape: anything else is no code."""
    return value if isinstance(value, str) and _CODE.match(value) and not _shares_key(value, key) else ""


def _request_id_of(value: object, key: str) -> str | None:
    """A request id of our shape (``req_`` and letters or digits), else None."""
    return value if isinstance(value, str) and _REQUEST_ID.match(value) and not _shares_key(value, key) else None


def _merged() -> dict[str, Any]:
    """The defaults, then the ``EMAIL_VALIDATION`` setting; the key as a ``HiddenKey``."""
    merged = {**DEFAULTS, **getattr(settings, "EMAIL_VALIDATION", {})}
    merged["API_KEY"] = HiddenKey(merged["API_KEY"])
    return merged


def config() -> dict[str, Any]:
    """The defaults, then the ``EMAIL_VALIDATION`` setting, then EV_API_KEY / EV_BASE_URL for what is unset.
    ``API_KEY`` is a ``HiddenKey``.

    A ``BASE_URL`` (or ``EV_BASE_URL``) that is set but empty stays empty: a check then sends nothing."""
    merged = _merged()
    if not merged["API_KEY"]:
        merged["API_KEY"] = HiddenKey(os.environ.get("EV_API_KEY"))
    merged["BASE_URL"] = _endpoint(merged["BASE_URL"])[1]
    return merged


def _endpoint(given: Any) -> tuple[str, Any]:
    """The endpoint and the setting it came from. Only an absent value means the US endpoint: one that is set but
    empty is ``""``, so an EU setting that came through empty never sends an address to the US."""
    name = "EMAIL_VALIDATION['BASE_URL']"
    if given is None:
        name, given = "EV_BASE_URL", os.environ.get("EV_BASE_URL", US_BASE_URL)
    return name, given if str(given or "").strip() else ""


def empty_endpoint() -> str | None:
    """What to do about a ``BASE_URL`` (or ``EV_BASE_URL``) that is set but empty, else None."""
    name, url = _endpoint(_merged()["BASE_URL"])
    if url:
        return None
    return f"{name} is set but empty; unset it to use {US_BASE_URL}, or set it to {EU_BASE_URL} for EU data residency"


def normalise(email: str) -> str:
    """The form under which two addresses count as one: trimmed, before the ``@`` A to Z in lower case, the domain in
    lower case."""
    text = email.strip()
    at = text.rfind("@") + 1
    name = text[:at].translate({c: c + 32 for c in range(65, 91)})
    domain = unicodedata.normalize("NFC", text[at:]).lower()
    own = "\u03c2" in domain or domain != unicodedata.normalize("NFC", domain)
    return name + (text[at:] + " " if own else domain)


def cache_key(email: str, base_url: str | None = None) -> str:
    """A hash of the address, never the address itself."""
    base = (config()["BASE_URL"] if base_url is None else base_url).rstrip("/")
    return "email-validation:" + hashlib.sha256(f"{base}|{normalise(email)}".encode()).hexdigest()


def _from_kept(kept: object, email: str) -> tuple[str, bool | None] | None:
    """The status a kept entry gives and whether its action was ``remove`` (None: nobody looked), or None: a plain
    ``invalid`` is asked for again where it may be."""
    if not isinstance(kept, str):
        return None
    for status in ("valid", *FAILABLE):
        if kept in (status + _KEPT_ACTION, status + _KEPT_REMOVE):
            return status, kept == status + _KEPT_REMOVE
    if kept == _KEPT_INVALID:
        return "invalid", None
    if kept == "invalid" and re.search(r"[Kk`].*@", email, re.DOTALL):
        return None
    return (kept, None) if kept in ("valid", *FAILABLE) else None


def statuses(fail_on: Iterable[str]) -> tuple[str, ...]:
    picked = tuple(dict.fromkeys(fail_on))
    for status in picked:
        if status not in FAILABLE:
            raise ValueError(f"email-validation: a validator fails only on {', '.join(FAILABLE)}; got {status!r}")
    return picked


def default_fail_on(cfg: dict[str, Any]) -> tuple[str, ...]:
    picked = list(cfg["FAIL_ON"])
    if cfg["BLOCK_DISPOSABLE"]:
        picked.append("disposable")
    return statuses(picked)


def _well_formed(email: str) -> bool:
    """True when Django's ``validate_email`` accepts the address. The validator may sit on a field without it (a
    ``CharField``), and on ``forms.EmailField`` every validator runs even after that check fails."""
    try:
        validate_email(email)
    except ValidationError:
        return False
    return True


def on_remove(value: bool | None) -> bool | None:
    if value is not None and not isinstance(value, bool):
        raise TypeError("email-validation: stop_on_remove must be True or False")
    return value


def verdict(
    value: object,
    fail_on: Iterable[str] | None = None,
    fail_open: bool | None = None,
    stop_on_remove: bool | None = None,
) -> str | None:
    """None when the value passes; else a failing status, ``refused`` (a ``valid`` address, only for its action), or
    ``unavailable``."""
    given = None if fail_on is None else statuses(fail_on)  # a mistake in the code that calls this is raised
    removes = None if stop_on_remove is None else on_remove(stop_on_remove)  # so is this one
    if value is None:
        return None  # empty is the field's ``required`` decision
    if not isinstance(value, str):
        return "invalid"
    email = value.strip()
    if not email:
        return None
    lets_through = fail_open is not False
    try:
        cfg = config()
        if fail_open is None:
            lets_through = bool(cfg["FAIL_OPEN"])
        failing = default_fail_on(cfg) if given is None else given
        if removes is None:
            removes = on_remove(cfg["STOP_ON_REMOVE"]) or False
        # not an address by Django's own email check (the one forms.EmailField runs): nothing is sent (the API's answer
        # would be ``invalid`` with the action ``remove``)
        if len(email) > 254 or not _SHAPE.match(email) or not _well_formed(email):
            return "invalid" if removes or "invalid" in failing else None
        status, remove = _answer(email, cfg, lets_through, removes, failing)
    except Exception as error:  # noqa: BLE001 - whatever failed here, the address was not checked
        return _unfinished(lets_through, code="internal_error", hint=type(error).__name__)
    if status == UNAVAILABLE or status in failing:
        return status
    # never an unknown result, nor an answer without an action or with one we do not know
    if removes and remove and status != "unknown":
        return REFUSED if status == "valid" else status
    return None


def _answer(
    email: str, cfg: dict[str, Any], fail_open: bool, removes: bool, failing: tuple[str, ...]
) -> tuple[str | None, bool | None]:
    """The status and whether the action is ``remove``. With ``removes``, an answer kept by a validator that did not look
    at the action is asked for again, unless its status fails anyway."""
    key = cache_key(email, cfg["BASE_URL"])
    cached = _from_kept(_remembered(cfg, key), email)
    if cached is not None and not (removes and cached[1] is None and cached[0] not in failing):
        return cached
    result = _checked(email, cfg, fail_open)
    if not isinstance(result, dict):
        return result, None
    status, remove = result["status"], result.get("action") == "remove"
    # an unknown result may be known a little later, and asking again is free: it is not kept; nor is a status that
    # is none of ours (only ours are ever read back)
    if status in ("valid", *FAILABLE) and status != "unknown":
        soon = status == "catch_all" or result.get("reason") == "mailbox_full"
        kept = _KEPT_INVALID if status == "invalid" else status
        if removes:
            kept = status + (_KEPT_REMOVE if remove else _KEPT_ACTION)
        _remember(cfg, key, kept, soon)
    return status, remove


def _checked(email: str, cfg: dict[str, Any], fail_open: bool) -> dict[str, Any] | str | None:
    """The API's result; ``unavailable`` or None for a check that could not finish."""
    api_key: HiddenKey = cfg["API_KEY"]
    if not api_key:
        return _unfinished(fail_open, code="no_api_key")
    if not api_key.sendable():
        return _unfinished(fail_open, code="bad_api_key")
    if not cfg["BASE_URL"]:
        return _unfinished(fail_open, code="base_url_empty", hint=empty_endpoint())
    if not _SAFE_BASE_URL.match(str(cfg["BASE_URL"])):
        # never sends the key over plain http to another host (an EV_BASE_URL typo or a planted value)
        return _unfinished(fail_open, code="base_url_not_https")
    try:
        result = _ask(api_key, cfg, email)
    except EmailValidationError as error:
        # the code, HTTP status and request id only, each in our shape: never the address or the API's message
        return _unfinished(
            fail_open,
            code=api_key.use(lambda plain: _code_of(error.code, plain)) or "api_error",
            status=error.status,
            request_id=api_key.use(lambda plain: _request_id_of(error.request_id, plain)),
        )
    status = result.get("status") if isinstance(result, dict) else None
    if not isinstance(status, str):
        return _unfinished(fail_open, code="unexpected_response")
    return result


def _remembered(cfg: dict[str, Any], key: str) -> Any:
    """The kept status, or None: a cache that fails has none."""
    try:
        return caches[cfg["CACHE"]].get(key)
    except Exception as error:  # noqa: BLE001 - the address is checked, as without a kept status
        logger.warning("email-validation: the cache could not be read (%s)", type(error).__name__)
        return None


def _remember(cfg: dict[str, Any], key: str, status: str, soon: bool) -> None:
    try:
        ttl = int(cfg["CACHE_TTL"])
        caches[cfg["CACHE"]].set(key, status, min(ttl, ASK_AGAIN_S) if soon else ttl)
    except Exception as error:  # noqa: BLE001 - the result counts all the same
        logger.warning("email-validation: the cache could not be written (%s)", type(error).__name__)


def _ask(api_key: HiddenKey, cfg: dict[str, Any], email: str) -> Any:
    """The API's result; an error is raised from here."""
    try:
        return _client(api_key, cfg).validate(email, timeout=int(cfg["TIMEOUT"]))
    except BaseException as error:  # noqa: BLE001 - raised again below
        failed = error
    failed.__cause__ = failed.__context__ = None
    try:
        raise failed.with_traceback(None)
    finally:
        del failed  # no reference cycle


def _unfinished(fail_open: bool, **context: object) -> str | None:
    logger.warning(
        "email-validation: the address could not be checked; it was %s (code=%s status=%s request_id=%s)%s",
        "accepted (fail open)" if fail_open else "refused (fail closed)",
        context.get("code"),
        context.get("status"),
        context.get("request_id"),
        f": {context['hint']}" if context.get("hint") else "",
    )
    return None if fail_open else UNAVAILABLE


def _client(api_key: HiddenKey, cfg: dict[str, Any]) -> EmailValidation:
    """One client per key, endpoint and transport (it keeps its connections), built on first use."""
    of_key = api_key.use(lambda plain: hashlib.sha256(plain.encode("utf-8", "surrogatepass")).hexdigest())
    signature = (of_key, cfg["BASE_URL"], float(cfg["CLIENT_TIMEOUT"]), id(cfg["TRANSPORT"]))
    with _lock:
        client = _clients.get(signature)
        if client is None:
            client = api_key.use(
                lambda plain: EmailValidation(
                    plain,
                    base_url=cfg["BASE_URL"],
                    timeout=float(cfg["CLIENT_TIMEOUT"]),
                    # a visitor is waiting: one attempt, never a retry
                    max_retries=0,
                    transport=cfg["TRANSPORT"],
                )
            )
            _clients[signature] = client
        return client


def _reset(*, setting: str, **_: object) -> None:
    if setting == "EMAIL_VALIDATION":
        with _lock:
            _clients.clear()


setting_changed.connect(_reset)
