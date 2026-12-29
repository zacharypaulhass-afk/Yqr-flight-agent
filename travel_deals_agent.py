import html
import os
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import quote
import requests

ORIGIN = "YQR"
SERPAPI_URL = "https://serpapi.com/search.json"

# Direct provider landing pages for YQR all-inclusive packages
PACKAGE_PROVIDERS = [
    {
        "name": "RedTag.ca (Regina All-Inclusive)",
        "query": 'site:redtag.ca "all inclusive" "regina" vacation packages',
        "url": "https://www.redtag.ca/vacation-packages/all-inclusive-vacations/regina/",
    },
    {
        "name": "Sunwing (From Regina)",
        "query": 'site:sunwing.ca "regina" all inclusive vacation packages',
        "url": "https://www.sunwing.ca/en/promotion/packages/all-inclusive-vacation-packages/from-regina",
    },
    {
        "name": "WestJet Vacations (From Regina)",
        "query": 'site:westjet.com "all-inclusive" "regina" vacations',
        "url": "https://www.westjet.com/book/all-inclusive-vacations-from-regina",
    },
    {
        "name": "Air Canada Vacations",
        "query": 'site:vacations.aircanada.com "all-inclusive" regina OR mexico OR caribbean',
        "url": "https://vacations.aircanada.com/en/all-booking-options/all-inclusive",
    },
    {
        "name": "Costco Travel Canada",
        "query": 'site:costcotravel.ca "all-inclusive" mexico OR caribbean vacation packages',
        "url": "https://www.costcotravel.ca/vacation-packages",
    },
]

GROUPON_CITY_SLUGS = {
    "OGG": "maui",
    "MAUI": "maui",
    "YQR": "regina",
    "REGINA": "regina",
}


def parse_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def normalize_date(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw


def build_google_flights_link(
    origin: str,
    destination: str,
    outbound_date: str,
    return_date: str,
    nonstop_only: bool,
) -> str:
    parts = [f"flights from {origin} to {destination}"]
    if outbound_date:
        parts.append(f"on {outbound_date}")
    if return_date:
        parts.append(f"return {return_date}")
    else:
        parts.append("one way")
    if nonstop_only:
        parts.append("nonstop")
    query = quote(" ".join(parts))
    return f"https://www.google.com/travel/flights?q={query}&curr=CAD&hl=en"


def build_groupon_link(destination: str) -> str:
    code = (destination or "").strip().upper()
    slug = GROUPON_CITY_SLUGS.get(code)
    if slug:
        return f"https://www.groupon.com/local/{slug}"
    query = quote(f"{code or 'Regina'} deals")
    return f"https://www.groupon.com/browse?query={query}"


def fetch_package_deals(api_key: str, query: str, limit: int = 3) -> list[dict]:
    params = {
        "engine": "google",
        "api_key": api_key,
        "q": query,
        "gl": "ca",
        "hl": "en",
        "num": limit,
    }
    resp = requests.get(SERPAPI_URL, params=params, timeout=45)
    resp.raise_for_status()
    data = resp.json()

    deals = []
    for item in (data.get("organic_results") or [])[:limit]:
        deals.append(
            {
                "title": item.get("title") or "Package Deal",
                "snippet": item.get("snippet") or "",
                "link": item.get("link") or "",
            }
        )
    return deals


def fetch_flights(
    api_key: str,
    origin: str,
    destination: str,
    outbound_date: str,
    return_date: str,
    nonstop_only: bool,
) -> dict:
    params = {
        "engine": "google_flights",
        "api_key": api_key,
        "departure_id": origin,
        "arrival_id": destination,
        "outbound_date": outbound_date,
        "currency": "CAD",
        "hl": "en",
    }

    if return_date:
        params["type"] = "1"
        params["return_date"] = return_date
    else:
        params["type"] = "2"

    if nonstop_only:
        params["stops"] = "1"

    resp = requests.get(SERPAPI_URL, params=params, timeout=45)
    resp.raise_for_status()
    return resp.json()


def extract_flight_options(payload: dict, limit: int = 5) -> list[dict]:
    combined = []
    for bucket in ("best_flights", "other_flights"):
        items = payload.get(bucket) or []
        for item in items:
            flights = item.get("flights") or []
            airlines = []
            for leg in flights:
                airline = leg.get("airline")
                if airline and airline not in airlines:
                    airlines.append(airline)

            stops = max(len(flights) - 1, 0)
            duration = item.get("total_duration")
            price = item.get("price")
            direct_url = (
                item.get("booking_link")
                or item.get("google_flights_url")
                or payload.get("search_metadata", {}).get("google_flights_url")
                or ""
            )

            combined.append(
                {
                    "price": price,
                    "airlines": ", ".join(airlines) if airlines else "Unknown",
                    "stops": stops,
                    "duration_min": duration,
                    "url": direct_url,
                }
            )

    combined.sort(
        key=lambda x: (x["price"] is None, x["price"] if x["price"] is not None else 10**9)
    )
    return combined[:limit]


def format_duration(minutes) -> str:
    if not isinstance(minutes, (int, float)):
        return "N/A"
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m}m"


def build_weekly_email(provider_results: list[dict]) -> tuple[str, str, str]:
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    subject = f"YQR Weekly All-Inclusive Vacation Deals ({today_str})"
    regina_groupon = build_groupon_link("YQR")

    text_lines = [
        "YQR Weekly All-Inclusive Vacation Deals",
        "=" * 45,
        f"Departure: Regina ({ORIGIN})",
        f"Local Deals (Groupon Regina): {regina_groupon}",
        "",
    ]

    html_parts = [
        "<h2>YQR Weekly All-Inclusive Vacation Deals</h2>",
        f"<p><strong>Departure:</strong> Regina ({ORIGIN})<br>",
        f'<strong>Local Deals:</strong> <a href="{html.escape(regina_groupon)}">Groupon Regina</a></p>',
    ]

    for prov in provider_results:
        text_lines.append(f"--- {prov['name']} ---")
        text_lines.append(f"Direct Deal Page: {prov['url']}")
        html_parts.append(f"<h3>{html.escape(prov['name'])}</h3>")
        html_parts.append(
            f'<p><a href="{html.escape(prov["url"])}">Browse all packages on {html.escape(prov["name"])}</a></p>'
        )

        if prov.get("error"):
            text_lines.append(f"  Error: {prov['error']}")
            html_parts.append(f"<p>Error: {html.escape(prov['error'])}</p>")
        elif not prov["deals"]:
            text_lines.append("  No live snippets returned; use the direct deal page above.")
            html_parts.append("<p>No live snippets returned; use the direct deal page above.</p>")
        else:
            html_parts.append("<ul>")
            for deal in prov["deals"]:
                text_lines.append(f"  - {deal['title']}")
                if deal["snippet"]:
                    text_lines.append(f"    {deal['snippet']}")
                if deal["link"]:
                    text_lines.append(f"    {deal['link']}")

                link_html = (
                    f'<a href="{html.escape(deal["link"])}">{html.escape(deal["title"])}</a>'
                    if deal["link"]
                    else html.escape(deal["title"])
                )
                snippet_html = f"<br>{html.escape(deal['snippet'])}" if deal["snippet"] else ""
                html_parts.append(f"<li><strong>{link_html}</strong>{snippet_html}</li>")
            html_parts.append("</ul>")

        text_lines.append("")

    return subject, "\n".join(text_lines), "\n".join(html_parts)


def build_custom_search_email(
    destination: str,
    outbound_date: str,
    return_date: str,
    nonstop_only: bool,
    mode_label: str,
    flights_url: str,
    options: list[dict],
    error: str = "",
) -> tuple[str, str, str]:
    trip_type = "Round-trip" if return_date else "One-way"
    date_range = f"{outbound_date} -> {return_date}" if return_date else outbound_date
    stop_text = "Nonstop only" if nonstop_only else "Any stops"
    groupon_url = build_groupon_link(destination)

    subject = f"YQR Travel Search: {ORIGIN} -> {destination} ({date_range})"

    text_lines = [
        "YQR Custom Travel Search",
        "=" * 40,
        f"Route:         {ORIGIN} -> {destination}",
        f"Dates:         {date_range or 'Not specified'} ({trip_type})",
        f"Stops Filter:  {stop_text}",
        f"Status:        {mode_label}",
        f"Google Flights:{flights_url}",
        f"Groupon Local: {groupon_url}",
        "",
    ]

    html_parts = [
        "<h2>YQR Custom Travel Search</h2>",
        "<p>",
        f"<strong>Route:</strong> {ORIGIN} &rarr; {html.escape(destination)}<br>",
        f"<strong>Dates:</strong> {html.escape(date_range or 'Not specified')} ({trip_type})<br>",
        f"<strong>Stops Filter:</strong> {stop_text}<br>",
        f"<strong>Status:</strong> {html.escape(mode_label)}",
        "</p>",
        f'<p><a href="{html.escape(flights_url)}">Open search in Google Flights</a> | '
        f'<a href="{html.escape(groupon_url)}">Local deals on Groupon</a></p>',
    ]

    if error:
        text_lines.append(f"Error: {error}")
        html_parts.append(f"<p>Error: {html.escape(error)}</p>")
    elif not options:
        text_lines.append("No flight options returned by SerpApi for this filter.")
        html_parts.append("<p>No flight options returned by SerpApi for this filter.</p>")
    else:
        html_parts.append("<ul>")
        for idx, opt in enumerate(options, start=1):
            price_str = f"${opt['price']} CAD" if opt["price"] is not None else "Price N/A"
            stop_label = "Nonstop" if opt["stops"] == 0 else f"{opt['stops']} stop(s)"
            dur_str = format_duration(opt["duration_min"])
            opt_url = opt.get("url") or flights_url
            text_lines.append(
                f"  {idx}. {price_str} | {opt['airlines']} | {stop_label} | {dur_str} | {opt_url}"
            )
            html_parts.append(
                f'<li><strong>{html.escape(price_str)}</strong> — '
                f"{html.escape(opt['airlines'])} ({stop_label}, {dur_str}) — "
                f'<a href="{html.escape(opt_url)}">View deal</a></li>'
            )
        html_parts.append("</ul>")

    return subject, "\n".join(text_lines), "\n".join(html_parts)


def send_email(
    email_user: str, email_pass: str, subject: str, text_body: str, html_body: str
) -> None:
    msg = MIMEMultipart("alternative")
    msg["From"] = email_user
    msg["To"] = email_user
    msg["Subject"] = subject
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(email_user, email_pass)
        server.send_message(msg)


def main() -> int:
    api_key = os.environ["SERPAPI_KEY"].strip()
    email_user = os.environ["EMAIL_USER"].strip()
    email_pass = os.environ["EMAIL_PASS"].replace(" ", "").strip()

    event_name = (os.environ.get("GITHUB_EVENT_NAME") or "workflow_dispatch").strip().lower()
    agent = (os.environ.get("AGENT") or "travel").strip().lower()
    destination = (os.environ.get("DESTINATION") or "").strip().upper()
    outbound_date = normalize_date(os.environ.get("OUTBOUND_DATE") or "")
    return_date = normalize_date(os.environ.get("RETURN_DATE") or "")
    nonstop_only = parse_bool(os.environ.get("NONSTOP_ONLY"), default=False)

    is_weekly_digest = (event_name == "schedule") or (agent == "weekly") or (not destination)

    if is_weekly_digest:
        print(f"Running WEEKLY all-inclusive package digest for {ORIGIN}...")
        provider_results = []
        for prov in PACKAGE_PROVIDERS:
            try:
                deals = fetch_package_deals(api_key, prov["query"], limit=3)
                provider_results.append(
                    {
                        "name": prov["name"],
                        "url": prov["url"],
                        "deals": deals,
                    }
                )
            except Exception as exc:
                provider_results.append(
                    {
                        "name": prov["name"],
                        "url": prov["url"],
                        "deals": [],
                        "error": str(exc),
                    }
                )

        subject, text_body, html_body = build_weekly_email(provider_results)
    else:
        print(
            f"Running CUSTOM search -> {ORIGIN} -> {destination} "
            f"({outbound_date} to {return_date}, nonstop={nonstop_only})"
        )
        flights_url = build_google_flights_link(
            ORIGIN, destination, outbound_date, return_date, nonstop_only
        )
        error = ""
        options = []
        mode_label = "Nonstop only" if nonstop_only else "Any stops"

        if not outbound_date:
            error = "Outbound date was missing/empty."
            mode_label = "Invalid inquiry"
        else:
            try:
                payload = fetch_flights(
                    api_key=api_key,
                    origin=ORIGIN,
                    destination=destination,
                    outbound_date=outbound_date,
                    return_date=return_date,
                    nonstop_only=nonstop_only,
                )
                options = extract_flight_options(payload)
                if not options and nonstop_only:
                    fallback_payload = fetch_flights(
                        api_key=api_key,
                        origin=ORIGIN,
                        destination=destination,
                        outbound_date=outbound_date,
                        return_date=return_date,
                        nonstop_only=False,
                    )
                    fallback_options = extract_flight_options(fallback_payload)
                    if fallback_options:
                        options = fallback_options
                        mode_label = "No nonstop found; showing connecting fallback"
                        flights_url = build_google_flights_link(
                            ORIGIN, destination, outbound_date, return_date, False
                        )
            except Exception as exc:
                error = str(exc)
                mode_label = "Search error"

        subject, text_body, html_body = build_custom_search_email(
            destination=destination,
            outbound_date=outbound_date,
            return_date=return_date,
            nonstop_only=nonstop_only,
            mode_label=mode_label,
            flights_url=flights_url,
            options=options,
            error=error,
        )

    print("\n" + text_body)
    send_email(
        email_user=email_user,
        email_pass=email_pass,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    print(f"Email sent successfully to {email_user}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
