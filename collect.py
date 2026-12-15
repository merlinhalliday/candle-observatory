"""Reconstruct public depth on each feed and sample it once per second."""
import asyncio
import json
import logging
import shutil
import time

from sortedcontainers import SortedDict
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from store import DB, SYMBOLS, candle, compress, connect as database, metadata

COINBASE = "wss://ws-feed.exchange.coinbase.com"
POLYMARKET = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


class Book:
    def __init__(self):
        self.bids = SortedDict()
        self.asks = SortedDict()
        self.ready = False
        self.updated = 0

    def change(self, side, price, size):
        levels = self.bids if side.lower() == "buy" else self.asks
        price, size = float(price), float(size)
        if size:
            levels[price] = size
        else:
            levels.pop(price, None)
        self.updated = time.time()

    def reset(self, event):
        self.bids.clear()
        self.asks.clear()
        for side, name in [("buy", "bids"), ("sell", "asks")]:
            for row in event[name]:
                price, size = (row["price"], row["size"]) if isinstance(row, dict) else row
                self.change(side, price, size)
        self.ready = True
        self.updated = time.time()

    def snapshot(self, now):
        if not self.ready or now - self.updated > 15:
            return None
        bids = self.bids.items()[-5:][::-1]
        asks = self.asks.items()[:5]
        if bids and asks and bids[0][0] >= asks[0][0]:
            return None
        return [bids, asks]


async def coinbase(state):
    products = [s + "-USD" for s in SYMBOLS]
    while True:
        books = {s: Book() for s in SYMBOLS}
        state["coinbase"] = books
        try:
            async with connect(COINBASE, max_size=32_000_000, close_timeout=2) as ws:
                await ws.send(json.dumps({"type":"subscribe", "channels":["level2_batch"], "product_ids":products}))
                while True:
                    event = json.loads(await asyncio.wait_for(ws.recv(), 15))
                    if event["type"] == "error":
                        raise ValueError(event.get("message"))
                    if event["type"] not in ("snapshot", "l2update"):
                        continue
                    book = books[event["product_id"].split("-")[0]]
                    if event["type"] == "snapshot":
                        book.reset(event)
                    else:
                        for change in event["changes"]:
                            book.change(*change)
        except (WebSocketException, OSError, ValueError) as exc:
            state["coinbase"] = {}
            logging.warning("Coinbase reconnect: %s", exc)
            await asyncio.sleep(3)


async def poly(state, symbol):
    while True:
        start = candle()
        try:
            _, tokens, _ = await asyncio.to_thread(metadata, symbol, start)
            books = {name: Book() for name in tokens}
            by_token = {token: books[name] for name, token in tokens.items()}
            async with connect(POLYMARKET, close_timeout=1) as ws:
                await ws.send(json.dumps({"type":"market", "assets_ids":list(by_token)}))
                state[symbol] = (start, books)
                ping = time.monotonic()
                while start == candle():
                    if time.monotonic() - ping >= 8:
                        await ws.send("PING")
                        ping = time.monotonic()
                    raw = await asyncio.wait_for(ws.recv(), min(12, max(.1, start+300-time.time())))
                    if raw == "PONG":
                        continue
                    batch = json.loads(raw)
                    for event in batch if isinstance(batch, list) else [batch]:
                        if event.get("event_type") == "book":
                            by_token[event["asset_id"]].reset(event)
                        for row in event.get("price_changes", []):
                            by_token[row["asset_id"]].change(row["side"], row["price"], row["size"])
        except (WebSocketException, OSError, ValueError, KeyError) as exc:
            state.pop(symbol, None)
            if candle() == start:
                logging.warning("%s reconnect: %s", symbol, exc)
                await asyncio.sleep(3)


def pack(state, symbol, now):
    pair = state.get(symbol)
    books = pair[1] if pair and pair[0] == candle(now) else {}
    ordered = [state["coinbase"].get(symbol), books.get("Up"), books.get("Down")]
    return json.dumps([book.snapshot(now) if book else None for book in ordered], separators=(',', ':'))


async def sample(state):
    db = database()
    while True:
        await asyncio.sleep(1 - time.time() % 1)
        now = int(time.time())
        if shutil.disk_usage(DB.parent).free < 8 * 1024**3:
            raise RuntimeError("Disk reserve reached")
        with db:
            db.executemany("INSERT OR REPLACE INTO samples VALUES (?,?,?)",
                           [(s, now, pack(state, s, now)) for s in SYMBOLS])
        if now % 10 == 0:
            compress(db, candle(now))


async def main():
    state = {"coinbase":{}}
    await asyncio.gather(sample(state), coinbase(state), *(poly(state, s) for s in SYMBOLS))


if __name__ == "__main__":
    asyncio.run(main())
