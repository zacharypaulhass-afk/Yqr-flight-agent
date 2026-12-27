import datetime as dt
import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests

URL = "https://serpapi.com/search.json"
KEY = os.environ["SERPAPI_KEY"]
ORIGIN = "YQR"
CURRENCY = "CAD"
MAX_SOUTH_CAD = 2000
GUESTS = 1  # Set to 2+ to check total trip cost against MAX_SOUTH_CAD

SOUTH_AIRPORTS = [
    ("Cancun, Mexico", "CUN"),
    ("Puerto Vallarta, Mexico", "PVR"),
    ("Los Cabos, Mexico", "SJD"),
    ("Punta Cana, Dom. Rep.", "PUJ"),
    ("Puerto Plata, Dom. Rep.", "POP"),
    ("Varadero, Cuba", "VRA"),
    ("Montego Bay, Jamaica", "MBJ"),
]

INTL_ROUTES = [
    ("London, UK", "LHR", "Europe"),
    ("Paris, France", "CDG", "Europe"),
    ("Dublin, Ireland", "DUB", "Europe"),
    ("Amsterdam, Netherlands", "AMS", "Europe"),
    ("Rome, Italy", "FCO", "Europe"),
    ("Tokyo, Japan", "HND", "Asia"),
    ("Seoul, South Korea", "ICN", "Asia"),
    ("Bangkok, Thailand", "BKK", "Asia"),
    ("Manila, Philippines", "MNL", "Asia"),
]

REDTAG_SEARCHES = [
    ("RedTag Packages (Regina)", 'site:redtag.ca/vacation-packages "Regina" "all inclusive" ("7 days" OR "8 days")'),
    ("RedTag Lowest Price Calendar", 'site:redtag.ca/lowest-price-calendar "Regina" ("7 or 8 days" OR "7 days")'),
    ("RedTag South Promos", 'site:redtag.ca ("Mexico" OR "Jamaica" OR "Dominican" OR "Cuba") "all inclusive" "PP"'),
    ("RedTag Winter Deals", 'site:redtag.ca "all inclusive" ("7 days" OR "8 days") ("deals" OR "sale")'),
]

PP_RE = re.compile(r"\$\s?(\d{1,2},?\d{3})\s*(?:CAD\s*)?PP", re.IGNORECASE)
DAYS_RE = re.compile(r"\b(7|8)\s*(?:or\s*(7|8)\s*)?days?\b", re.IGNORECASE)


def api_get(params):
    r = requests.get(URL, params=params, timeout=25)
    r.raise_for_status()
    return r.json()


def extract_cad(text):
    nums = [int(x.replace(",", "")) for x in re.findall(r"\$\s?(\d{1,2},?\d{3})", text or "")]
    return min(nums) if nums else None


def flight_dates(days_out, trip_len):
    dep = dt.date.today() + dt.timedelta(days=days_out)
    ret = dep + dt.timedelta(days=trip_len)
    return dep.isoformat(), ret.isoformat()


def parse_redtag_result(title, link, snippet, guests=GUESTS, max_total_cad=MAX_SOUTH_CAD):
    blob = f"{title} {snippet}"
    lower = blob.lower()
    link_lower = (link or "").lower()
    if "redtag.ca" not in lower and "redtag.ca" not in link_lower:
        return None
    if (
        "all inclusive" not in lower
        and "vacation-packages" not in link_lower
        and "lowest-price-calendar" not in link_lower
    ):
        return None

    days_match = DAYS_RE.search(blob)
    days_label = days_match.group(0) if days_match else "7-8d?"

    pp_matches = [int(m.replace(",", "")) for m in PP_RE.findall(blob)]
    pp_price = min(pp_matches) if pp_matches else extract_cad(blob)

    total_est = (pp_price * guests) if pp_price else None
    if total_est is not None and total_est > max_total_cad:
        return None

    origin_ok = any(k in lower for k in ("regina", "yqr"))
    return {
        "title": title,
        "link": link,
        "snippet": snippet,
        "days": days_label,
        "pp": pp_price,
        "total_est": total_est,
        "origin_ok": origin_ok,
    }


def fetch_redtag_packages():
    seen, cards, plain = set(), [], ["=== REDTAG.CA ALL-INCLUSIVE (7-8 DAYS) ==="]
    for label, q in REDTAG_SEARCHES:
        try:
            rows = api_get({
                "engine": "google",
                "q": q,
                "location": "Regina, Saskatchewan, Canada",
                "gl": "ca",
                "hl": "en",
                "tbs": "qdr:w",
                "num": 8,
                "api_key": KEY,
            }).get("organic_results", [])
        except Exception as exc:
            plain.append(f"- {label}: Error {exc}")
            continue

        matched = []
        for row in rows:
            link = row.get("link", "")
            if not link or link in seen:
                continue
            parsed = parse_redtag_result(row.get("title", label), link, row.get("snippet", ""))
            if parsed:
                seen.add(link)
                matched.append(parsed)

        matched.sort(key=lambda x: (not x["origin_ok"], x["total_est"] or 999999))
        for m in matched[:4]:
            price_tag = (
                f"${m['pp']:,} PP (~${m['total_est']:,} for {GUESTS})"
                if m["pp"] and GUESTS > 1
                else (f"${m['pp']:,} PP" if m["pp"] else "Check site")
            )
            origin_tag = "" if m["origin_ok"] else " [Verify YQR origin]"
            plain.append(f"- [{label}] {m['title']} | {m['days']} | {price_tag}{origin_tag}\n  {m['link']}")

        if matched:
            lis = []
            for m in matched[:4]:
                pp_text = f"${m['pp']:,} PP" if m["pp"] else "Check site"
                verify_html = "" if m["origin_ok"] else " <em>(verify YQR)</em>"
                lis.append(
                    f'<li><a href="{html.escape(m["link"])}">{html.escape(m["title"])}</a> '
                    f'<b>({html.escape(m["days"])}, {html.escape(pp_text)})</b>{verify_html}'
                    f'<br><small>{html.escape(m["snippet"])}</small></li>'
                )
            cards.append(f'<details open><summary><b>{html.escape(label)}</b> ({len(matched)})</summary><ul>{"".join(lis)}</ul></details>')

    section_html = (
        f'<section><h2>RedTag All-Inclusive (7-8 Days, &le;${MAX_SOUTH_CAD:,})</h2>'
        f'{"".join(cards) or "<p>No RedTag packages matched this week; check RedTag Lowest Price Calendar.</p>"}</section>'
    )
    return "\n".join(plain), section_html


def search_flights(dest_code, dep, ret, nonstop=False, max_price=None):
    params = {
        "engine": "google_flights",
        "departure_id": ORIGIN,
        "arrival_id": dest_code,
        "outbound_date": dep,
        "return_date": ret,
        "currency": CURRENCY,
        "hl": "en",
        "gl": "ca",
        "type": "1",
        "api_key": KEY,
    }
    if nonstop:
        params["stops"] = "1"
    data = api_get(params)
    flights = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    out = []
    for f in flights:
        price = f.get("price")
        if not isinstance(price, (int, float)):
            continue
        if max_price is not None and price > max_price:
            continue
        legs = f.get("flights") or []
        airline = legs[0].get("airline", "Airline") if legs else "Airline"
        stops = max(0, len(legs) - 1)
        out.append((price, airline, stops))
    out.sort(key=lambda x: x[0])
    return out[:2], data.get("search_metadata", {}).get("google_flights_url", "")


def main():
    dep_s, ret_s = flight_dates(45, 7)
    dep_i, ret_i = flight_dates(60, 8)
    plain, sections = ["YQR Travel Deals Digest\n"], []

    plain_rt, sec_rt = fetch_redtag_packages()
    plain.append(plain_rt)
    sections.append(sec_rt)

    south_cards = []
    plain.append("\n=== DIRECT SOUTH FLIGHTS (7 DAYS, UNDER $2,000) ===")
    for city, code in SOUTH_AIRPORTS:
        try:
            hits, gurl = search_flights(code, dep_s, ret_s, nonstop=True, max_price=MAX_SOUTH_CAD)
        except Exception as exc:
            plain.append(f"- {city}: Error {exc}")
            continue
        if not hits:
            continue
        best_p = hits[0][0]
        rows_html = "".join(f'<li><b>${p:,} CAD</b> - {html.escape(air)} (Nonstop)</li>' for p, air, _ in hits)
        plain.append(f"- {city} ({code}): from ${best_p:,} CAD ({dep_s} to {ret_s})")
        south_cards.append(
            f'<details><summary><b>{html.escape(city)}</b> - from ${best_p:,} CAD</summary>'
            f'<ul>{rows_html}</ul><p>{dep_s} to {ret_s} &bull; <a href="{html.escape(gurl)}">View Flights</a></p></details>'
        )
    sections.append(f'<section><h2>Direct South Flights (7 Days, &lt;$2,000)</h2>{"".join(south_cards) or "<p>No nonstop flights under $2,000 found.</p>"}</section>')

    for region in ("Europe", "Asia"):
        rcards = []
        plain.append(f"\n=== {region.upper()} FLIGHTS (8 DAYS, NO PRICE LIMIT) ===")
        for city, code, reg in INTL_ROUTES:
            if reg != region:
                continue
            try:
                hits, gurl = search_flights(code, dep_i, ret_i, nonstop=False, max_price=None)
            except Exception as exc:
                plain.append(f"- {city}: Error {exc}")
                continue
            if not hits:
                continue
            best_p = hits[0][0]
            rows_html = "".join(
                f'<li><b>${p:,} CAD</b> - {html.escape(air)} ({st} stop{"s" if st != 1 else ""})</li>'
                for p, air, st in hits
            )
            plain.append(f"- {city} ({code}): from ${best_p:,} CAD ({dep_i} to {ret_i})")
            rcards.append(
                f'<details><summary><b>{html.escape(city)}</b> - from ${best_p:,} CAD</summary>'
                f'<ul>{rows_html}</ul><p>{dep_i} to {ret_i} &bull; <a href="{html.escape(gurl)}">View Flights</a></p></details>'
            )
        sections.append(f'<section><h2>{region} Deals (8 Days, Any Price)</h2>{"".join(rcards) or "<p>No flights returned today.</p>"}</section>')

    body = f"<html><body style='font-family:Arial,sans-serif;max-width:680px;margin:auto;'><h1>YQR Travel Deals</h1>{''.join(sections)}</body></html>"
    msg = EmailMessage()
    msg["Subject"] = "YQR RedTag All-Inclusive (<$2,000), Direct South, Europe & Asia"
    msg["From"] = msg["To"] = os.environ["EMAIL_USER"]
    msg.set_content("\n".join(plain))
    msg.add_alternative(body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
        s.send_message(msg)


if __name__ == "__main__":
    main()
