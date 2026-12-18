from flask import Flask, request, jsonify
import websocket
import json
import time

app = Flask(__name__)

DERIV_WS = "wss://api.derivws.com/trading/v1/options/ws/public"

TIMEFRAMES = {
    "1m": 60,
    "2m": 120,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "1h": 3600
}

CATEGORIES = {
    "forex": "forex",
    "synthetic": "synthetic_index",
    "crypto": "cryptocurrency",
    "stocks": "stock",
    "commodities": "commodities",
    "indices": "indices"
}


def deriv_request(payload, expected_type):
    ws = websocket.create_connection(
        DERIV_WS,
        timeout=25
    )

    try:
        ws.send(json.dumps(payload))

        while True:
            raw = ws.recv()
            data = json.loads(raw)

            if data.get("error"):
                raise Exception(
                    data["error"].get("message", "Deriv API error")
                )

            if data.get("msg_type") == expected_type:
                return data

    finally:
        ws.close()


def get_active_symbols():
    data = deriv_request(
        {"active_symbols": "brief"},
        "active_symbols"
    )

    return data.get("active_symbols", [])


def get_candles(symbol, timeframe):
    if timeframe not in TIMEFRAMES:
        raise Exception("Unsupported timeframe")

    granularity = TIMEFRAMES[timeframe]

    data = deriv_request(
        {
            "ticks_history": symbol,
            "count": 100,
            "end": "latest",
            "style": "candles",
            "granularity": granularity
        },
        "candles"
    )

    candles = data.get("candles", [])

    now = int(time.time())

    completed = []

    for candle in candles:
        if int(candle["epoch"]) + granularity <= now:
            completed.append({
                "time": int(candle["epoch"]),
                "open": float(candle["open"]),
                "high": float(candle["high"]),
                "low": float(candle["low"]),
                "close": float(candle["close"])
            })

    return completed


def analyse_market(candles):

    if len(candles) < 20:
        return {
            "signal": "NO TRADE",
            "reason": "Not enough completed candles for analysis."
        }

    recent = candles[-12:]

    closes = [c["close"] for c in recent]
    highs = [c["high"] for c in recent]
    lows = [c["low"] for c in recent]

    bullish = sum(
        1 for c in recent[-5:]
        if c["close"] > c["open"]
    )

    bearish = sum(
        1 for c in recent[-5:]
        if c["close"] < c["open"]
    )

    movement = closes[-1] - closes[-6]

    ranges = [
        c["high"] - c["low"]
        for c in recent
    ]

    average_range = sum(ranges) / len(ranges)

    if average_range <= 0:
        return {
            "signal": "NO TRADE",
            "reason": "Insufficient price movement."
        }

    strong_up = movement > average_range * 1.2
    strong_down = movement < -average_range * 1.2

    higher_structure = (
        highs[-3] > highs[-6]
        and lows[-3] > lows[-6]
    )

    lower_structure = (
        highs[-3] < highs[-6]
        and lows[-3] < lows[-6]
    )

    if strong_up and higher_structure and bullish >= 3:
        signal = "BUY"
        reason = (
            "Bullish momentum detected. "
            "Recent price movement and candle structure "
            "support upward direction."
        )

    elif strong_down and lower_structure and bearish >= 3:
        signal = "SELL"
        reason = (
            "Bearish momentum detected. "
            "Recent price movement and candle structure "
            "support downward direction."
        )

    else:
        signal = "NO TRADE"
        reason = (
            "Market conditions are not sufficiently clear. "
            "Waiting for stronger directional movement."
        )

    return {
        "signal": signal,
        "reason": reason
    }


@app.route("/")
def home():
    return jsonify({
        "service": "UCHA TRADER",
        "provider": "Deriv Official API",
        "status": "Running"
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "online"
    })


@app.route("/markets")
def markets():
    try:
        symbols = get_active_symbols()

        results = []

        for item in symbols:
            symbol = item.get("underlying_symbol")
            name = item.get("underlying_symbol_name")

            if symbol and name:
                results.append({
                    "name": name,
                    "symbol": symbol,
                    "market": item.get("market"),
                    "submarket": item.get("submarket"),
                    "open": item.get("exchange_is_open"),
                    "suspended": item.get("is_trading_suspended")
                })

        return jsonify({
            "status": "success",
            "count": len(results),
            "markets": results
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500


@app.route("/markets/<category>")
def markets_by_category(category):

    if category not in CATEGORIES:
        return jsonify({
            "status": "error",
            "message": "Unknown market category"
        }), 400

    try:
        symbols = get_active_symbols()

        results = []

        for item in symbols:
            if item.get("market") == CATEGORIES[category]:

                symbol = item.get("underlying_symbol")
                name = item.get("underlying_symbol_name")

                if symbol and name:
                    results.append({
                        "name": name,
                        "symbol": symbol,
                        "market": item.get("market"),
                        "submarket": item.get("submarket"),
                        "open": item.get("exchange_is_open"),
                        "suspended": item.get("is_trading_suspended")
                    })

        return jsonify({
            "status": "success",
            "category": category,
            "count": len(results),
            "markets": results
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500


@app.route("/candles")
def candles():

    symbol = request.args.get("symbol", "").strip()
    timeframe = request.args.get("timeframe", "1m")

    if not symbol:
        return jsonify({
            "status": "error",
            "message": "Missing symbol"
        }), 400

    try:
        data = get_candles(symbol, timeframe)

        return jsonify({
            "status": "success",
            "source": "Deriv",
            "symbol": symbol,
            "timeframe": timeframe,
            "count": len(data),
            "candles": data
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500


@app.route("/analyze")
def analyze():

    symbol = request.args.get("symbol", "").strip()
    timeframe = request.args.get("timeframe", "1m")

    if not symbol:
        return jsonify({
            "status": "error",
            "message": "Missing symbol"
        }), 400

    try:
        candles = get_candles(symbol, timeframe)

        result = analyse_market(candles)

        return jsonify({
            "status": "success",
            "source": "Deriv",
            "symbol": symbol,
            "timeframe": timeframe,
            "candles_analysed": len(candles),
            "signal": result["signal"],
            "reason": result["reason"],
            "last_candle": candles[-1] if candles else None
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=10000
    )
