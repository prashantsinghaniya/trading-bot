"""
validators.py
-------------
Pure-validation layer – no network calls, no side effects.
All validators raise ValueError with a user-friendly message on failure.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Optional

# ── Constants ────────────────────────────────────────────────────────────────
VALID_SIDES = {"BUY", "SELL"}
VALID_ORDER_TYPES = {"MARKET", "LIMIT", "STOP_MARKET", "STOP", "TAKE_PROFIT", "TAKE_PROFIT_MARKET"}
MIN_QUANTITY = Decimal("0.001")


# ── Helpers ──────────────────────────────────────────────────────────────────
def _to_decimal(value: str, field: str) -> Decimal:
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"'{field}' must be a valid number, got: {value!r}")
    if d <= 0:
        raise ValueError(f"'{field}' must be greater than 0, got: {d}")
    return d


# ── Public validators ─────────────────────────────────────────────────────────
def validate_symbol(symbol: str) -> str:
    symbol = symbol.strip().upper()
    if not symbol:
        raise ValueError("'symbol' cannot be empty.")
    if not symbol.isalnum():
        raise ValueError(f"'symbol' must be alphanumeric, got: {symbol!r}")
    if len(symbol) < 3 or len(symbol) > 20:
        raise ValueError(f"'symbol' length must be between 3 and 20, got: {symbol!r}")
    return symbol


def validate_side(side: str) -> str:
    side = side.strip().upper()
    if side not in VALID_SIDES:
        raise ValueError(
            f"'side' must be one of {sorted(VALID_SIDES)}, got: {side!r}"
        )
    return side


def validate_order_type(order_type: str) -> str:
    order_type = order_type.strip().upper()
    if order_type not in VALID_ORDER_TYPES:
        raise ValueError(
            f"'order_type' must be one of {sorted(VALID_ORDER_TYPES)}, got: {order_type!r}"
        )
    return order_type


def validate_quantity(quantity: str) -> Decimal:
    qty = _to_decimal(quantity, "quantity")
    if qty < MIN_QUANTITY:
        raise ValueError(f"'quantity' must be >= {MIN_QUANTITY}, got: {qty}")
    return qty


def validate_price(price: Optional[str], order_type: str) -> Optional[Decimal]:
    """
    Price is required for LIMIT / STOP orders.
    For MARKET orders it is ignored (with a warning).
    """
    order_type = order_type.upper()
    price_required = order_type in {"LIMIT", "STOP", "TAKE_PROFIT"}

    if price is None or str(price).strip() == "":
        if price_required:
            raise ValueError(f"'price' is required for order_type={order_type!r}.")
        return None

    return _to_decimal(str(price), "price")


def validate_stop_price(stop_price: Optional[str], order_type: str) -> Optional[Decimal]:
    """stop_price is required for STOP_MARKET / STOP / TAKE_PROFIT_MARKET."""
    order_type = order_type.upper()
    required = order_type in {"STOP_MARKET", "STOP", "TAKE_PROFIT_MARKET", "TAKE_PROFIT"}

    if stop_price is None or str(stop_price).strip() == "":
        if required:
            raise ValueError(f"'stop_price' is required for order_type={order_type!r}.")
        return None

    return _to_decimal(str(stop_price), "stop_price")


def validate_all(
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: Optional[str] = None,
    stop_price: Optional[str] = None,
) -> dict:
    """
    Run all validations and return a clean, normalised parameter dict.
    Raises ValueError with a descriptive message on the first failure.
    """
    clean: dict = {}
    clean["symbol"]      = validate_symbol(symbol)
    clean["side"]        = validate_side(side)
    clean["order_type"]  = validate_order_type(order_type)
    clean["quantity"]    = validate_quantity(quantity)
    clean["price"]       = validate_price(price, clean["order_type"])
    clean["stop_price"]  = validate_stop_price(stop_price, clean["order_type"])
    return clean
