"""Plotly Dash reader. All database connections are read-only."""
from contextlib import closing
from datetime import datetime, timezone
import time

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from scores import consensus
from store import SYMBOLS, candle, connect, history

app = Dash(__name__, url_base_pathname="/observatory/", title="Candle Observatory", update_title=None)
server = app.server
server.config["MAX_CONTENT_LENGTH"] = 256_000


def stamp(ts, fmt="%Y-%m-%d %H:%M"):
    return datetime.fromtimestamp(ts, timezone.utc).strftime(fmt)


@server.get("/observatory/health")
def health():
    with closing(connect(True)) as db:
        latest = dict(db.execute("SELECT symbol,max(ts) FROM samples GROUP BY symbol"))
        observed = db.execute("SELECT max(observed) FROM rounds").fetchone()[0]
    now = time.time()
    ok = all(now - latest.get(s, 0) < 20 for s in SYMBOLS) and now - (observed or 0) < 120
    return {"samples": latest, "consensus_poll": observed}, 200 if ok else 503


def layout():
    return html.Main([
        html.Header([html.H2("Candle Observatory"), html.Span(id="status")]),
        dcc.RadioItems(list(SYMBOLS), "BTC", id="asset", inline=True),
        html.Div([
            html.Button("‹ 5m", id="prev", title="Earlier candle"),
            html.Button("5m ›", id="next", title="Later candle"),
            dcc.Input(id="date", value=stamp(candle()), type="text", maxLength=20,
                      placeholder="YYYY-MM-DD HH:MM"),
            html.Button("Go UTC", id="go"), html.Button("Example", id="example", title="15 Dec 2026 · 23:25 UTC"), html.Button("● Live", id="live")
        ], className="controls"),
        html.Div(id="caption"),
        dcc.Store(id="window"), dcc.Interval(id="tick", interval=5000),
        dcc.Graph(id="chart", style={"height":"308px"}, config={"displayModeBar": False, "responsive": True}),
        html.Div([html.Strong("Depth"), dcc.RadioItems(["Coinbase", "Up", "Down"], "Up",
                  inline=True, id="source"), html.Button("Latest", id="reset")], className="controls"),
        html.Div(id="depth"), dcc.Store(id="pin"),
        html.Section([html.Div(id="vote"), html.Div(id="leaders")]),
    ])


app.layout = layout


@app.callback(Output("window", "data"), Output("date", "value"), Output("tick", "disabled"),
              Input("prev","n_clicks"), Input("next","n_clicks"), Input("live","n_clicks"),
              Input("example","n_clicks"), Input("go","n_clicks"), Input("date","n_submit"), State("date","value"), State("window","data"))
def navigate(prev, nxt, live, example, go, submit, value, window):
    now = candle()
    if ctx.triggered_id in ("go", "date"):
        try:
            date = datetime.strptime(value or "", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            start = candle(date.timestamp())
        except (ValueError, TypeError, OSError):
            return no_update, "Use YYYY-MM-DD HH:MM", no_update
    elif ctx.triggered_id == "example":
        start = 1797377100
    elif ctx.triggered_id in ("prev", "next"):
        start = (window or now) + (300 if ctx.triggered_id == "next" else -300)
    else:
        start = now
    start = min(now, max(start, 300))
    return (start if start < now else None), stamp(start), start < now


def price(book, side):
    if book and book[side]:
        return book[side][0][0]


def chart(records, start):
    times = list(range(start, start+300))
    x = [stamp(t, "%H:%M:%S") for t in times]
    usd, bid, ask = [], [], []
    for ts in times:
        coin, up, _ = records.get(ts, [None]*3)
        b, a = price(coin, 0), price(coin, 1)
        usd.append((b+a)/2 if b and a else None)
        bid.append(price(up, 0))
        ask.append(price(up, 1))
    traces = []
    for name, y, axis, colour in [("Coinbase · USD mid", usd, "y", "#70f5b6"),
                                  ("Up bid", bid, "y2", "#9fabff"), ("Up ask", ask, "y2", "#ffbb79")]:
        traces.append(dict(type="scatter", x=x, y=y, yaxis=axis, name=name, mode="lines",
                           line=dict(color=colour, width=2, shape="hv"), connectgaps=False))
    grid = dict(gridcolor="#292e43", fixedrange=True)
    return dict(data=traces, layout=dict(
        paper_bgcolor="#101225", plot_bgcolor="#101225", font=dict(color="#ced5f2", size=11),
        margin=dict(t=55, l=67, r=14, b=28), legend=dict(orientation="h", y=1.18, font=dict(size=10)),
        xaxis=dict(**grid, type="category", range=[0,299], tickvals=x[::60], ticktext=[s[:5] for s in x[::60]]),
        yaxis=dict(**grid, domain=[.56,1], tickprefix="$", separatethousands=True),
        yaxis2=dict(**grid, domain=[0,.45], range=[-.02,1.02], tickformat=".0%"),
        hovermode="x unified", hoverlabel=dict(bgcolor="#101225", font_color="white")))


def table(headers, rows):
    return html.Table([html.Thead(html.Tr([html.Th(h) for h in headers])),
                       html.Tbody([html.Tr([html.Td(c) for c in row]) for row in rows])])


def panel(db, symbol, start, live):
    row = db.execute("SELECT observed,up,down,winner FROM rounds WHERE symbol=? AND start=?",
                     (symbol, start)).fetchone()
    observed, up, down, winner = row or (None,)*4
    counts = dict(db.execute("SELECT vote,count(*) FROM ballots WHERE symbol=? AND start=? GROUP BY vote",
                             (symbol, start)))
    return [html.Strong(("Next" if live else "Selected") + " · " + stamp(start, "%H:%M UTC")),
            html.H3(consensus(up,down) if observed else "No reading"),
            html.Div(f"Eligible ↑ {up}  ↓ {down}" if observed else "No pre-open sample"),
            html.Div(f"{'All' if live or not winner else 'Final'} ↑ {counts.get('Up',0)}  ↓ {counts.get('Down',0)}" if row else "All · unavailable"),
            html.P("Poll " + stamp(observed,"%H:%M:%S UTC") if observed else ""),
            html.P("Outcome · " + (winner or "Pending") if row else ""),
            html.Small("Consensus requires unanimity among 2+ qualifying accounts.")]


def leaderboard(db, symbol):
    rows = db.execute("""SELECT account,correct,total FROM scores WHERE symbol=?
                       ORDER BY total>=25 DESC, CASE WHEN total>=25 THEN correct*1.0/total END DESC,
                       total DESC, correct DESC, account LIMIT 6""", (symbol,))
    data = [[a[:10], f"{n}/{t}", f"{n/t:.1%}", "yes" if t>=25 and n*100>=55*t else "–"] for a,n,t in rows]
    return [html.Strong(symbol + " leaderboard · latest"),
            table(["Account","Right","Rate","Eligible"], data) if data else html.P("Awaiting outcomes"),
            html.Small("25+ votes and ≥55% correct qualify. Shorter records listed by sample size.")]


@app.callback(Output("chart","figure"), Output("status","children"), Output("caption","children"),
              Output("vote","children"), Output("leaders","children"), Input("asset","value"),
              Input("window","data"), Input("tick","n_intervals"))
def refresh(symbol, window, tick):
    now = int(time.time())
    if symbol not in SYMBOLS or (window is not None and (type(window) != int or not 0<=window<=now)):
        return (no_update,)*5
    start = candle(window if window is not None else now)
    with closing(connect(True)) as db:
        db.execute("BEGIN")
        records = history(db, symbol, start, start+300)
        first = db.execute("SELECT min(start) FROM archive WHERE symbol=?", (symbol,)).fetchone()[0]
        vote = panel(db, symbol, start+300 if window is None else start, window is None)
        leaders = leaderboard(db, symbol)
    status = "HISTORY" if window is not None else ("● LIVE" if records and now-max(records)<10 else "WAITING")
    label = stamp(start) + " UTC · " + (f"{len(records)} samples" if records else "No book samples")
    if first is not None:
        label += " · archive from " + stamp(first)
    return chart(records,start), status, label, vote, leaders


@app.callback(Output("depth","children"), Output("pin","data"), Input("chart","clickData"), Input("source","value"),
              Input("reset","n_clicks"), Input("asset","value"), Input("window","data"), Input("tick","n_intervals"),
              State("pin","data"))
def depth(click, source, reset, symbol, window, tick, pinned):
    now = int(time.time())
    if symbol not in SYMBOLS or (window is not None and (type(window) != int or not 0<=window<=now)):
        return no_update, no_update
    start = candle(window if window is not None else now)
    if ctx.triggered_id == "chart" and click:
        pinned = str(start + int(click["points"][0]["pointNumber"]))
    if ctx.triggered_id in ("reset", "asset", "window") or (pinned and candle(int(pinned)) != start):
        pinned = None
    end = int(pinned)+1 if pinned else min(start+300, now+1)
    with closing(connect(True)) as db:
        db.execute("BEGIN")
        records = history(db,symbol,max(start,end-(1 if pinned else 8)),end)
    if not records:
        return "No snapshot", pinned
    ts = max(records)
    book = records[ts][{"Coinbase":0,"Up":1,"Down":2}[source]]
    hint = stamp(ts,"%H:%M:%S UTC") + (" · pinned" if pinned else " · click chart to inspect a second")
    if not book:
        return hint + " · feed gap", pinned
    def level(side,i):
        return [f"{v:,.8f}".rstrip("0").rstrip(".") for v in side[i]] if len(side)>i else ["–","–"]
    rows = [level(book[0],i)+level(book[1],i) for i in range(5)]
    return [html.Small(hint), table(["Bid $","Size","Ask $","Size"],rows)], pinned
