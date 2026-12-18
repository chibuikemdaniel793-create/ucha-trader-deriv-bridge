from flask import Flask, jsonify, request
import websocket
import json
import time

app = Flask(name)

DERIV_WS = "wss://api.derivws.com/trading/v1/options/ws/public"

CATEGORIES = {
"forex": ["forex"],
"synthetic": ["synthetic_index"],
"crypto": ["cryptocurrency"],
"stocks": ["stock"],
"commodities": ["commodities"],
"indices": ["indices", "stock_index"]
}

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

def deriv_request(payload, expected):
ws = websocket.create_connection(DERIV_WS, timeout=20)
try:
ws.send(json.dumps(payload))
deadline = time.time() + 20

    while time.time() < deadline:
        response = json.loads(ws.recv())

        if response.get("error"):
            raise Exception(response["error"].get("message", "Deriv API error"))

        if response.get("msg_type") == expected:
            return response

    raise Exception("Deriv response timed out")
finally:
    ws.close()

def get_active_symbols():
data = deriv_request(
{"active_symbols": "brief", "req_id": 1},
"active_symbols"
)
return data.get("active_symbols", [])

@app.route("/")
def home():
return jsonify({
"app": "UCHA TRADER",
"provider": "Deriv",
"status": "running"
})

@app.route("/health")
def health():
return jsonify({"status": "ok"})

@app.route("/markets")
def markets():
try:
symbols = get_active_symbols()
result = []

    for item in symbols:
        symbol = item.get("underlying_symbol")
        name = item.get("underlying_symbol_name")

        if symbol and name:
            result.append({
                "symbol": symbol,
                "name": name,
                "market": item.get("market", ""),
                "submarket": item.get("submarket", ""),
                "subgroup": item.get("subgroup", "")
            })

    return jsonify({
        "status": "success",
        "count": len(result),
        "markets": result
    })

except Exception as e:
    return jsonify({
        "status": "error",
        "message": str(e)
    }), 502

@app.route("/markets/<category>")
def category_markets(category):
try:
category = category.lower().strip()

    if category not in CATEGORIES:
        return jsonify({
            "status": "error",
            "message": "Unknown category"
        }), 400

    symbols = get_active_symbols()
    allowed = CATEGORIES[category]
    result = []

    for item in symbols:
        market = str(item.get("market", "")).lower()
        symbol = item.get("underlying_symbol")
        name = item.get("underlying_symbol_name")

        if market in allowed and symbol and name:
            result.append({
                "symbol": symbol,
                "name": name,
                "market": market,
                "submarket": item.get("submarket", ""),
                "subgroup": item.get("subgroup", "")
            })

    result.sort(key=lambda x: x["name"].lower())

    return jsonify({
        "status": "success",
        "category": category,
        "count": len(result),
        "assets": result
    })

except Exception as e:
    return jsonify({
        "status": "error",
        "message": str(e)
    }), 502

def get_candles(symbol, timeframe):
if timeframe not in TIMEFRAMES:
raise Exception("Unsupported timeframe")

response = deriv_request({
    "ticks_history": symbol,
    "adjust_start_time": 1,
    "count": 60,
    "end": "latest",
    "granularity": TIMEFRAMES[timeframe],
    "style": "candles",
    "req_id": 2
}, "candles")

candles = response.get("candles", [])

if not candles:
    raise Exception("No candle data returned by Deriv")

now = int(time.time())
duration = TIMEFRAMES[timeframe]

completed = [
    candle for candle in candles
    if int(candle.get("epoch", 0)) + duration <= now
]

return completed

@app.route("/candles")
def candles():
try:
symbol = request.args.get("symbol", "").strip()
timeframe = request.args.get("timeframe", "1m").strip()

    if not symbol:
        return jsonify({"status": "error", "message": "Missing symbol"}), 400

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
    return jsonify({"status": "error", "message": str(e)}), 502

def analyse_market(data):
if len(data) < 20:
return "NO TRADE", "Not enough completed candles for analysis"

closes = [float(c["close"]) for c in data]
opens = [float(c["open"]) for c in data]

recent = data[-12:]
recent_closes = closes[-12:]

bullish = sum(
    1 for c in recent
    if float(c["close"]) > float(c["open"])
)

bearish = sum(
    1 for c in recent
    if float(c["close"]) < float(c["open"])
)

movement = recent_closes[-1] - recent_closes[0]
average_range = sum(
    float(c["high"]) - float(c["low"]) for c in recent
) / len(recent)

if average_range <= 0:
    return "NO TRADE", "Market range is too small"

if movement > average_range * 2 and bullish >= 8:
    return "BUY", "Strong upward movement with bullish candle structure"

if movement < -average_range * 2 and bearish >= 8:
    return "SELL", "Strong downward movement with bearish candle structure"

return "NO TRADE", "Market direction is not sufficiently clear"

@app.route("/analyze")
def analyze():
try:
symbol = request.args.get("symbol", "").strip()
timeframe = request.args.get("timeframe", "1m").strip()

    if not symbol:
        return jsonify({"status": "error", "message": "Missing symbol"}), 400

    data = get_candles(symbol, timeframe)
    signal, reason = analyse_market(data)

    return jsonify({
        "status": "success",
        "source": "Deriv",
        "symbol": symbol,
        "timeframe": timeframe,
        "candles_analysed": len(data),
        "signal": signal,
        "reason": reason,
        "last_candle": data[-1]
    })

except Exception as e:
    return jsonify({"status": "error", "message": str(e)}), 502

if name == "main":
app.run(host="0.0.0.0", port=10000)
