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
DEFAULT_DESTINATIONS = ["CUN", "PVR", "OGG", "PHX"]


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


def default_rolling_dates() -> tuple[str, str]:
    start = datetime.now(timezone.utc).date() + timedelta(days=30)
    end = start + timedelta(days=7)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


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


def extract_options(payload: dict, limit: int = 5) -> list[dict]:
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


def build_email_content(
    is_weekly_digest: bool,
    event_name: str,
    agent: str,
    destination: str,
    outbound_date: str,
    return_date: str,
    nonstop_only: bool,
    sections: list[dict],
) -> tuple[str, str, str]:
    trip_type = "Round-trip" if return_date else "One-way"
    date_range = f"{outbound_date} -> {return_date}" if return_date else outbound_date
    stop_text = "Nonstop only" if nonstop_only else "Any stops"

    if is_weekly_digest:
        subject = f"YQR Weekly Travel Digest: {ORIGIN} ({date_range})"
    else:
        subject = f"YQR Travel Search: {ORIGIN} -> {destination} ({date_range})"

    text_lines = [
        "YQR Travel Agent Report",
        "=" * 40,
        f"Mode:          {'Weekly Digest' if is_weekly_digest else 'Custom Search'}",
        f"Trigger:       {event_name}",
        f"Agent:         {agent}",
        f"Origin:        {ORIGIN}",
        f"Destination:   {destination or 'Default Watchlist'}",
        f"Dates:         {date_range or 'Not specified'}",
        f"Trip Type:     {trip_type}",
        f"Stops Filter:  {stop_text}",
        "",
    ]

    html_parts = [
        "<h2>YQR Travel Agent Report</h2>",
        "<p>",
        f"<strong>Mode:</strong> {'Weekly Digest' if is_weekly_digest else 'Custom Search'}<br>",
        f"<strong>Route:</strong> {ORIGIN} &rarr; {html.escape(destination or 'Default Watchlist')}<br>",
        f"<strong>Dates:</strong> {html.escape(date_range or 'Not specified')} ({trip_type})<br>",
        f"<strong>Stops Filter:</strong> {stop_text}",
        "</p>",
    ]

    for sec in sections:
        dest = sec["destination"]
        link = sec["flights_url"]
        text_lines.append(f"--- {ORIGIN} -> {dest} ({sec['mode_label']}) ---")
        text_lines.append(f"  Google Flights: {link}")

        html_parts.append(
            f"<h3>{ORIGIN} &rarr; {html.escape(dest)} "
            f"<small>({html.escape(sec['mode_label'])})</small></h3>"
        )
        html_parts.append(
            f'<p><a href="{html.escape(link)}">Open search in Google Flights</a></p>'
        )

        if sec.get("error"):
            text_lines.append(f"  Error: {sec['error']}")
            html_parts.append(f"<p>Error: {html.escape(sec['error'])}</p>")
        elif not sec["options"]:
            text_lines.append("  - No flight options returned by SerpApi for this filter.")
            html_parts.append("<p>No flight options returned by SerpApi for this filter.</p>")
        else:
            html_parts.append("<ul>")
            for idx, opt in enumerate(sec["options"], start=1):
                price_str = f"${opt['price']} CAD" if opt["price"] is not None else "Price N/A"
                stop_label = "Nonstop" if opt["stops"] == 0 else f"{opt['stops']} stop(s)"
                dur_str = format_duration(opt["duration_min"])
                opt_url = opt.get("url") or link
                text_lines.append(
                    f"  {idx}. {price_str} | {opt['airlines']} | {stop_label} | {dur_str} | {opt_url}"
                )
                html_parts.append(
                    f'<li><strong>{html.escape(price_str)}</strong> — '
                    f"{html.escape(opt['airlines'])} ({stop_label}, {dur_str}) — "
                    f'<a href="{html.escape(opt_url)}">View deal</a></li>'
                )
            html_parts.append("</ul>")

        text_lines.append("")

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
    sections = []

    if is_weekly_digest:
        roll_out, roll_ret = default_rolling_dates()
        target_outbound = outbound_date or roll_out
        target_return = return_date or roll_ret
        outbound_date = target_outbound
        return_date = target_return

        for dest in DEFAULT_DESTINATIONS:
            flights_url = build_google_flights_link(
                ORIGIN, dest, target_outbound, target_return, nonstop_only
            )
            try:
                payload = fetch_flights(
                    api_key=api_key,
                    origin=ORIGIN,
                    destination=dest,
                    outbound_date=target_outbound,
                    return_date=target_return,
                    nonstop_only=nonstop_only,
                )
                options = extract_options(payload, limit=3)
                mode_label = f"{target_outbound} -> {target_return}"

                if not options and nonstop_only:
                    fallback_payload = fetch_flights(
                        api_key=api_key,
                        origin=ORIGIN,
                        destination=dest,
                        outbound_date=target_outbound,
                        return_date=target_return,
                        nonstop_only=False,
                    )
                    fallback_options = extract_options(fallback_payload, limit=3)
                    if fallback_options:
                        options = fallback_options
                        mode_label = f"{target_outbound} -> {target_return} (connecting fallback)"
                        flights_url = build_google_flights_link(
                            ORIGIN, dest, target_outbound, target_return, False
                        )

                sections.append(
                    {
                        "destination": dest,
                        "mode_label": mode_label,
                        "flights_url": flights_url,
                        "options": options,
                    }
                )
            except Exception as exc:
                sections.append(
                    {
                        "destination": dest,
                        "mode_label": f"{target_outbound} -> {target_return}",
                        "flights_url": flights_url,
                        "options": [],
                        "error": str(exc),
                    }
                )
    else:
        flights_url = build_google_flights_link(
            ORIGIN, destination, outbound_date, return_date, nonstop_only
        )
        if not outbound_date:
            sections.append(
                {
                    "destination": destination,
                    "mode_label": "Invalid inquiry",
                    "flights_url": flights_url,
                    "options": [],
                    "error": "Outbound date was missing/empty.",
                }
            )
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
                options = extract_options(payload)
                mode_label = "Nonstop only" if nonstop_only else "Any stops"

                if not options and nonstop_only:
                    fallback_payload = fetch_flights(
                        api_key=api_key,
                        origin=ORIGIN,
                        destination=destination,
                        outbound_date=outbound_date,
                        return_date=return_date,
                        nonstop_only=False,
                    )
                    fallback_options = extract_options(fallback_payload)
                    if fallback_options:
                        options = fallback_options
                        mode_label = "No nonstop found; showing connecting fallback"
                        flights_url = build_google_flights_link(
                            ORIGIN, destination, outbound_date, return_date, False
                        )

                sections.append(
                    {
                        "destination": destination,
                        "mode_label": mode_label,
                        "flights_url": flights_url,
                        "options": options,
                    }
                )
            except Exception as exc:
                sections.append(
                    {
                        "destination": destination,
                        "mode_label": "Search error",
                        "flights_url": flights_url,
                        "options": [],
                        "error": str(exc),
                    }
                )

    subject, text_body, html_body = build_email_content(
        is_weekly_digest=is_weekly_digest,
        event_name=event_name,
        agent=agent,
        destination=destination,
        outbound_date=outbound_date,
        return_date=return_date,
        nonstop_only=nonstop_only,
        sections=sections,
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
