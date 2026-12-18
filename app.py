import json
import os
import time
from flask import Flask, jsonify, request
import websocket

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


def deriv_request(payload, expected_type):
    ws = None

    try:
        ws = websocket.create_connection(
            DERIV_WS,
            timeout=20
        )

        ws.send(json.dumps(payload))

        while True:
            data = json.loads(ws.recv())

            if "error" in data:
                raise Exception(
                    data["error"].get("message", "Deriv API error")
                )

            if data.get("msg_type") == expected_type:
                return data

    finally:
        if ws:
            ws.close()


def get_candles(symbol, timeframe):
    granularity = TIMEFRAMES[timeframe]

    data = deriv_request(
        {
            "ticks_history": symbol,
            "end": "latest",
            "count": 60,
            "style": "candles",
            "granularity": granularity
        },
        "candles"
    )

    now = int(time.time())

    candles = [
        c for c in data.get("candles", [])
        if int(c["epoch"]) + granularity <= now
    ]

    return candles


def analyse_market(candles):

    if len(candles) < 25:
        return {
            "signal": "NO TRADE",
            "reason": "Not enough completed candles for reliable analysis."
        }

    recent = candles[-12:]

    closes = [float(c["close"]) for c in recent]
    highs = [float(c["high"]) for c in recent]
    lows = [float(c["low"]) for c in recent]
    opens = [float(c["open"]) for c in recent]

    ranges = [
        max(highs[i] - lows[i], 0.00000001)
        for i in range(len(recent))
    ]

    avg_range = sum(ranges) / len(ranges)

    movement = closes[-1] - closes[-6]

    previous_high = max(highs[-9:-6])
    recent_high = max(highs[-3:])

    previous_low = min(lows[-9:-6])
    recent_low = min(lows[-3:])

    bullish_candles = sum(
        1 for i in range(-5, 0)
        if closes[i] > opens[i]
    )

    bearish_candles = sum(
        1 for i in range(-5, 0)
        if closes[i] < opens[i]
    )

    bullish_structure = (
        recent_high > previous_high and
        recent_low > previous_low
    )

    bearish_structure = (
        recent_high < previous_high and
        recent_low < previous_low
    )

    strong_upward = (
        movement > avg_range * 1.5 and
        bullish_structure and
        bullish_candles >= 3
    )

    strong_downward = (
        movement < -avg_range * 1.5 and
        bearish_structure and
        bearish_candles >= 3
    )

    if strong_upward:
        return {
            "signal": "BUY",
            "reason": (
                "Bullish price movement, higher market structure "
                "and positive candle momentum."
            )
        }

    if strong_downward:
        return {
            "signal": "SELL",
            "reason": (
                "Bearish price movement, lower market structure "
                "and negative candle momentum."
            )
        }

    return {
        "signal": "NO TRADE",
        "reason": (
            "The current price movement does not show sufficient "
            "directional agreement."
        )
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
        "status": "online",
        "provider": "Deriv"
    })


@app.route("/markets")
def markets():
    try:
        data = deriv_request(
            {"active_symbols": "brief"},
            "active_symbols"
        )

        symbols = data.get("active_symbols", [])

        return jsonify({
            "status": "success",
            "source": "Deriv",
            "total": len(symbols),
            "markets": symbols
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 502


@app.route("/candles")
def candles():
    symbol = request.args.get("symbol", "").strip().upper()
    timeframe = request.args.get("timeframe", "1m")

    if not symbol or timeframe not in TIMEFRAMES:
        return jsonify({
            "status": "error",
            "message": "Invalid symbol or timeframe"
        }), 400

    try:
        data = get_candles(symbol, timeframe)

        return jsonify({
            "status": "success",
            "source": "Deriv",
            "symbol": symbol,
            "timeframe": timeframe,
            "candles": data
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 502


@app.route("/analyze")
def analyze():
    symbol = request.args.get("symbol", "").strip().upper()
    timeframe = request.args.get("timeframe", "1m")

    if not symbol or timeframe not in TIMEFRAMES:
        return jsonify({
            "status": "error",
            "message": "Invalid symbol or timeframe"
        }), 400

    try:
        candles = get_candles(symbol, timeframe)
        result = analyse_market(candles)

        return jsonify({
            "status": "success",
            "source": "Deriv",
            "symbol": symbol,
            "timeframe": timeframe,
            "signal": result["signal"],
            "reason": result["reason"],
            "candles_analysed": len(candles),
            "last_candle": candles[-1]
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": "DATA CONNECTION ERROR: " + str(e)
        }), 502


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
