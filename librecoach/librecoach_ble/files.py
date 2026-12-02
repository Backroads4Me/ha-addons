"""Authenticated LibreCoach downloads and configuration import.

Node-RED writes exports to `<config>/librecoach/exports/`, which Home Assistant
does not publish. Notifications link to them, and to the import page, through
links signed with `async_sign_path` (homeassistant/components/http/auth.py):
the auth middleware accepts a valid `authSig` query parameter in place of a
bearer token for GET and HEAD. A link click carries no bearer token, because
the frontend keeps its token in localStorage rather than a cookie, so a signed
link is how a notification reaches an authenticated view.

The link views read the middleware's verdict (KEY_AUTHENTICATED) rather than
setting requires_auth. With requires_auth, an expired link raises
HTTPUnauthorized, which the ban middleware (homeassistant/components/http/ban.py)
reports as a "Login attempt failed" notification and counts toward an IP ban.
Answering with an "expired link" page instead keeps an owner who clicks an old
notification from seeing a security alert.

The import upload is a POST, which a signed link cannot authorize. The signed
import page carries a single-use code instead (`files_core.ImportCodes`), and
the upload view accepts only a live code. Accepted uploads go to the Node-RED
import route, which the add-on protects with the Node-RED add-on's `http_node`
basic auth; the credentials reach this integration through CONFIG_PATH.
"""
from __future__ import annotations

import html
import json
import logging
import secrets
import time
from datetime import timedelta
from pathlib import Path

import aiohttp
import voluptuous as vol
from aiohttp import web
from homeassistant.components import persistent_notification
from homeassistant.components.http import KEY_AUTHENTICATED, KEY_HASS, HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval

from . import import_page
from .const import CONFIG_PATH, DOMAIN
from .files_core import ImportCodes, resolve_export, stale_exports

_LOGGER = logging.getLogger(__name__)

DOWNLOAD_PATH = "/api/librecoach/download/{filename}"
IMPORT_PATH = "/api/librecoach/import"

LINK_LIFETIME = timedelta(hours=1)
EXPORT_MAX_AGE = 24 * 60 * 60
CLEANUP_INTERVAL = timedelta(hours=1)
MAX_IMPORT_BYTES = 5 * 1024 * 1024

# The stock community Node-RED add-on serves http-in nodes under /endpoint.
NODERED_IMPORT_URL = "http://a0d7b954-nodered:1880/endpoint/librecoach/import"
NODERED_TIMEOUT = 60

SERVICE_NOTIFY_LINK = "notify_link"
URL_PLACEHOLDER = "{url}"

NOTIFY_LINK_SCHEMA = vol.Schema(
    {
        vol.Required("title"): cv.string,
        vol.Required("message"): cv.string,
        vol.Required("notification_id"): cv.string,
        vol.Required("kind"): vol.In(["download", "import"]),
        vol.Optional("filename"): cv.string,
    }
)


def export_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path("librecoach", "exports"))


async def async_setup_files(hass: HomeAssistant) -> None:
    """Register the views, the notify_link service, and export cleanup."""
    directory = export_dir(hass)
    await hass.async_add_executor_job(
        lambda: directory.mkdir(parents=True, exist_ok=True)
    )

    codes = ImportCodes()
    hass.http.register_view(DownloadView(directory))
    hass.http.register_view(ImportPageView(codes))
    hass.http.register_view(ImportSubmitView(codes))

    async def _notify_link(call: ServiceCall) -> None:
        await _async_notify_link(hass, call.data)

    hass.services.async_register(
        DOMAIN, SERVICE_NOTIFY_LINK, _notify_link, schema=NOTIFY_LINK_SCHEMA
    )

    async def _cleanup(_now=None) -> None:
        await hass.async_add_executor_job(_delete_stale_exports, directory)

    await _cleanup()
    async_track_time_interval(hass, _cleanup, CLEANUP_INTERVAL)


def _delete_stale_exports(directory: Path) -> None:
    for path in stale_exports(directory, time.time(), EXPORT_MAX_AGE):
        try:
            path.unlink()
        except OSError as exc:
            _LOGGER.warning("Could not delete old export %s: %s", path.name, exc)


async def _async_notify_link(hass: HomeAssistant, data: dict) -> None:
    """Post a persistent notification whose `{url}` is a freshly signed link."""
    if data["kind"] == "download":
        filename = data.get("filename")
        resolved = await hass.async_add_executor_job(
            resolve_export, export_dir(hass), filename
        )
        if resolved is None:
            _LOGGER.error("notify_link refused export filename %r", filename)
            return
        path = DOWNLOAD_PATH.format(filename=filename)
    else:
        path = IMPORT_PATH

    # The content user signs, so the link does not depend on which caller's
    # request context the service runs in.
    url = async_sign_path(hass, path, LINK_LIFETIME, use_content_user=True)
    message = data["message"].replace(URL_PLACEHOLDER, html.escape(url, quote=True))
    persistent_notification.async_create(
        hass, message, title=data["title"], notification_id=data["notification_id"]
    )


class DownloadView(HomeAssistantView):
    """Serve one export file as a download."""

    url = DOWNLOAD_PATH
    name = "api:librecoach:download"
    requires_auth = False  # checked in get(); see the module docstring

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        if not request[KEY_AUTHENTICATED]:
            return _expired_link("Export it again from the LibreCoach dashboard.")
        hass = request.app[KEY_HASS]
        path = await hass.async_add_executor_job(
            _existing_export, self._directory, filename
        )
        if path is None:
            return web.Response(
                status=404,
                text="This LibreCoach export is no longer available. Export it again.",
            )
        return web.FileResponse(
            path,
            headers={
                "Content-Disposition": f'attachment; filename="{path.name}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )


class ImportPageView(HomeAssistantView):
    """Serve the import page with a fresh single-use import code."""

    url = IMPORT_PATH
    name = "api:librecoach:import"
    requires_auth = False  # checked in get(); see the module docstring

    def __init__(self, codes: ImportCodes) -> None:
        self._codes = codes

    async def get(self, request: web.Request) -> web.Response:
        if not request[KEY_AUTHENTICATED]:
            return _expired_link("Open the import page again from the LibreCoach dashboard.")
        code = self._codes.mint(time.monotonic())
        nonce = secrets.token_urlsafe(16)
        return web.Response(
            text=import_page.render(code, nonce),
            content_type="text/html",
            headers={
                "Content-Security-Policy": import_page.content_security_policy(nonce),
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )


class ImportSubmitView(HomeAssistantView):
    """Accept an import upload that carries a live code; forward it to Node-RED."""

    url = import_page.SUBMIT_URL
    name = "api:librecoach:import:submit"
    # A signed link authorizes GET only; the single-use code authorizes this.
    requires_auth = False

    def __init__(self, codes: ImportCodes) -> None:
        self._codes = codes

    async def post(self, request: web.Request) -> web.Response:
        hass = request.app[KEY_HASS]
        code = request.headers.get(import_page.CODE_HEADER)
        expiry = self._codes.take(code, time.monotonic())
        if expiry is None:
            return _error(
                401, "This import page has expired. Open the import link again."
            )

        ok = False
        try:
            if request.content_length is None or request.content_length > MAX_IMPORT_BYTES:
                return _error(413, "The import file is too large.")
            body = await request.read()
            if len(body) > MAX_IMPORT_BYTES:
                return _error(413, "The import file is too large.")
            try:
                parsed = json.loads(body)
            except ValueError:
                return _error(400, "Invalid request: expected a JSON object.")
            if not isinstance(parsed, dict):
                return _error(400, "Invalid request: expected a JSON object.")

            status, reply = await _forward_to_nodered(hass, body)
            ok = 200 <= status < 300
            return web.json_response(reply, status=status)
        finally:
            if not ok:
                self._codes.restore(code, expiry, time.monotonic())


async def _forward_to_nodered(hass: HomeAssistant, body: bytes) -> tuple[int, dict]:
    creds = await hass.async_add_executor_job(_read_nodered_credentials)
    if creds is None:
        return 503, {
            "error": "LibreCoach is not set up for import yet. Restart the LibreCoach app."
        }

    session = async_get_clientsession(hass)
    try:
        async with session.post(
            NODERED_IMPORT_URL,
            data=body,
            headers={"Content-Type": "application/json"},
            auth=aiohttp.BasicAuth(*creds),
            timeout=aiohttp.ClientTimeout(total=NODERED_TIMEOUT),
        ) as resp:
            try:
                reply = await resp.json(content_type=None)
            except ValueError:
                reply = None
            if not isinstance(reply, dict):
                reply = {"error": f"Node-RED returned an unexpected reply ({resp.status})."}
            return resp.status, reply
    except (aiohttp.ClientError, TimeoutError) as exc:
        _LOGGER.error("Import could not reach Node-RED: %s", exc)
        return 502, {"error": "Could not reach Node-RED. Is the Node-RED app running?"}


def _read_nodered_credentials() -> tuple[str, str] | None:
    """Read the Node-RED http_node login the add-on writes to CONFIG_PATH."""
    try:
        conf = json.loads(Path(CONFIG_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    user = conf.get("nodered_http_user")
    password = conf.get("nodered_http_password")
    if not isinstance(user, str) or not isinstance(password, str) or not user or not password:
        return None
    return user, password


def _existing_export(directory: Path, filename: str) -> Path | None:
    path = resolve_export(directory, filename)
    return path if path is not None and path.is_file() else None


def _expired_link(advice: str) -> web.Response:
    return web.Response(
        status=401,
        text=f"This LibreCoach link has expired or is not valid. {advice}",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def _error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)
