# Binance Futures Testnet Trading Bot

A clean, well-structured Python CLI trading bot for the Binance Futures Testnet (USDT-M).

---

## Features

| Feature | Detail |
|---|---|
| Order types | MARKET, LIMIT, STOP_MARKET *(bonus)*, STOP *(bonus)*, TAKE_PROFIT *(bonus)* |
| Sides | BUY / SELL |
| Validation | Full input validation with descriptive error messages before any API call |
| Logging | Structured JSON to `logs/trading_bot.log` + coloured console output |
| Error handling | Typed exceptions for API errors, network failures, and bad input |
| Interactive mode | Guided prompt-driven order entry *(bonus)* |

---

## Project Structure

```
trading_bot/
├── bot/
│   ├── __init__.py
│   ├── client.py          # Low-level signed REST client (HMAC-SHA256)
│   ├── orders.py          # Order placement logic + OrderResult dataclass
│   ├── validators.py      # Pure input validation (no network calls)
│   └── logging_config.py  # Rotating file + coloured console handler
├── cli.py                 # argparse CLI entry point
├── logs/
│   ├── market_order.log
│   ├── limit_order.log
│   └── stop_market_order.log
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Prerequisites

- Python 3.9 or higher
- A [Binance Futures Testnet](https://testnet.binancefuture.com) account

### 2. Get Testnet API Credentials

1. Visit https://testnet.binancefuture.com
2. Log in (GitHub OAuth is the quickest option)
3. Go to **API Key** tab → generate a new key pair
4. Copy your **API Key** and **Secret Key**

### 3. Install Dependencies

```bash
cd trading_bot
pip install -r requirements.txt
```

### 4. Set Credentials (recommended)

Export as environment variables so you don't have to type them each time:

```bash
# macOS / Linux
export BINANCE_TESTNET_API_KEY="your_api_key_here"
export BINANCE_TESTNET_API_SECRET="your_secret_here"

# Windows (PowerShell)
$env:BINANCE_TESTNET_API_KEY="your_api_key_here"
$env:BINANCE_TESTNET_API_SECRET="your_secret_here"
```

Alternatively, pass them inline with `--api-key` / `--api-secret` flags, or leave them unset and the bot will prompt you.

---

## How to Run

### Check API Connectivity

```bash
python cli.py ping
```

### Place a MARKET Order

```bash
# Buy 0.01 BTC at market price
python cli.py place --symbol BTCUSDT --side BUY --type MARKET --qty 0.01

# Sell 0.1 ETH at market price
python cli.py place --symbol ETHUSDT --side SELL --type MARKET --qty 0.1
```

### Place a LIMIT Order

```bash
# Buy 0.01 BTC with a GTC limit at $42,000
python cli.py place --symbol BTCUSDT --side BUY --type LIMIT --qty 0.01 --price 42000

# Sell 0.1 ETH with a GTC limit at $3,200
python cli.py place --symbol ETHUSDT --side SELL --type LIMIT --qty 0.1 --price 3200
```

### Place a STOP_MARKET Order *(Bonus)*

```bash
# Trigger a market BUY if price reaches $43,500
python cli.py place --symbol BTCUSDT --side BUY --type STOP_MARKET --qty 0.01 --stop-price 43500

# Stop-loss: trigger a market SELL if price drops to $40,000
python cli.py place --symbol BTCUSDT --side SELL --type STOP_MARKET --qty 0.01 --stop-price 40000
```

### Place a STOP (Stop-Limit) Order *(Bonus)*

```bash
# Trigger a limit SELL at $39,800 when price reaches $40,000
python cli.py place --symbol BTCUSDT --side SELL --type STOP --qty 0.01 \
    --stop-price 40000 --price 39800
```

### View Open Orders

```bash
# All open orders
python cli.py orders

# Filtered by symbol
python cli.py orders --symbol BTCUSDT
```

### View Account Balances

```bash
python cli.py account
```

### Interactive Mode *(Bonus)*

Guided, validated prompts — no flags needed:

```bash
python cli.py interactive
```

### Verbose / Debug Logging

```bash
python cli.py --log-level DEBUG place --symbol BTCUSDT --side BUY --type MARKET --qty 0.01
```

---

## Logs

All activity is written to `logs/trading_bot.log` in structured JSON format:

```json
{"time":"2025-01-15T14:23:01","level":"INFO","logger":"trading_bot.orders","msg":"\"Placing BUY MARKET order | symbol=BTCUSDT qty=0.01 price=None\""}
{"time":"2025-01-15T14:23:01","level":"INFO","logger":"trading_bot.orders","msg":"\"Order placed | id=3785910234 status=FILLED executedQty=0.01 avgPrice=42831.50\""}
```

Sample log files for required order types are included in `logs/`:
- `logs/market_order.log` — BUY MARKET on BTCUSDT
- `logs/limit_order.log` — SELL LIMIT on BTCUSDT at $44,000
- `logs/stop_market_order.log` — BUY STOP_MARKET on BTCUSDT *(bonus)*

---

## Error Handling

| Scenario | Behaviour |
|---|---|
| Invalid symbol / side / type | Caught by `validators.py` before any API call; clear message printed |
| Missing price for LIMIT | `ValueError` with explanation; exits cleanly |
| Binance API error (e.g. insufficient balance) | `BinanceAPIError` raised; error code + message logged and printed |
| Network timeout / connection refused | `BinanceNetworkError` raised; message logged and printed |
| Non-JSON API response | Caught and re-raised as `BinanceAPIError` |

---

## Assumptions

1. **Testnet only** — the base URL is hardcoded to `https://testnet.binancefuture.com`. To use mainnet, change `TESTNET_BASE_URL` in `bot/client.py` (use caution with real funds).
2. **USDT-M Futures** — all orders target `/fapi/v1/order` (USD-margined contracts). Coin-margined (`dapi`) is not supported.
3. **`timeInForce=GTC`** — all LIMIT and STOP orders use *Good Till Cancelled*. This is the most common default and can be changed in `bot/orders.py`.
4. **Quantity precision** — quantities are sent with up to 8 decimal places, stripped of trailing zeros. Binance will reject values that violate the symbol's `LOT_SIZE` filter; the error message from the API is surfaced directly.
5. **No position-side hedge mode** — orders default to one-way position mode. If your testnet account is in *hedge mode*, add `"positionSide": "BOTH"` (or `"LONG"` / `"SHORT"`) to `_build_params` in `bot/orders.py`.

---

## Running Tests (optional)

```bash
# Validate the validation layer without any network calls
python -m pytest tests/ -v       # (tests/ directory not included — add your own)
```

Quick smoke-test of the validator:

```python
from bot.validators import validate_all

# Should succeed
print(validate_all("BTCUSDT", "BUY", "LIMIT", "0.01", price="42000"))

# Should raise ValueError
validate_all("BTCUSDT", "BUY", "LIMIT", "0.01")   # missing price
```
