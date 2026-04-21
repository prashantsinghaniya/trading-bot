"""
orders.py
---------
High-level order management layer.

This module sits between the CLI and the raw Binance client.
It:
  • Builds the correct parameter dict for each order type
  • Calls the client
  • Formats and returns a structured OrderResult
  • Logs at INFO level (human-readable) and DEBUG level (full detail)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, Optional

from .client import BinanceFuturesClient, BinanceAPIError, BinanceNetworkError
from .validators import validate_all

logger = logging.getLogger("trading_bot.orders")


# ── Result container ──────────────────────────────────────────────────────────
@dataclass
class OrderResult:
    success: bool
    order_id: Optional[int] = None
    symbol: Optional[str] = None
    side: Optional[str] = None
    order_type: Optional[str] = None
    status: Optional[str] = None
    orig_qty: Optional[str] = None
    executed_qty: Optional[str] = None
    avg_price: Optional[str] = None
    price: Optional[str] = None
    stop_price: Optional[str] = None
    client_order_id: Optional[str] = None
    raw_response: Dict[str, Any] = field(default_factory=dict)
    error_message: Optional[str] = None

    # ── Pretty formatting ─────────────────────────────────────────────────────
    def format_summary(self) -> str:
        if not self.success:
            return (
                f"\n{'─'*55}\n"
                f"  ✗  ORDER FAILED\n"
                f"  Error : {self.error_message}\n"
                f"{'─'*55}"
            )

        lines = [
            "",
            "─" * 55,
            "  ✔  ORDER PLACED SUCCESSFULLY",
            "─" * 55,
            f"  Order ID        : {self.order_id}",
            f"  Client Order ID : {self.client_order_id}",
            f"  Symbol          : {self.symbol}",
            f"  Side            : {self.side}",
            f"  Type            : {self.order_type}",
            f"  Status          : {self.status}",
            f"  Original Qty    : {self.orig_qty}",
            f"  Executed Qty    : {self.executed_qty}",
        ]
        if self.avg_price and float(self.avg_price or 0) > 0:
            lines.append(f"  Avg Fill Price  : {self.avg_price}")
        if self.price and float(self.price or 0) > 0:
            lines.append(f"  Limit Price     : {self.price}")
        if self.stop_price and float(self.stop_price or 0) > 0:
            lines.append(f"  Stop Price      : {self.stop_price}")
        lines.append("─" * 55)
        return "\n".join(lines)


# ── Builder helpers ───────────────────────────────────────────────────────────
def _build_params(validated: dict) -> Dict[str, Any]:
    """
    Convert a validated dict into the exact parameter payload Binance expects.
    Handles MARKET, LIMIT, STOP_MARKET, STOP, TAKE_PROFIT, TAKE_PROFIT_MARKET.
    """
    order_type = validated["order_type"]
    params: Dict[str, Any] = {
        "symbol":    validated["symbol"],
        "side":      validated["side"],
        "type":      order_type,
        "quantity":  f"{validated['quantity']:.8f}".rstrip("0").rstrip("."),
    }

    if order_type == "LIMIT":
        params["price"]       = f"{validated['price']:.8f}".rstrip("0").rstrip(".")
        params["timeInForce"] = "GTC"   # Good Till Cancelled

    elif order_type in {"STOP_MARKET", "TAKE_PROFIT_MARKET"}:
        params["stopPrice"] = f"{validated['stop_price']:.8f}".rstrip("0").rstrip(".")

    elif order_type in {"STOP", "TAKE_PROFIT"}:
        params["price"]     = f"{validated['price']:.8f}".rstrip("0").rstrip(".")
        params["stopPrice"] = f"{validated['stop_price']:.8f}".rstrip("0").rstrip(".")
        params["timeInForce"] = "GTC"

    return params


def _parse_response(response: Dict[str, Any]) -> OrderResult:
    return OrderResult(
        success=True,
        order_id=response.get("orderId"),
        symbol=response.get("symbol"),
        side=response.get("side"),
        order_type=response.get("type"),
        status=response.get("status"),
        orig_qty=response.get("origQty"),
        executed_qty=response.get("executedQty"),
        avg_price=response.get("avgPrice"),
        price=response.get("price"),
        stop_price=response.get("stopPrice"),
        client_order_id=response.get("clientOrderId"),
        raw_response=response,
    )


# ── Public interface ──────────────────────────────────────────────────────────
def place_order(
    client: BinanceFuturesClient,
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: Optional[str] = None,
    stop_price: Optional[str] = None,
) -> OrderResult:
    """
    Validate inputs, build the request, place the order, and return an
    OrderResult regardless of success or failure.
    """

    # ── 1. Validate ───────────────────────────────────────────────────────────
    try:
        validated = validate_all(
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            stop_price=stop_price,
        )
    except ValueError as exc:
        logger.error('"Validation error: %s"', str(exc))
        return OrderResult(success=False, error_message=f"Validation error – {exc}")

    # ── 2. Build params ───────────────────────────────────────────────────────
    params = _build_params(validated)

    # ── 3. Log request summary ────────────────────────────────────────────────
    logger.info(
        '"Placing %s %s order | symbol=%s qty=%s price=%s stop_price=%s"',
        validated["side"],
        validated["order_type"],
        validated["symbol"],
        validated["quantity"],
        validated.get("price"),
        validated.get("stop_price"),
    )

    # ── 4. Execute ────────────────────────────────────────────────────────────
    try:
        response = client.place_order(**params)
    except BinanceAPIError as exc:
        logger.error('"Binance API error [code=%d]: %s"', exc.code, exc.message)
        return OrderResult(
            success=False,
            error_message=f"Binance API error (code {exc.code}): {exc.message}",
        )
    except BinanceNetworkError as exc:
        logger.error('"Network error: %s"', str(exc))
        return OrderResult(success=False, error_message=f"Network error: {exc}")

    # ── 5. Parse and return ───────────────────────────────────────────────────
    result = _parse_response(response)
    logger.info(
        '"Order placed | id=%s status=%s executedQty=%s avgPrice=%s"',
        result.order_id,
        result.status,
        result.executed_qty,
        result.avg_price,
    )
    return result
