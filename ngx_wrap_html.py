"""
Website version of the daily digest
===================================
Turns the same disclosures, market wrap and FX that ngx_digest.py formats as
tweets into a WordPress block-editor post for paprswing.com, using the site's
wrap styles (ps-keynums, ps-up/ps-down, ps-num, ps-sources).

Output is a dict {date, title, excerpt, html} that ngx_daily.py saves as
output/ngx-wrap-YYYY-MM-DD.json and output/ngx-wrap-latest.json. A Zapier
workflow reads the latest file and saves it in WordPress as a DRAFT; nothing
here publishes anything.
"""

from __future__ import annotations

import datetime as dt
import html
import re

import ngx_sources as src
from ngx_digest import bullets, clean, parse_dealing


def _e(text) -> str:
    return html.escape(str(text), quote=False)


def _p(text: str, cls: str | None = None) -> str:
    if cls:
        return (f'<!-- wp:paragraph {{"className":"{cls}"}} -->\n'
                f'<p class="{cls}">{text}</p>\n<!-- /wp:paragraph -->')
    return f"<!-- wp:paragraph -->\n<p>{text}</p>\n<!-- /wp:paragraph -->"


def _h2(text: str) -> str:
    return f'<!-- wp:heading -->\n<h2 class="wp-block-heading">{_e(text)}</h2>\n<!-- /wp:heading -->'


def _list(items: list[str]) -> str:
    lis = "".join(f"<li>{i}</li>" for i in items)
    return f'<!-- wp:list -->\n<ul class="wp-block-list">{lis}</ul>\n<!-- /wp:list -->'


def _table(head: list[tuple[str, bool]], rows: list[list[tuple[str, str]]]) -> str:
    th = "".join(f'<th class="ps-num">{_e(h)}</th>' if num else f"<th>{_e(h)}</th>" for h, num in head)
    body = ""
    for r in rows:
        body += "<tr>" + "".join(f'<td class="{c}">{v}</td>' if c else f"<td>{v}</td>" for v, c in r) + "</tr>\n"
    return ('<!-- wp:table -->\n<figure class="wp-block-table"><table><thead><tr>' + th +
            "</tr></thead><tbody>\n" + body + "</tbody></table></figure>\n<!-- /wp:table -->")


def _movers(summary: str) -> tuple[tuple[str, str] | None, tuple[str, str] | None]:
    g = re.search(r"([A-Z0-9]+) led gainers \(([-+]?[\d.]+)%", summary or "")
    l = re.search(r"([A-Z0-9]+) paced losers \(([-+]?[\d.]+)%", summary or "")
    return (g.groups() if g else None), (l.groups() if l else None)


def _sign(v: float) -> str:
    return "ps-up" if v > 0 else "ps-down" if v < 0 else ""


def build(day: dt.date, disclosures: list[dict], wrap: dict, fx: dict, names: dict[str, str]) -> dict:
    label = f"{day.day} {day:%B %Y}"
    short = f"{day.day} {day:%b %Y}"

    def company(t: str, title: str) -> str:
        n = names.get(t)
        if n:
            return n
        m = re.match(r"(.+?PLC)", title or "", re.I)
        return m.group(1).title() if m else t

    parts: list[str] = []
    asi = wrap.get("asi")
    chg = wrap.get("asi_chg_pct")
    mcap = wrap.get("mcap")
    adv, dec, unch = wrap.get("advancers"), wrap.get("decliners"), wrap.get("unchanged")

    # Title and lede
    if asi and chg is not None:
        move = "edged higher" if 0 < chg < 0.5 else "rose" if chg >= 0.5 else \
               "eased" if -0.5 < chg < 0 else "fell" if chg <= -0.5 else "was flat"
        title = f"NGX {short}: ASI {move} {abs(chg):.2f}% to {asi:,.2f}"
        lede = f"The NGX All-Share Index {move} {abs(chg):.2f}% to close at {asi:,.2f} on {day:%A}, {label}"
        lede += f", with market capitalisation at ₦{mcap / 1e12:,.2f}tn." if mcap else "."
        if adv is not None and dec is not None:
            lede += f" {adv} stocks advanced and {dec} declined."
    else:
        title = f"NGX {short}: disclosures and directors' dealings"
        lede = f"The NGX market wrap for {label} was not available when this was put together, so this covers the day's corporate filings."
    parts.append(_p(_e(lede), "ps-lede"))

    # Key numbers
    cards = []
    if asi:
        sub = f'<span class="{_sign(chg or 0)}">{chg:+.2f}%</span>' if chg is not None else "<span></span>"
        cards.append(f'<div class="ps-keynum"><small>All-Share Index</small><b>{asi:,.2f}</b>{sub}</div>')
    if mcap:
        cards.append(f'<div class="ps-keynum"><small>Market cap</small><b>₦{mcap / 1e12:,.2f}tn</b><span>equities</span></div>')
    if adv is not None and dec is not None:
        extra = f", {unch} unchanged" if unch is not None else ""
        cards.append(f'<div class="ps-keynum"><small>Breadth</small><b>{adv} / {dec}</b><span>advancers / decliners{extra}</span></div>')
    usd = src.to_num(fx.get("USD/NGN")) if fx else None
    if usd:
        cards.append(f'<div class="ps-keynum"><small>USD/NGN (CBN)</small><b>₦{usd:,.2f}</b><span>official rate</span></div>')
    if cards:
        parts.append("<!-- wp:html -->\n<div class=\"ps-keynums\">\n" + "\n".join(cards) + "\n</div>\n<!-- /wp:html -->")

    # Market wrap
    if wrap.get("summary"):
        parts.append(_h2("Market wrap"))
        parts.append(_p(_e(clean(wrap["summary"]))))
        g, l = _movers(wrap["summary"])
        rows = []
        if g:
            rows.append([(_e(g[0]), ""), ("Top gainer", ""), (f"{float(g[1]):+.2f}%", "ps-num ps-up")])
        if l:
            rows.append([(_e(l[0]), ""), ("Top loser", ""), (f"{float(l[1]):+.2f}%", "ps-num ps-down")])
        if rows:
            parts.append(_table([("Ticker", False), ("", False), ("Change", True)], rows))

    # Directors' dealings
    dd = [d for d in disclosures if d.get("category") == "Director Dealing"]
    parts.append(_h2("Directors' dealings"))
    if dd:
        rows = []
        for d in dd:
            p = parse_dealing(d.get("summary", ""))
            side = {"BUY": ("Purchase", "ps-up"), "SELL": ("Disposal", "ps-down")}.get(p.get("side"), ("Dealing", ""))
            total = p.get("total") or (p["shares"] * p["price"] if p.get("shares") and p.get("price") else None)
            rows.append([
                (_e(d["ticker"]), ""),
                (_e(p.get("who") or company(d["ticker"], d.get("title", ""))), ""),
                (side[0], side[1]),
                (f"{p['shares']:,}" if p.get("shares") else "—", "ps-num"),
                (f"₦{p['price']:,.2f}" if p.get("price") else "—", "ps-num"),
                (f"₦{total:,.0f}" if total else "—", "ps-num"),
            ])
        parts.append(_table([("Ticker", False), ("Who", False), ("Type", False), ("Units", True),
                             ("Price", True), ("Value", True)], rows))
    else:
        parts.append(_p("No director dealings were filed."))

    # Other disclosures
    other = [d for d in disclosures if d.get("category") != "Director Dealing"]
    parts.append(_h2("Corporate disclosures"))
    if other:
        items = []
        for d in other:
            bl = bullets(d.get("summary", ""))
            body = bl[0] if bl else clean(d.get("title", "")).capitalize()
            items.append(f"<strong>{_e(company(d['ticker'], d.get('title', '')))} ({_e(d['ticker'])}):</strong> {_e(body)}")
        parts.append(_list(items))
    else:
        parts.append(_p("No other disclosures were filed."))

    # FX
    fx_rows = []
    for k in ("USD/NGN", "EUR/NGN", "GBP/NGN"):
        v = src.to_num(fx.get(k)) if fx else None
        if v:
            fx_rows.append([(k, ""), (f"₦{v:,.2f}", "ps-num")])
    if fx_rows:
        parts.append(_h2("Naira, official rates"))
        parts.append(_table([("Pair", False), ("CBN rate", True)], fx_rows))

    parts.append(_p("This content is for informational purposes only and is not investment advice.", "ps-meta"))
    srcs = []
    if wrap.get("source"):
        srcs.append(f"Market wrap: Kobo Terminal, {label}.")
    if disclosures:
        srcs.append("Corporate disclosures and directors' dealings: NGX filings as summarised by Aboki Forex.")
    if fx_rows:
        srcs.append("Exchange rates: Central Bank of Nigeria official rates via Aboki Forex.")
    if srcs:
        lis = "".join(f"<li>{_e(s)}</li>" for s in srcs)
        parts.append(f'<!-- wp:html -->\n<details class="ps-sources"><summary>Sources</summary><ul>{lis}</ul></details>\n<!-- /wp:html -->')

    excerpt = lede[:155].rstrip() + ("…" if len(lede) > 155 else "")
    return {"date": day.isoformat(), "title": title, "excerpt": excerpt, "html": "\n\n".join(parts)}
