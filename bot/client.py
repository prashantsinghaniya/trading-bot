"""
client.py
---------
Low-level Binance Futures Testnet REST client.

Responsibilities
  • Build and sign every request (HMAC-SHA256)
  • Send HTTP requests with retry / back-off
  • Log the full request → response cycle at DEBUG level
  • Raise specific, typed exceptions so the upper layers stay clean
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.parse
from typing import Any, Dict, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .logging_config import setup_logging

# ── Module-level logger ───────────────────────────────────────────────────────
logger = logging.getLogger("trading_bot.client")

# ── Public constants ──────────────────────────────────────────────────────────
TESTNET_BASE_URL = "https://testnet.binancefuture.com"
API_VERSION = "/fapi/v1"
RECV_WINDOW = 5_000   # ms


# ── Typed exceptions ──────────────────────────────────────────────────────────
class BinanceClientError(Exception):
    """Base exception for all client-layer errors."""


class BinanceAPIError(BinanceClientError):
    """Raised when Binance returns a non-2xx response or an error payload."""

    def __init__(self, code: int, message: str, http_status: int = 0):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"[HTTP {http_status}] Binance error {code}: {message}")


class BinanceNetworkError(BinanceClientError):
    """Raised on connection / timeout issues."""


# ── Retry strategy ────────────────────────────────────────────────────────────
def _build_session() -> requests.Session:
    retry = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST", "DELETE"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


# ── Client ────────────────────────────────────────────────────────────────────
class BinanceFuturesClient:
    """
    Thin wrapper around the Binance Futures REST API.

    Parameters
    ----------
    api_key : str
        Your Binance Futures Testnet API key.
    api_secret : str
        Your Binance Futures Testnet API secret.
    base_url : str
        Defaults to the Testnet base URL.
    timeout : int
        HTTP request timeout in seconds.
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        base_url: str = TESTNET_BASE_URL,
        timeout: int = 10,
    ) -> None:
        if not api_key or not api_secret:
            raise BinanceClientError("api_key and api_secret must not be empty.")

        self._api_key = api_key
        self._api_secret = api_secret
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = _build_session()
        self._session.headers.update(
            {
                "X-MBX-APIKEY": self._api_key,
                "Content-Type": "application/x-www-form-urlencoded",
            }
        )
        logger.debug('"Binance Futures client initialised (base=%s)"', self._base_url)

    # ── Signature helpers ─────────────────────────────────────────────────────
    def _sign(self, params: Dict[str, Any]) -> str:
        query = urllib.parse.urlencode(params)
        return hmac.new(
            self._api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _add_signature(self, params: Dict[str, Any]) -> Dict[str, Any]:
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = RECV_WINDOW
        params["signature"] = self._sign(params)
        return params

    # ── HTTP helpers ──────────────────────────────────────────────────────────
    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        signed: bool = True,
    ) -> Dict[str, Any]:
        url = f"{self._base_url}{API_VERSION}{endpoint}"
        params = params or {}
        if signed:
            params = self._add_signature(params)

        # Scrub secrets before logging
        safe_params = {k: v for k, v in params.items() if k != "signature"}
        logger.debug(
            '"REQUEST %s %s params=%s"',
            method.upper(), endpoint, json.dumps(safe_params),
        )

        try:
            if method.upper() == "GET":
                response = self._session.get(url, params=params, timeout=self._timeout)
            elif method.upper() == "POST":
                response = self._session.post(url, data=params, timeout=self._timeout)
            elif method.upper() == "DELETE":
                response = self._session.delete(url, params=params, timeout=self._timeout)
            else:
                raise BinanceClientError(f"Unsupported HTTP method: {method}")
        except requests.exceptions.Timeout as exc:
            logger.error('"Request timed out: %s"', str(exc))
            raise BinanceNetworkError(f"Request timed out: {exc}") from exc
        except requests.exceptions.ConnectionError as exc:
            logger.error('"Connection error: %s"', str(exc))
            raise BinanceNetworkError(f"Connection error: {exc}") from exc
        except requests.exceptions.RequestException as exc:
            logger.error('"Unexpected network error: %s"', str(exc))
            raise BinanceNetworkError(f"Network error: {exc}") from exc

        logger.debug(
            '"RESPONSE %s %s status=%d body=%s"',
            method.upper(), endpoint, response.status_code,
            response.text[:500],   # truncate large bodies in log
        )

        return self._handle_response(response)

    @staticmethod
    def _handle_response(response: requests.Response) -> Dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            raise BinanceAPIError(
                code=-1,
                message=f"Non-JSON response: {response.text[:200]}",
                http_status=response.status_code,
            )

        if isinstance(data, dict) and "code" in data and data["code"] != 200:
            raise BinanceAPIError(
                code=data.get("code", -1),
                message=data.get("msg", "Unknown error"),
                http_status=response.status_code,
            )

        if not response.ok:
            raise BinanceAPIError(
                code=response.status_code,
                message=response.text[:200],
                http_status=response.status_code,
            )

        return data

    # ── Public API methods ────────────────────────────────────────────────────
    def get_server_time(self) -> int:
        """Returns the Binance server time in milliseconds."""
        data = self._request("GET", "/time", signed=False)
        return data["serverTime"]

    def get_exchange_info(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Fetch exchange info (all symbols or a specific one)."""
        params = {}
        if symbol:
            params["symbol"] = symbol
        return self._request("GET", "/exchangeInfo", params=params, signed=False)

    def get_account(self) -> Dict[str, Any]:
        """Fetch account information (balances, positions)."""
        return self._request("GET", "/account")

    def place_order(self, **order_params) -> Dict[str, Any]:
        """
        Place a new order on Binance Futures.

        All validated order_params are forwarded as-is to the API.
        """
        return self._request("POST", "/order", params=dict(order_params))

    def cancel_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """Cancel an open order by ID."""
        return self._request(
            "DELETE", "/order", params={"symbol": symbol, "orderId": order_id}
        )

    def get_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """Fetch the status of an existing order."""
        return self._request(
            "GET", "/order", params={"symbol": symbol, "orderId": order_id}
        )

    def get_open_orders(self, symbol: Optional[str] = None) -> list:
        """List all open orders, optionally filtered by symbol."""
        params = {}
        if symbol:
            params["symbol"] = symbol
        return self._request("GET", "/openOrders", params=params)

    def ping(self) -> bool:
        """Returns True if the API endpoint is reachable."""
        try:
            self._request("GET", "/ping", signed=False)
            return True
        except (BinanceAPIError, BinanceNetworkError):
            return False
