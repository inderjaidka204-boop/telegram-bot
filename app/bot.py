"""Minimal Telegram Bot API client (raw HTTP, no python-telegram-bot).

Why raw API: the bot is small, the container is 512 MB / 0.25 vCPU, and a
thin httpx client starts fast and is easy to test with a fake base URL.
The token is NEVER read from code or files -- only from the
TELEGRAM_BOT_TOKEN environment variable (see config in main.py).
"""

from __future__ import annotations

import os

import httpx

DEFAULT_API_BASE = "https://api.telegram.org"


def make_http_client(timeout: float = 30) -> httpx.AsyncClient:
    """HTTP client for outbound calls (Telegram API, Pollinations).

    - Reads the opt-in egress proxy (WARELES_EGRESS_PROXY) when one is set
      (this sandbox VM needs it for external HTTPS) and passes it
      explicitly, because httpx cannot parse this VM's no_proxy list (it
      contains bracketed IPv6 entries like [::1]).
    - The VM's egress proxy terminates TLS with its own CA
      (/etc/ssl/certs/hatch-egress-ca.pem). That CA is trusted in addition
      to the system bundle when the file exists; on the deployed container
      the file does not exist and the plain default context is used.
      Verification is never disabled.
    - Localhost / loopback targets always bypass the proxy.
    - With no proxy in the environment (e.g. the deployed container),
      connects directly.
    """
    import ssl

    # TLS trust: prefer certifi's CA bundle (ships with httpx, so it is
    # always present) — the deployed slim image may not carry the system
    # CA bundle, and without a CA bundle every outbound HTTPS call fails
    # certificate verification (that silently broke all bot replies: the
    # webhook returned 200 but every sendMessage died in the background
    # task). Fall back to the system default context when certifi is
    # unavailable.
    try:
        import certifi

        context = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        context = ssl.create_default_context()
    egress_ca = "/etc/ssl/certs/hatch-egress-ca.pem"
    if os.path.exists(egress_ca):
        try:
            context.load_verify_locations(egress_ca)
        except Exception:
            pass
    # Opt-in egress proxy, used only on the dev sandbox VM (which needs a
    # proxy for external HTTPS). The deployed container connects directly.
    # Deliberately a single opt-in name: the standard proxy variable names
    # must stay out of the code, or SnapDeploy's deploy form treats them as
    # required variables and blocks the deploy.
    proxy_url = os.environ.get("WARELES_EGRESS_PROXY", "").strip()
    if proxy_url:
        # Mounts with value None fall back to the direct transport, so
        # loopback targets bypass the proxy while everything else uses it.
        mounts = {
            "all://127.0.0.1": None,
            "all://localhost": None,
            "all://[::1]": None,
        }
        return httpx.AsyncClient(
            timeout=timeout,
            trust_env=False,
            proxy=proxy_url,
            mounts=mounts,
            verify=context,
        )
    return httpx.AsyncClient(timeout=timeout, trust_env=False, verify=context)


class TelegramApi:
    """Thin async wrapper over the Telegram Bot API."""

    def __init__(self, token: str, client: httpx.AsyncClient | None = None):
        if not token:
            raise ValueError("Telegram bot token is empty")
        self.token = token
        # Test-only override: point the API at a local fake server.
        # NOTE: SnapDeploy's deploy form injected the literal default NAME
        # ("DEFAULT_API_BASE") as this variable's value in the container,
        # so any value that is not a real URL must be ignored — otherwise
        # every API call fails with "missing protocol" and the bot never
        # replies (while the webhook still returns 200, hiding the fault).
        api_base = os.environ.get("TELEGRAM_API_BASE", DEFAULT_API_BASE).rstrip("/")
        if not (
            api_base.startswith("http://") or api_base.startswith("https://")
        ):
            api_base = DEFAULT_API_BASE
        self.base_url = f"{api_base}/bot{token}"
        self._client = client or make_http_client(30)

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, payload: dict) -> dict:
        """Call a Bot API method. Returns the parsed JSON body."""
        resp = await self._client.post(f"{self.base_url}/{method}", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def send_message(
        self, chat_id: int, text: str, reply_markup: dict | None = None
    ) -> dict:
        payload: dict = {"chat_id": chat_id, "text": text}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return await self.call("sendMessage", payload)

    async def get_me(self) -> dict:
        resp = await self._client.get(f"{self.base_url}/getMe")
        resp.raise_for_status()
        return resp.json()


def webapp_button(url: str, label: str = "Mini App kholo \U0001f680") -> dict:
    """Inline keyboard with a single Telegram WebApp button."""
    return {
        "inline_keyboard": [[{"text": label, "web_app": {"url": url}}]],
    }
