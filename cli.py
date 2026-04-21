#!/usr/bin/env python3
"""
cli.py
------
CLI entry point for the Binance Futures Testnet trading bot.

Usage examples
--------------
# Market BUY
python cli.py place --symbol BTCUSDT --side BUY --type MARKET --qty 0.01

# Limit SELL
python cli.py place --symbol ETHUSDT --side SELL --type LIMIT --qty 0.1 --price 3200

# Stop-Market BUY (bonus order type)
python cli.py place --symbol BTCUSDT --side BUY --type STOP_MARKET --qty 0.01 --stop-price 62000

# Check open orders
python cli.py orders --symbol BTCUSDT

# Check account balances
python cli.py account

# Interactive mode (guided prompts)
python cli.py interactive
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Optional

from bot.client import BinanceFuturesClient, BinanceNetworkError
from bot.logging_config import setup_logging
from bot.orders import place_order

# ── Colour helpers ────────────────────────────────────────────────────────────
_G  = "\033[92m"   # bright green
_R  = "\033[91m"   # bright red
_Y  = "\033[93m"   # yellow
_C  = "\033[96m"   # cyan
_B  = "\033[1m"    # bold
_DIM = "\033[2m"   # dim
_RST = "\033[0m"   # reset


def _c(colour: str, text: str) -> str:
    return f"{colour}{text}{_RST}"


def _banner() -> None:
    print(
        f"""
{_c(_C, _c(_B, '╔══════════════════════════════════════════════╗'))}
{_c(_C, _c(_B, '║      Binance Futures Testnet Trading Bot     ║'))}
{_c(_C, _c(_B, '╚══════════════════════════════════════════════╝'))}
{_c(_DIM, 'Base URL: https://testnet.binancefuture.com')}
"""
    )


# ── Credential loader ─────────────────────────────────────────────────────────
def _load_credentials(
    api_key: Optional[str], api_secret: Optional[str]
) -> tuple[str, str]:
    """
    Precedence: CLI args → environment variables → prompt (interactive).
    """
    key    = api_key    or os.environ.get("BINANCE_TESTNET_API_KEY", "")
    secret = api_secret or os.environ.get("BINANCE_TESTNET_API_SECRET", "")

    if not key:
        key = input(
            _c(_Y, "  Enter your Binance Testnet API Key    : ")
        ).strip()
    if not secret:
        secret = input(
            _c(_Y, "  Enter your Binance Testnet API Secret : ")
        ).strip()

    if not key or not secret:
        print(_c(_R, "\n  ✗  API credentials cannot be empty. Exiting.\n"))
        sys.exit(1)

    return key, secret


# ── Subcommand: place ─────────────────────────────────────────────────────────
def cmd_place(args: argparse.Namespace, client: BinanceFuturesClient) -> None:
    logger = logging.getLogger("trading_bot.cli")

    # Print request summary before sending
    print(f"\n{_c(_B, '  Order Request Summary')}")
    print(f"  {'Symbol':<14}: {_c(_C, args.symbol.upper())}")
    print(f"  {'Side':<14}: {_c(_G if args.side.upper()=='BUY' else _R, args.side.upper())}")
    print(f"  {'Type':<14}: {args.type.upper()}")
    print(f"  {'Quantity':<14}: {args.qty}")
    if args.price:
        print(f"  {'Price':<14}: {args.price}")
    if args.stop_price:
        print(f"  {'Stop Price':<14}: {args.stop_price}")
    print()

    result = place_order(
        client=client,
        symbol=args.symbol,
        side=args.side,
        order_type=args.type,
        quantity=str(args.qty),
        price=str(args.price) if args.price else None,
        stop_price=str(args.stop_price) if args.stop_price else None,
    )

    print(result.format_summary())

    if result.success:
        print(_c(_G, "\n  ✔  Order submitted successfully.\n"))
    else:
        print(_c(_R, "\n  ✗  Order failed. Check logs for details.\n"))
        logger.error('"CLI order failed: %s"', result.error_message)
        sys.exit(1)


# ── Subcommand: orders ────────────────────────────────────────────────────────
def cmd_orders(args: argparse.Namespace, client: BinanceFuturesClient) -> None:
    try:
        orders = client.get_open_orders(symbol=args.symbol)
    except Exception as exc:
        print(_c(_R, f"\n  ✗  Failed to fetch orders: {exc}\n"))
        sys.exit(1)

    if not orders:
        print(_c(_Y, f"\n  No open orders{' for ' + args.symbol if args.symbol else ''}.\n"))
        return

    print(f"\n{_c(_B, f'  Open Orders ({len(orders)} found)')}\n")
    for o in orders:
        side_colour = _G if o.get("side") == "BUY" else _R
        print(
            f"  {o.get('orderId')} │ "
            f"{_c(side_colour, o.get('side', '?'))} │ "
            f"{o.get('symbol')} │ "
            f"{o.get('type')} │ "
            f"qty={o.get('origQty')} │ "
            f"price={o.get('price')} │ "
            f"status={o.get('status')}"
        )
    print()


# ── Subcommand: account ───────────────────────────────────────────────────────
def cmd_account(args: argparse.Namespace, client: BinanceFuturesClient) -> None:
    try:
        account = client.get_account()
    except Exception as exc:
        print(_c(_R, f"\n  ✗  Failed to fetch account: {exc}\n"))
        sys.exit(1)

    assets = [
        a for a in account.get("assets", [])
        if float(a.get("walletBalance", 0)) > 0
    ]
    print(f"\n{_c(_B, '  Account Balances (non-zero)')}\n")
    for a in assets:
        print(
            f"  {a['asset']:<8} │ "
            f"Wallet: {float(a['walletBalance']):.4f}  │ "
            f"Available: {float(a['availableBalance']):.4f}  │ "
            f"Unrealised PnL: {float(a.get('unrealizedProfit', 0)):.4f}"
        )
    if not assets:
        print(_c(_Y, "  No funded assets found.\n"))
    print()


# ── Subcommand: interactive ───────────────────────────────────────────────────
def cmd_interactive(args: argparse.Namespace, client: BinanceFuturesClient) -> None:
    """Guided, prompt-driven order entry with real-time validation feedback."""

    ORDER_TYPES = ["MARKET", "LIMIT", "STOP_MARKET", "STOP", "TAKE_PROFIT", "TAKE_PROFIT_MARKET"]
    NEEDS_PRICE = {"LIMIT", "STOP", "TAKE_PROFIT"}
    NEEDS_STOP  = {"STOP_MARKET", "STOP", "TAKE_PROFIT_MARKET", "TAKE_PROFIT"}

    print(f"\n{_c(_B, '  Interactive Order Entry')}")
    print(_c(_DIM, "  (Press Ctrl+C to exit at any time)\n"))

    def _prompt(label: str, choices: Optional[list] = None, default: str = "") -> str:
        hint = ""
        if choices:
            hint = f" [{'/'.join(choices)}]"
        if default:
            hint += f" (default: {default})"
        while True:
            raw = input(f"  {label}{hint}: ").strip()
            if not raw and default:
                return default
            if choices and raw.upper() not in [c.upper() for c in choices]:
                print(_c(_R, f"    ✗  Must be one of: {', '.join(choices)}"))
                continue
            if not raw:
                print(_c(_R, "    ✗  This field is required."))
                continue
            return raw.upper() if choices else raw

    try:
        symbol     = _prompt("Symbol (e.g. BTCUSDT)", default="BTCUSDT").upper()
        side       = _prompt("Side", choices=["BUY", "SELL"])
        order_type = _prompt("Order Type", choices=ORDER_TYPES)
        qty        = _prompt("Quantity")

        price = None
        if order_type in NEEDS_PRICE:
            price = _prompt("Limit Price")

        stop_price = None
        if order_type in NEEDS_STOP:
            stop_price = _prompt("Stop Price")

    except KeyboardInterrupt:
        print(_c(_Y, "\n\n  Cancelled by user.\n"))
        return

    # Synthesise fake args namespace and delegate to cmd_place
    class FakeArgs:
        pass

    fake_args = FakeArgs()
    fake_args.symbol     = symbol
    fake_args.side       = side
    fake_args.type       = order_type
    fake_args.qty        = qty
    fake_args.price      = price
    fake_args.stop_price = stop_price

    cmd_place(fake_args, client)


# ── Subcommand: ping ──────────────────────────────────────────────────────────
def cmd_ping(args: argparse.Namespace, client: BinanceFuturesClient) -> None:
    ok = client.ping()
    if ok:
        print(_c(_G, "\n  ✔  Testnet API is reachable.\n"))
    else:
        print(_c(_R, "\n  ✗  Testnet API is NOT reachable. Check your network.\n"))
        sys.exit(1)


# ── Argument parser ───────────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python cli.py",
        description="Binance Futures Testnet Trading Bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python cli.py place --symbol BTCUSDT --side BUY  --type MARKET     --qty 0.01
  python cli.py place --symbol ETHUSDT --side SELL --type LIMIT       --qty 0.1 --price 3200
  python cli.py place --symbol BTCUSDT --side BUY  --type STOP_MARKET --qty 0.01 --stop-price 62000
  python cli.py orders   --symbol BTCUSDT
  python cli.py account
  python cli.py interactive
  python cli.py ping
        """,
    )

    # Global options
    parser.add_argument("--api-key",    default=None, help="Binance Testnet API key (or set BINANCE_TESTNET_API_KEY env var)")
    parser.add_argument("--api-secret", default=None, help="Binance Testnet API secret (or set BINANCE_TESTNET_API_SECRET env var)")
    parser.add_argument("--log-level",  default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"], help="Logging verbosity (default: INFO)")

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.required = True

    # ── place ──────────────────────────────────────────────────────────────
    place_p = subparsers.add_parser("place", help="Place a new order")
    place_p.add_argument("--symbol",     required=True,  help="Trading pair (e.g. BTCUSDT)")
    place_p.add_argument("--side",       required=True,  choices=["BUY", "SELL"], type=str.upper, help="Order side")
    place_p.add_argument("--type",       required=True,
                         choices=["MARKET", "LIMIT", "STOP_MARKET", "STOP", "TAKE_PROFIT", "TAKE_PROFIT_MARKET"],
                         type=str.upper, help="Order type")
    place_p.add_argument("--qty",        required=True,  type=str, help="Order quantity")
    place_p.add_argument("--price",      default=None,   type=str, help="Limit price (required for LIMIT / STOP / TAKE_PROFIT)")
    place_p.add_argument("--stop-price", default=None,   type=str, dest="stop_price",
                         help="Stop trigger price (required for STOP_MARKET / STOP / TAKE_PROFIT_MARKET / TAKE_PROFIT)")
    place_p.set_defaults(func=cmd_place)

    # ── orders ─────────────────────────────────────────────────────────────
    orders_p = subparsers.add_parser("orders", help="List open orders")
    orders_p.add_argument("--symbol", default=None, help="Filter by symbol")
    orders_p.set_defaults(func=cmd_orders)

    # ── account ────────────────────────────────────────────────────────────
    account_p = subparsers.add_parser("account", help="Show account balances")
    account_p.set_defaults(func=cmd_account)

    # ── interactive ────────────────────────────────────────────────────────
    int_p = subparsers.add_parser("interactive", help="Guided interactive order entry")
    int_p.set_defaults(func=cmd_interactive)

    # ── ping ───────────────────────────────────────────────────────────────
    ping_p = subparsers.add_parser("ping", help="Check API connectivity")
    ping_p.set_defaults(func=cmd_ping)

    return parser


# ── Entry point ───────────────────────────────────────────────────────────────
def main() -> None:
    parser = build_parser()
    args   = parser.parse_args()

    setup_logging(level=args.log_level)

    _banner()

    api_key, api_secret = _load_credentials(args.api_key, args.api_secret)

    try:
        client = BinanceFuturesClient(api_key=api_key, api_secret=api_secret)
    except Exception as exc:
        print(_c(_R, f"\n  ✗  Failed to initialise client: {exc}\n"))
        sys.exit(1)

    args.func(args, client)


if __name__ == "__main__":
    main()
