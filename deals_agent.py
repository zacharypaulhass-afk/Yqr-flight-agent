import html, os, re, smtplib, requests
from email.message import EmailMessage

URL = "https://serpapi.com/search.json"
LOC = "Regina, Saskatchewan, Canada"
MIN_PCT, MIN_REV, MAX_ITEMS = 40, 500, 8
STORES = ("amazon", "best buy", "costco", "canadian tire", "walmart")

RETAILERS = [
    ("Adidas Canada", "site:adidas.ca sale OR outlet OR clearance"),
    ("Nike Canada", "site:nike.com/ca sale OR clearance OR promo"),
    ("Sport Chek", "site:sportchek.ca sale OR clearance"),
    ("Best Buy Canada", "site:bestbuy.ca sale OR clearance"),
    ("Canadian Tire", "site:canadiantire.ca clearance OR weekly deals"),
    ("Costco Canada", "site:costco.ca warehouse savings"),
    ("Home Depot Canada", "site:homedepot.ca savings OR clearance"),
]

GROCERIES = [
    ("Meat & BBQ", "Regina flyer beef steak tri tip chicken ribs pork sale"),
    ("Superstore & No Frills", "Regina Superstore OR No Frills flyer meat grocery"),
    ("Costco Regina", "Costco Regina weekly deals meat grocery"),
    ("Sobeys, Safeway & Co-op", "Regina Sobeys OR Safeway OR Co-op flyer meat"),
    ("FreshCo, Save-On & Walmart", "Regina FreshCo OR Save-On-Foods OR Walmart flyer"),
    ("Staples", "Regina grocery flyer cheese butter bacon coffee eggs"),
]

SHOPPING = [
    ("Electronics", "wireless headphones earbuds bluetooth speaker"),
    ("TVs & Gaming", "4k smart tv gaming monitor mechanical keyboard"),
    ("Laptops & Smart Home", "laptop tablet thermostat security camera"),
    ("Kitchen", "air fryer espresso machine blender instant pot"),
    ("Home & Tools", "cordless drill vacuum pizza oven"),
    ("Clearance", "clearance electronics home kitchen canada"),
]

def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def parse_rev(v):
    if not v: return 0
    if isinstance(v, (int, float)): return int(v)
    t = str(v).strip().upper().replace(",", "")
    try:
        if t.endswith("K"): return int(float(t[:-1]) * 1000)
        if t.endswith("M"): return int(float(t[:-1]) * 1_000_000)
        return int(float(re.sub(r"[^\d.]", "", t) or 0))
    except ValueError:
        return 0

def api(params):
    r = requests.get(URL, params=params, timeout=20)
    r.raise_for_status()
    return r.json()

def link_sec(sid, title, items, limit, tbs, bg, fg):
    plain, cards = [f"=== {title.upper()} ==="], []
    for label, q in items:
        p = {"engine": "google", "q": q, "location": LOC, "gl": "ca", "hl": "en", "num": 6, "api_key": os.environ["SERPAPI_KEY"]}
        if tbs: p["tbs"] = tbs
        try:
            rows = api(p).get("organic_results", [])[:limit]
        except Exception as e:
            plain.append(f"- {label}: {e}"); continue
        links = []
        for row in rows:
            lk = row.get("link", "")
            if not lk: continue
            t = row.get("title", label)
            sn = row.get("snippet", "")
            plain.append(f"- [{label}] {t}\n  {lk}")
            links.append(f'<p><a href="{html.escape(lk)}">{html.escape(t)}</a><br><small>{html.escape(sn)}</small></p>')
        if links:
            cards.append(f'<details><summary><b>{html.escape(label)}</b> ({len(links)})</summary>{"".join(links)}</details>')
    plain.append("")
    if not cards: return "", "\n".join(plain), ""
    toc = f'<a href="#{sid}" style="background:{bg};color:{fg};padding:4px 8px;border-radius:5px;margin:2px;display:inline-block;">{html.escape(title)} ({len(cards)})</a>'
    sec = f'<section id="{sid}"><h2>{html.escape(title)}</h2>{"".join(cards)}</section>'
    return toc, "\n".join(plain), sec

def main():
    seen, plain, tocs, secs = set(), ["Deals Digest\n"], [], []
    for sid, title, src, lim, tbs, bg, fg in [
        ("retailers", "Retailer Sales", RETAILERS, 2, None, "#dbeafe", "#1e40af"),
        ("groceries", "Regina Groceries & Meat", GROCERIES, 3, "qdr:w", "#dcfce7", "#166534"),
    ]:
        toc, ptxt, hsec = link_sec(sid, title, src, lim, tbs, bg, fg)
        plain.append(ptxt)
        if hsec: tocs.append(toc); secs.append(hsec)

    for title, q in SHOPPING:
        sid = slug(title)
        p = {"engine": "google_shopping", "q": q, "location": LOC, "gl": "ca", "hl": "en", "num": 40, "api_key": os.environ["SERPAPI_KEY"]}
        try:
            raw = api(p).get("shopping_results", [])
        except Exception as e:
            plain.append(f"=== {title} ===\nError: {e}\n"); continue
        picked = []
        for it in raw:
            lk = it.get("product_link") or it.get("link", "")
            if not lk or lk in seen: continue
            old, cur = it.get("extracted_old_price"), it.get("extracted_price")
            rev = parse_rev(it.get("reviews"))
            pct = round((old - cur) / old * 100) if isinstance(old, (int, float)) and isinstance(cur, (int, float)) and old > cur > 0 else 0
            if pct < MIN_PCT and rev < MIN_REV: continue
            src = it.get("source", "Store")
            pref = 10 if any(s in src.lower() for s in STORES) else 0
            score = (100 if pct >= MIN_PCT and rev >= MIN_REV else 0) + pct + pref + min(rev / 1000, 20)
            picked.append((score, pct, rev, it, lk))
        picked.sort(key=lambda x: x[0], reverse=True)
        picked = picked[:MAX_ITEMS]
        tocs.append(f'<a href="#{sid}" style="background:#f3f4f6;color:#111;padding:4px 8px;border-radius:5px;margin:2px;display:inline-block;">{html.escape(title)} ({len(picked)})</a>')
        plain.append(f"=== {title} ===")
        cards = []
        for i, (_, pct, rev, it, lk) in enumerate(picked):
            seen.add(lk)
            t = it.get("title", "Item")
            pr = it.get("price", "N/A")
            src = it.get("source", "Store")
            badges = (f" -{pct}%" if pct else "") + (f" ({rev:,} rev)" if rev >= MIN_REV else "")
            plain.append(f"- {t} | {pr}{badges} | {src}\n  {lk}")
            open_a = " open" if i == 0 else ""
            cards.append(
                f'<details{open_a}><summary><b>{html.escape(t[:65])}</b> {html.escape(str(pr))}{html.escape(badges)}</summary>'
                f'<p>Store: {html.escape(src)}<br><a href="{html.escape(lk)}">View Deal</a></p></details>'
            )
        secs.append(f'<section id="{sid}"><h2>{html.escape(title)}</h2>{"".join(cards) or "<p>None today.</p>"}</section>')

    body = f"<html><body style='font-family:Arial,sans-serif;max-width:680px;margin:auto;'><h1>Deals Digest</h1><div>{''.join(tocs)}</div>{''.join(secs)}</body></html>"
    msg = EmailMessage()
    msg["Subject"] = f"Regina Groceries & Deals (>={MIN_PCT}% Off or {MIN_REV}+ Reviews)"
    msg["From"] = msg["To"] = os.environ["EMAIL_USER"]
    msg.set_content("\n".join(plain))
    msg.add_alternative(body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
        s.send_message(msg)

if __name__ == "__main__":
    main()
