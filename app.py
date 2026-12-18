import json
import os
from flask import Flask, jsonify, request
import websocket

app = Flask(__name__)

DERIV_WS = "wss://api.derivws.com/trading/v1/options/ws/public"


def deriv_request(payload, expected_type):
    ws = None

    try:
        ws = websocket.create_connection(
            DERIV_WS,
            timeout=15
        )

        ws.send(json.dumps(payload))

        while True:
            raw = ws.recv()
            data = json.loads(raw)

            if "error" in data:
                raise Exception(data["error"].get("message", "Deriv API error"))

            if data.get("msg_type") == expected_type:
                return data

    finally:
        if ws:
            ws.close()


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
        "provider": "Deriv",
        "live_data": "Not yet tested"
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

    intervals = {
        "1m": 60,
        "2m": 120,
        "3m": 180,
        "5m": 300,
        "10m": 600,
        "15m": 900,
        "30m": 1800,
        "1h": 3600
    }

    if not symbol:
        return jsonify({"error": "Missing market symbol"}), 400

    if timeframe not in intervals:
        return jsonify({"error": "Unsupported timeframe"}), 400

    try:
        data = deriv_request(
            {
                "ticks_history": symbol,
                "end": "latest",
                "count": 100,
                "style": "candles",
                "granularity": intervals[timeframe]
            },
            "candles"
        )

        return jsonify({
            "status": "success",
            "source": "Deriv",
            "symbol": symbol,
            "timeframe": timeframe,
            "candles": data.get("candles", [])
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 502


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
