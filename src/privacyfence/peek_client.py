"""Peek REST client and Peek's device sign-in.

A Peek token is only ever sent to the server it was issued for (ADR 0152):
the credential file records that server, every request goes to it, and
redirects are never followed. Nothing here logs a token, a device code,
page content, a comment body or an email address of a grant; log lines
carry the host and counts only.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parseaddr
from typing import Any, NoReturn
from urllib.parse import urlsplit

import requests

from . import secure_files

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_SECONDS = 30
VISIBILITIES = ("public", "signed-in", "restricted")
# PrivacyFence's own ceiling on a page it reads; the server's own max_upload
# (2 MiB by default) still applies.
UPLOAD_MAX_BYTES = 10 * 1024 * 1024
_SLUG_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
GRANT_KINDS = ("user", "group")
_GRANT_EMAIL_RE = re.compile(r'[^@\s,;<>()\[\]"]+@[^@\s,;<>()\[\]"]+')
_GRANT_EMAIL_MAX = 254

_LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")
_LOGIN_STATUSES = ("pending", "approved", "denied", "expired", "consumed")
_REAUTH = "Connect Peek on the Connect page (/connect)"
_SOURCE_DEVICE = "device"
_SOURCE_PROVISIONED = "provisioned"
_PROVISIONING_ID_RE = re.compile(r"[A-Za-z0-9._@-]{1,200}")
_UNEXPECTED_SHAPE = "Peek answered with something unexpected. Check the Peek server address."


class PeekClientError(Exception):
    """A Peek problem: bad input, a refused request, or an unusable answer.

    ``status`` is the HTTP status when the error came from an answer, else
    ``None``; ``detail`` is then Peek's own error text (cut to 200
    characters), else ``""``.
    """

    def __init__(self, message: str, *, status: int | None = None, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


# --- addresses and slugs ----------------------------------------------------


def normalize_base_url(raw: str) -> str:
    """Return ``scheme://host[:port][/path]`` for a Peek server address.

    Only ``https`` is accepted, plus ``http`` to a loopback host.
    """
    text = raw.strip().rstrip("/")
    try:
        parts = urlsplit(text)
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        hostname, port, parts = None, None, urlsplit("")
    if not hostname:
        raise PeekClientError("Enter the Peek server address, such as https://peek.example.com.")
    if parts.scheme != "https" and not (parts.scheme == "http" and hostname in _LOOPBACK_HOSTS):
        raise PeekClientError("The Peek server address must start with https:// (http:// is allowed only for localhost).")
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise PeekClientError("The Peek server address must not contain a user name, password, query or fragment.")
    host = f"[{hostname}]" if ":" in hostname else hostname
    netloc = host if port is None else f"{host}:{port}"
    return f"{parts.scheme}://{netloc}{parts.path}"


def validate_slug(slug: str) -> str:
    if not _SLUG_RE.fullmatch(slug):
        raise PeekClientError(f"Not a Peek page slug: {slug!r}")
    return slug


def bundle_base_url(section: dict[str, Any]) -> str:
    """The Peek server an organization bundle pins, or ``""`` when it pins none."""
    raw = section.get("base_url") or ""
    url = ""
    if raw:
        try:
            url = normalize_base_url(str(raw))
        except PeekClientError as exc:
            raise PeekClientError(f"Peek organization config is not usable: {exc}") from exc
    if not url:
        raise PeekClientError("Peek organization config not installed")
    return url


# --- HTTP -------------------------------------------------------------------


def _detail(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return "no detail"
    error = body.get("error") if isinstance(body, dict) else None
    return error[:200] if isinstance(error, str) and error else "no detail"


def _send(
    session: requests.Session,
    method: str,
    url: str,
    host: str,
    expect_json: bool = True,
    **kwargs: Any,
) -> requests.Response:
    """One request and the error mapping shared by sign-in and the client."""
    try:
        response = session.request(method, url, timeout=REQUEST_TIMEOUT_SECONDS, allow_redirects=False, **kwargs)
    except requests.RequestException as exc:
        raise PeekClientError(f"Could not reach Peek at {host}: {type(exc).__name__}") from exc
    status = response.status_code
    detail = "" if 200 <= status < 300 else _detail(response)
    if 300 <= status < 400:
        raise PeekClientError(
            f"Peek answered with a redirect (HTTP {status}). Check the Peek server address.",
            status=status,
            detail=detail,
        )
    if status == 401:
        raise PeekClientError(
            f"Peek refused the saved sign-in (HTTP 401). {_REAUTH} to connect again.", status=status, detail=detail
        )
    if status == 403:
        raise PeekClientError(f"Peek refused the request (HTTP 403): {detail}", status=status, detail=detail)
    if status == 404:
        raise PeekClientError(
            "Peek found no such page (HTTP 404). It may have been renamed or deleted: "
            "call peek_list_pages to see the current slugs.",
            status=status,
            detail=detail,
        )
    if status == 429:
        raise PeekClientError(
            "Peek is limiting how fast these requests can be made (HTTP 429). Wait a minute, then try again.",
            status=status,
            detail=detail,
        )
    if status == 415:
        raise PeekClientError(f"Peek refused the file (HTTP 415): {detail}", status=status, detail=detail)
    if not 200 <= status < 300:
        raise PeekClientError(f"Peek API error (HTTP {status}): {detail}", status=status, detail=detail)
    if not expect_json:
        return response
    try:
        response.json()
    except ValueError as exc:
        raise PeekClientError(
            f"Peek answered with something other than JSON (HTTP {status}). Check the Peek server address.",
            status=status,
            detail=_detail(response),
        ) from exc
    return response


def _host_of(url: str) -> str:
    return urlsplit(url).netloc


def _post_unauthenticated(base_url: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    url = base_url + path
    with requests.Session() as session:
        try:
            response = _send(session, "POST", url, _host_of(url), json=body)
        except PeekClientError as exc:
            if exc.status in (404, 405):
                raise PeekClientError(
                    f"Peek has no device sign-in at this address (HTTP {exc.status}). Check the Peek server address.",
                    status=exc.status,
                ) from exc
            raise
    return _as_dict(response.json())


# --- parsing helpers ----------------------------------------------------------


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise PeekClientError(_UNEXPECTED_SHAPE)
    return value


def _str(item: dict[str, Any], key: str) -> str:
    value = item.get(key)
    return value if isinstance(value, str) else ""


def _int(item: dict[str, Any], key: str) -> int:
    value = item.get(key)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _iso(item: dict[str, Any], key: str) -> str:
    """Peek's Unix seconds as ``2026-10-10T11:07:00Z`` (a text value passes through)."""
    value = item.get(key)
    if isinstance(value, str):
        return value
    seconds = _int(item, key)
    if not seconds:
        return ""
    return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bool(item: dict[str, Any], key: str) -> bool:
    """True only for the JSON value ``true``."""
    return item.get(key) is True


# --- device sign-in -------------------------------------------------------------


@dataclass(frozen=True)
class PeekDeviceLogin:
    device_code: str = field(repr=False)
    user_code: str
    verification_url: str
    interval: int
    expires_at: float


@dataclass(frozen=True)
class PeekLoginPoll:
    status: str
    token: str = field(default="", repr=False)


def start_device_login(base_url: str) -> PeekDeviceLogin:
    data = _post_unauthenticated(base_url, "/api/cli/login/start", {})
    device_code = _str(data, "device_code")
    user_code = _str(data, "user_code")
    verification_url = _str(data, "verification_url")
    expires_in = _int(data, "expires_in")
    if not (device_code and user_code and verification_url and expires_in):
        raise PeekClientError("Peek answered the sign-in request without a sign-in code.")
    if not verification_url.startswith(base_url + "/"):
        raise PeekClientError("Peek answered with a sign-in address on another server. Check the Peek server address.")
    interval = _int(data, "interval")
    return PeekDeviceLogin(
        device_code=device_code,
        user_code=user_code,
        verification_url=verification_url,
        interval=interval if interval >= 1 else 2,
        expires_at=time.time() + expires_in,
    )


def poll_device_login(base_url: str, device_code: str) -> PeekLoginPoll:
    data = _post_unauthenticated(base_url, "/api/cli/login/poll", {"device_code": device_code})
    status = _str(data, "status")
    token = _str(data, "token")
    if status not in _LOGIN_STATUSES or (status == "approved" and not token):
        raise PeekClientError("Peek answered the sign-in check with something unexpected.")
    return PeekLoginPoll(status=status, token=token if status == "approved" else "")


# --- credential file --------------------------------------------------------------


def save_token_file(path: str, base_url: str, token: str, *, source: str = "device", expires_at: int = 0) -> None:
    """Write the credential file. Only a provisioned token carries ``source`` and ``expires_at``."""
    record: dict[str, Any] = {"base_url": base_url, "token": token}
    if source == _SOURCE_PROVISIONED:
        record["source"] = _SOURCE_PROVISIONED
        record["expires_at"] = int(expires_at)
    secure_files.atomic_write_json(path, record)


def load_token_file(path: str) -> dict[str, str]:
    try:
        with open(path, encoding="utf-8") as handle:
            raw = handle.read()
    except FileNotFoundError as exc:
        raise PeekClientError("Peek is not authenticated. Connect Peek on the Connect page (/connect).") from exc
    except OSError as exc:
        raise _unreadable() from exc
    try:
        record = json.loads(raw)
    except ValueError as exc:
        raise _unreadable() from exc
    base_url = record.get("base_url") if isinstance(record, dict) else None
    token = record.get("token") if isinstance(record, dict) else None
    if not (isinstance(base_url, str) and base_url and isinstance(token, str) and token):
        raise _unreadable()
    source = record.get("source", _SOURCE_DEVICE)
    if source not in (_SOURCE_DEVICE, _SOURCE_PROVISIONED):
        raise _unreadable()
    expires_at = record.get("expires_at")
    try:
        return {
            "base_url": normalize_base_url(base_url),
            "token": token,
            "source": source,
            "expires_at": str(expires_at) if isinstance(expires_at, int) and not isinstance(expires_at, bool) else "0",
        }
    except PeekClientError as exc:
        raise _unreadable() from exc


def _unreadable() -> PeekClientError:
    return PeekClientError(f"Peek's saved sign-in could not be read. {_REAUTH} to connect again.")


def resolve_server(pinned_base_url: str, record: dict[str, str]) -> str:
    if pinned_base_url and pinned_base_url != record["base_url"]:
        raise PeekClientError(
            "Peek was connected to a different server than your organization uses. "
            f"{_REAUTH} to connect again."
        )
    return record["base_url"]


# --- results ------------------------------------------------------------------------


@dataclass(frozen=True)
class PeekPage:
    slug: str
    name: str
    owner: str
    size_bytes: int
    visibility: str  # may also be "restricted"
    url: str
    created_at: str
    version: int  # the latest version


@dataclass(frozen=True)
class PeekComment:
    id: int
    author: str
    body: str
    anchor_kind: str
    selector: str
    element_text: str
    created_at: str
    version: int
    verified: bool = False  # a signed-in Peek account wrote it


@dataclass(frozen=True)
class PeekVisit:
    """One visit. Peek also returns each visit's IP address and user agent;
    they are deliberately never carried (ADR 0154)."""

    visitor_name: str
    visited_at: str


@dataclass(frozen=True)
class PeekStats:
    slug: str
    name: str
    total_visits: int
    unique_visitors: int
    recent: list[PeekVisit] = field(default_factory=list)


@dataclass(frozen=True)
class PeekUploadResult:
    slug: str
    url: str
    visibility: str
    version: int
    version_url: str


@dataclass(frozen=True)
class PeekRenameResult:
    slug: str
    url: str
    name: str


@dataclass(frozen=True)
class PeekVersion:
    version: int
    size_bytes: int
    created_at: str
    url: str


@dataclass(frozen=True)
class PeekGrant:
    kind: str  # "user" or "group"
    email: str
    created_at: str


def validate_grant(kind: str, email: str) -> tuple[str, str]:
    """Return ``(kind, email)`` with the email trimmed and lower-cased."""
    if kind not in GRANT_KINDS:
        raise PeekClientError("kind must be user or group.")
    address = email.strip().lower()
    if (
        len(address) > _GRANT_EMAIL_MAX
        or not _GRANT_EMAIL_RE.fullmatch(address)
        or parseaddr(address) != ("", address)
    ):
        raise PeekClientError("Enter one email address, such as alice@example.com.")
    return kind, address


def _page(item: Any) -> PeekPage:
    d = _as_dict(item)
    return PeekPage(
        slug=_str(d, "slug"),
        name=_str(d, "name"),
        owner=_str(d, "owner"),
        size_bytes=_int(d, "size"),
        visibility=_str(d, "visibility"),
        url=_str(d, "url"),
        created_at=_iso(d, "created_at"),
        version=_int(d, "version"),
    )


def _comment(item: Any) -> PeekComment:
    d = _as_dict(item)
    return PeekComment(
        id=_int(d, "id"),
        author=_str(d, "author"),
        body=_str(d, "body"),
        anchor_kind=_str(d, "anchor_kind"),
        selector=_str(d, "selector"),
        element_text=_str(d, "element_text"),
        created_at=_iso(d, "created_at"),
        version=_int(d, "version"),
        verified=_bool(d, "verified"),
    )


def _version(item: Any) -> PeekVersion:
    d = _as_dict(item)
    return PeekVersion(
        version=_int(d, "version"), size_bytes=_int(d, "size"), created_at=_iso(d, "created_at"), url=_str(d, "url")
    )


def _grant(item: Any) -> PeekGrant:
    d = _as_dict(item)
    return PeekGrant(kind=_str(d, "kind"), email=_str(d, "email"), created_at=_iso(d, "created_at"))


PASSWORDS_REMOVED = (
    "Peek no longer has page passwords. Use restricted, then grant access to people with peek_grant_access."
)


def normalize_visibility(value: str) -> str:
    """Peek's visibility for ``value``: ``private`` is Peek's old name for ``signed-in``."""
    value = value.strip()
    if value == "private":
        return "signed-in"
    if value == "password":
        raise PeekClientError(PASSWORDS_REMOVED)
    if value not in VISIBILITIES:
        raise PeekClientError("visibility must be public, signed-in or restricted.")
    return value


@dataclass(frozen=True)
class PeekVisibilityResult:
    visibility: str
    notified: bool


# --- client ----------------------------------------------------------------------------


class PeekClient:
    def __init__(self, base_url: str, token: str) -> None:
        self._base_url = base_url
        self._token = token
        self._session = requests.Session()

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def host(self) -> str:
        return _host_of(self._base_url)

    def __repr__(self) -> str:
        return f"PeekClient({self.host})"

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """The single choke point: adds the bearer token, returns parsed JSON."""
        headers = {"Authorization": f"Bearer {self._token}"}
        response = _send(self._session, method, self._base_url + path, self.host, headers=headers, **kwargs)
        return response.json()

    def _request_text(self, method: str, path: str) -> requests.Response:
        """Like ``_request`` for an answer that is not JSON; returns the response."""
        headers = {"Authorization": f"Bearer {self._token}"}
        return _send(
            self._session, method, self._base_url + path, self.host, expect_json=False, headers=headers
        )

    def check_connection(self) -> str:
        self._request("GET", "/api/uploads")
        return self.host

    def list_pages(self) -> list[PeekPage]:
        pages = [_page(item) for item in _as_list(self._request("GET", "/api/uploads"))]
        logger.debug("Peek at %s listed %d page(s)", self.host, len(pages))
        return sorted(pages, key=lambda page: page.created_at, reverse=True)

    def get_page(self, slug: str) -> PeekPage:
        validate_slug(slug)
        for page in self.list_pages():
            if page.slug == slug:
                return page
        raise PeekClientError(
            f"No Peek page {slug!r} among the pages this account can manage. "
            "It may have been renamed or deleted: call peek_list_pages to see the current slugs."
        )

    def get_page_details(self, slug: str) -> PeekPage:
        """One page by slug, also a page the account only views (Peek 0.19.0 or later)."""
        validate_slug(slug)
        try:
            data = self._request("GET", f"/api/uploads/{slug}")
        except PeekClientError as exc:
            if exc.status == 404 and exc.detail == "no detail":
                raise PeekClientError(
                    "This Peek server is older than 0.19.0, which added reading a page's HTML. "
                    "Ask the Peek admin to update Peek.",
                    status=404,
                ) from exc
            if exc.status == 404 and exc.detail.startswith("page was renamed"):
                raise PeekClientError(
                    f"Peek says: {exc.detail}. Use that slug.", status=404, detail=exc.detail
                ) from exc
            raise
        return _page(_as_dict(data))

    def get_page_html(self, slug: str, version: int = 0) -> str:
        """The stored HTML of one version; version 0 means the latest."""
        validate_slug(slug)
        which = "latest" if version <= 0 else str(version)
        try:
            response = self._request_text("GET", f"/api/uploads/{slug}/versions/{which}/html")
        except PeekClientError as exc:
            if version > 0 and exc.status == 404 and exc.detail == "version not found":
                raise PeekClientError(
                    f"Peek has no version {version} of this page (HTTP 404). Retention may have removed it.",
                    status=404,
                    detail=exc.detail,
                ) from exc
            raise
        content = response.content
        if len(content) > UPLOAD_MAX_BYTES:
            raise PeekClientError("This page is larger than 10 MB, more than PrivacyFence reads.")
        try:
            html = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PeekClientError("Peek returned a page that is not UTF-8 text.") from exc
        logger.debug("Peek at %s returned a page of %d byte(s)", self.host, len(content))
        return html

    def get_comments(self, slug: str, version: int = 0) -> list[PeekComment]:
        validate_slug(slug)
        kwargs: dict[str, Any] = {"params": {"v": str(version)}} if version > 0 else {}
        try:
            data = self._request("GET", f"/api/uploads/{slug}/comments", **kwargs)
        except PeekClientError as exc:
            if version > 0 and exc.status == 404:
                raise PeekClientError(
                    f"Peek has no version {version} of this page (HTTP 404). Retention may have removed it.",
                    status=404,
                ) from exc
            raise
        comments = sorted((_comment(item) for item in _as_list(data)), key=lambda c: (c.created_at, c.id))
        logger.debug("Peek at %s returned %d comment(s)", self.host, len(comments))
        return comments

    def get_stats(self, slug: str) -> PeekStats:
        validate_slug(slug)
        data = _as_dict(self._request("GET", f"/api/uploads/{slug}/stats"))
        recent = data.get("recent")
        visits = [
            PeekVisit(visitor_name=_str(_as_dict(v), "name"), visited_at=_iso(_as_dict(v), "visited_at"))
            for v in (recent if isinstance(recent, list) else [])
        ]
        return PeekStats(
            slug=_str(data, "slug"),
            name=_str(data, "name"),
            total_visits=_int(data, "total_visits"),
            unique_visitors=_int(data, "unique_visitors"),
            recent=visits,
        )

    def upload_page(self, data: bytes, name: str, visibility: str, slug: str = "") -> PeekUploadResult:
        if slug:
            validate_slug(slug)
            if visibility:
                raise PeekClientError("A new version keeps the page's visibility; change it with set_visibility.")
            form = {"slug": slug}
        else:
            form = {"visibility": normalize_visibility(visibility)}
        result = _as_dict(
            self._request("POST", "/api/upload", files={"file": (name, data, "text/html")}, data=form)
        )
        return PeekUploadResult(
            slug=_str(result, "slug"),
            url=_str(result, "url"),
            visibility=_str(result, "visibility"),
            version=_int(result, "version"),
            version_url=_str(result, "version_url"),
        )

    def set_visibility(self, slug: str, visibility: str) -> PeekVisibilityResult:
        validate_slug(slug)
        result = _as_dict(
            self._request(
                "POST", f"/api/uploads/{slug}/visibility", json={"visibility": normalize_visibility(visibility)}
            )
        )
        return PeekVisibilityResult(visibility=_str(result, "visibility"), notified=_bool(result, "notified"))

    def delete_page(self, slug: str) -> None:
        validate_slug(slug)
        self._request("DELETE", f"/api/uploads/{slug}")

    def rename_page(self, slug: str, name: str) -> PeekRenameResult:
        validate_slug(slug)
        if not 1 <= len(name.strip()) <= 200:
            raise PeekClientError("A Peek page name is 1 to 200 characters.")
        result = _as_dict(self._request("POST", f"/api/uploads/{slug}/name", json={"name": name}))
        return PeekRenameResult(slug=_str(result, "slug"), url=_str(result, "url"), name=_str(result, "name"))

    def add_comment(
        self, slug: str, body: str, selector: str, element_text: str, version: int = 0
    ) -> PeekComment:
        validate_slug(slug)
        payload = {"body": body, "selector": selector, "element_text": element_text}
        kwargs: dict[str, Any] = {"json": payload}
        if version > 0:
            kwargs["params"] = {"v": str(version)}
        try:
            result = self._request("POST", f"/api/uploads/{slug}/account-comments", **kwargs)
        except PeekClientError as exc:
            if version > 0 and exc.status == 404 and exc.detail == "version not found":
                raise PeekClientError(
                    f"Peek has no version {version} of this page (HTTP 404). Retention may have removed it.",
                    status=404,
                    detail=exc.detail,
                ) from exc
            if exc.status in (404, 405):
                raise PeekClientError(
                    "This Peek server does not accept comments from PrivacyFence: "
                    "it has no account comment endpoint. See the Peek setup guide.",
                    status=exc.status,
                ) from exc
            raise
        return _comment(result)

    def list_versions(self, slug: str) -> list[PeekVersion]:
        validate_slug(slug)
        versions = [_version(item) for item in _as_list(self._request("GET", f"/api/uploads/{slug}/versions"))]
        logger.debug("Peek at %s listed %d version(s)", self.host, len(versions))
        return sorted(versions, key=lambda v: v.version, reverse=True)

    def list_grants(self, slug: str) -> list[PeekGrant]:
        validate_slug(slug)
        grants = [_grant(item) for item in _as_list(self._request("GET", f"/api/uploads/{slug}/grants"))]
        logger.debug("Peek at %s listed %d grant(s)", self.host, len(grants))
        return sorted(grants, key=lambda g: (g.kind, g.email))

    def add_grant(self, slug: str, kind: str, email: str) -> bool:
        """Grant access; returns whether Peek emailed the grantee."""
        validate_slug(slug)
        kind, email = validate_grant(kind, email)
        try:
            result = _as_dict(self._request("POST", f"/api/uploads/{slug}/grants", json={"kind": kind, "email": email}))
        except PeekClientError as exc:
            _raise_grant_error(exc)
        return _bool(result, "notified")

    def remove_grant(self, slug: str, kind: str, email: str) -> None:
        validate_slug(slug)
        kind, email = validate_grant(kind, email)
        try:
            self._request("DELETE", f"/api/uploads/{slug}/grants", json={"kind": kind, "email": email})
        except PeekClientError as exc:
            if exc.status == 404 and exc.detail == "grant not found":
                raise PeekClientError(
                    "Peek has no such grant on this page (HTTP 404). Call peek_list_grants to see who has access.",
                    status=404,
                    detail=exc.detail,
                ) from exc
            _raise_grant_error(exc)


def _raise_grant_error(exc: PeekClientError) -> NoReturn:
    if exc.status == 400 and exc.detail.startswith("group grants need"):
        raise PeekClientError(
            "This Peek server cannot check Google group membership, so it does not accept group grants. "
            "Grant access to people one by one, or ask the Peek admin to set up group lookup.",
            status=400,
            detail=exc.detail,
        ) from exc
    raise exc


# --- provisioning ------------------------------------------------------------------------


@dataclass(frozen=True)
class PeekProvisionedAccount:
    external_id: str
    account_id: int
    created: bool
    adopted: bool
    disabled: bool
    has_token: bool
    token_expires_at: int


@dataclass(frozen=True)
class PeekMintedToken:
    token: str = field(repr=False)
    token_id: int
    expires_at: int


class PeekProvisioningClient:
    """Peek's provisioning API, called with the organization's scoped provisioning key."""

    def __init__(self, base_url: str, key: str) -> None:
        self._base_url = base_url
        self._key = key
        self._session = requests.Session()

    @property
    def host(self) -> str:
        return _host_of(self._base_url)

    def __repr__(self) -> str:
        return f"PeekProvisioningClient({self.host})"

    def _call(self, name: str, method: str, path: str, external_id: str = "", **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {self._key}"}
        logger.info("Peek provisioning at %s: %s %s", self.host, name, external_id)
        try:
            return _send(self._session, method, self._base_url + path, self.host, headers=headers, **kwargs).json()
        except PeekClientError as exc:
            raise self._mapped(exc, name) from exc

    @staticmethod
    def _mapped(exc: PeekClientError, name: str) -> PeekClientError:
        status, detail = exc.status, exc.detail
        if status == 401:
            message = "Peek refused the provisioning key (HTTP 401). Check the key in the daemon's environment."
        elif status == 404 and detail == "no detail":
            message = (
                "This Peek server has no provisioning API (HTTP 404). "
                "Update Peek, or turn off Peek auto-provisioning."
            )
        elif status == 404 and name == "mint_token":
            message = "Peek has no provisioned account for this person (HTTP 404)."
        elif status in (403, 409):
            message = f"Peek refused to provision this account (HTTP {status}): {detail}"
        else:
            return exc
        return PeekClientError(message, status=status, detail=detail)

    @staticmethod
    def _valid_id(external_id: str) -> str:
        if not _PROVISIONING_ID_RE.fullmatch(external_id):
            raise PeekClientError(f"Not a Peek provisioning id: {external_id!r}")
        return external_id

    def check(self) -> int:
        """The number of accounts this key manages."""
        data = _as_dict(self._call("check", "GET", "/api/provisioning/self"))
        accounts = data.get("accounts")
        return accounts if isinstance(accounts, int) and not isinstance(accounts, bool) else 0

    def upsert_account(self, external_id: str, email: str, name: str) -> PeekProvisionedAccount:
        self._valid_id(external_id)
        data = _as_dict(
            self._call(
                "upsert_account",
                "PUT",
                f"/api/provisioning/accounts/{external_id}",
                external_id,
                json={"email": email, "name": name},
            )
        )
        return PeekProvisionedAccount(
            external_id=_str(data, "external_id"),
            account_id=_int(data, "account_id"),
            created=_bool(data, "created"),
            adopted=_bool(data, "adopted"),
            disabled=_bool(data, "disabled"),
            has_token=_bool(data, "has_token"),
            token_expires_at=_int(data, "token_expires_at"),
        )

    def mint_token(self, external_id: str, expires_days: int = 90) -> PeekMintedToken:
        self._valid_id(external_id)
        data = _as_dict(
            self._call(
                "mint_token",
                "POST",
                f"/api/provisioning/accounts/{external_id}/token",
                external_id,
                json={"expires_days": expires_days},
            )
        )
        token = _str(data, "token")
        if not token:
            raise PeekClientError(_UNEXPECTED_SHAPE)
        return PeekMintedToken(token=token, token_id=_int(data, "token_id"), expires_at=_int(data, "expires_at"))

    def release_account(self, external_id: str) -> bool:
        """Whether Peek had a link to release (``False``: it had none)."""
        self._valid_id(external_id)
        try:
            data = _as_dict(
                self._call("release_account", "DELETE", f"/api/provisioning/accounts/{external_id}", external_id)
            )
        except PeekClientError as exc:
            if exc.status == 404 and exc.detail != "no detail":
                return False
            raise
        return _bool(data, "released")
