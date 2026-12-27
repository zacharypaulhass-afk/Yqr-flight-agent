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
    ("RedTag All-Inclusive (Regina)", "site:redtag.ca/vacation-packages/all-inclusive-vacations/regina/"),
    ("RedTag Regina Deals", 'site:redtag.ca/deals/regina/ "All Inclusive"'),
    ("RedTag Regina Exclusives", 'site:redtag.ca/exclusive-deals/regina/ "All Inclusive"'),
    ("RedTag Regina Under $999", "site:redtag.ca/vacation-packages/vacations-under-999/regina/"),
    ("RedTag Regina Cancun", 'site:redtag.ca/vacation-packages/regina/cancun-vacations/ "All Inclusive"'),
    ("RedTag Regina Riviera Maya", 'site:redtag.ca/deals/regina/riviera-maya/ "All Inclusive"'),
]

OTHER_HUBS = (
    "toronto", "yyz", "vancouver", "yvr", "calgary", "yyc",
    "edmonton", "yeg", "montreal", "yul", "winnipeg", "ywg", "ottawa", "yow",
)

PP_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})*)\s*(?:CAD\s*)?PP", re.IGNORECASE)
DAYS_RE = re.compile(r"\b(7|8)\s*(?:or\s*(7|8)\s*)?days?\b", re.IGNORECASE)


def api_get(params):
    resp = requests.get(URL, params=params, timeout=25)
    resp.raise_for_status()
    return resp.json()


def extract_cad(text):
    nums = [int(x.replace(",", "")) for x in re.findall(r"\$\s?(\d{1,2},?\d{3})", text or "")]
    return min(nums) if nums else None


def flight_dates(days_out, trip_len):
    dep = dt.date.today() + dt.timedelta(days=days_out)
    ret = dep + dt.timedelta(days=trip_len)
    return dep.isoformat(), ret.isoformat()


def is_regina_only(title, link, snippet):
    link_l = (link or "").lower()
    text_l = f"{title} {snippet}".lower()
    has_regina = (
        "/regina/" in link_l
        or "regina to " in text_l
        or "from regina" in text_l
        or "yqr" in text_l
    )
    if not has_regina:
        return False
    if "regina to " not in text_l and "/regina/" not in link_l:
        if any(hub in text_l for hub in OTHER_HUBS):
            return False
    return True


def parse_redtag_result(title, link, snippet, guests=GUESTS, max_total_cad=MAX_SOUTH_CAD):
    if not is_regina_only(title, link, snippet):
        return None

    blob = f"{title} {snippet}"
    lower = blob.lower()
    link_lower = (link or "").lower()
    if "all inclusive" not in lower and "vacations-under-999" not in link_lower:
        return None

    days_match = DAYS_RE.search(blob)
    days_label = days_match.group(0) if days_match else "7-8d?"

    pp_matches = [int(m.replace(",", "")) for m in PP_RE.findall(blob)]
    pp_price = min(pp_matches) if pp_matches else extract_cad(blob)

    total_est = (pp_price * guests) if pp_price else None
    if total_est is not None and total_est > max_total_cad:
        return None

    return {
        "title": title,
        "link": link,
        "snippet": snippet,
        "days": days_label,
        "pp": pp_price,
        "total_est": total_est,
    }


def fetch_redtag_packages():
    seen, cards, plain = set(), [], ["=== REDTAG.CA REGINA-ONLY ALL-INCLUSIVE (7-8 DAYS) ==="]
    for label, query in REDTAG_SEARCHES:
        try:
            rows = api_get({
                "engine": "google",
                "q": query,
                "location": "Regina, Saskatchewan, Canada",
                "gl": "ca",
                "hl": "en",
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

        matched.sort(key=lambda x: x["total_est"] if x["total_est"] is not None else 999999)
        for item in matched[:4]:
            price_tag = (
                f"${item['pp']:,} PP (~${item['total_est']:,} for {GUESTS})"
                if item["pp"] and GUESTS > 1
                else (f"${item['pp']:,} PP" if item["pp"] else "Check site")
            )
            plain.append(f"- [{label}] {item['title']} | {item['days']} | {price_tag}\n  {item['link']}")

        if matched:
            lis = []
            for item in matched[:4]:
                pp_text = f"${item['pp']:,} PP" if item["pp"] else "Check site"
                lis.append(
                    f'<li><a href="{html.escape(item["link"])}">{html.escape(item["title"])}</a> '
                    f'<b>({html.escape(item["days"])}, {html.escape(pp_text)})</b>'
                    f'<br><small>{html.escape(item["snippet"])}</small></li>'
                )
            cards.append(
                f'<details open><summary><b>{html.escape(label)}</b> ({len(matched)})</summary>'
                f'<ul>{"".join(lis)}</ul></details>'
            )

    section_html = (
        f'<section><h2>RedTag Regina-Only All-Inclusive (7-8 Days, &le;${MAX_SOUTH_CAD:,})</h2>'
        f'{"".join(cards) or "<p>No Regina-only RedTag packages matched under your cap today.</p>"}</section>'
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
    for flight in flights:
        price = flight.get("price")
        if not isinstance(price, (int, float)):
            continue
        if max_price is not None and price > max_price:
            continue
        legs = flight.get("flights") or []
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
    sections.append(
        f'<section><h2>Direct South Flights (7 Days, &lt;$2,000)</h2>'
        f'{"".join(south_cards) or "<p>No nonstop flights under $2,000 found.</p>"}</section>'
    )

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
        sections.append(
            f'<section><h2>{region} Deals (8 Days, Any Price)</h2>'
            f'{"".join(rcards) or "<p>No flights returned today.</p>"}</section>'
        )

    body = (
        "<html><body style='font-family:Arial,sans-serif;max-width:680px;margin:auto;'>"
        f"<h1>YQR Travel Deals</h1>{''.join(sections)}</body></html>"
    )
    msg = EmailMessage()
    msg["Subject"] = "YQR RedTag All-Inclusive (<$2,000), Direct South, Europe & Asia"
    msg["From"] = msg["To"] = os.environ["EMAIL_USER"]
    msg.set_content("\n".join(plain))
    msg.add_alternative(body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
        smtp.send_message(msg)


if __name__ == "__main__":
    main()
