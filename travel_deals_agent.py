import os
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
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
        params["type"] = "1"  # Round trip
        params["return_date"] = return_date
    else:
        params["type"] = "2"  # One way

    if nonstop_only:
        params["stops"] = "1"  # Nonstop only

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

            combined.append(
                {
                    "price": price,
                    "airlines": ", ".join(airlines) if airlines else "Unknown",
                    "stops": stops,
                    "duration_min": duration,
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


def format_option_lines(options: list[dict]) -> list[str]:
    if not options:
        return ["  - No flight options returned by SerpApi for this filter."]
    lines = []
    for idx, opt in enumerate(options, start=1):
        price_str = f"${opt['price']} CAD" if opt["price"] is not None else "Price N/A"
        stop_label = "Nonstop" if opt["stops"] == 0 else f"{opt['stops']} stop(s)"
        dur_str = format_duration(opt["duration_min"])
        lines.append(f"  {idx}. {price_str} | {opt['airlines']} | {stop_label} | {dur_str}")
    return lines


def build_email_body(
    is_weekly_digest: bool,
    event_name: str,
    agent: str,
    destination: str,
    outbound_date: str,
    return_date: str,
    nonstop_only: bool,
    sections: list[dict],
) -> tuple[str, str]:
    trip_type = "Round-trip" if return_date else "One-way"
    date_range = f"{outbound_date} -> {return_date}" if return_date else outbound_date
    stop_text = "Nonstop only" if nonstop_only else "Any stops"

    if is_weekly_digest:
        subject = f"YQR Weekly Travel Digest: {ORIGIN} ({date_range})"
    else:
        subject = f"YQR Travel Search: {ORIGIN} -> {destination} ({date_range})"

    lines = [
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

    for sec in sections:
        lines.append(f"--- {ORIGIN} -> {sec['destination']} ({sec['mode_label']}) ---")
        if sec.get("error"):
            lines.append(f"  Error: {sec['error']}")
        else:
            lines.extend(format_option_lines(sec["options"]))
        lines.append("")

    return subject, "\n".join(lines)


def send_email(email_user: str, email_pass: str, subject: str, body: str) -> None:
    msg = MIMEMultipart()
    msg["From"] = email_user
    msg["To"] = email_user
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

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

        print(
            f"Weekly digest -> origin={ORIGIN} destinations={DEFAULT_DESTINATIONS} "
            f"outbound={target_outbound} return={target_return} nonstop_only={nonstop_only}"
        )

        for dest in DEFAULT_DESTINATIONS:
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

                sections.append(
                    {
                        "destination": dest,
                        "mode_label": mode_label,
                        "options": options,
                    }
                )
            except Exception as exc:
                sections.append(
                    {
                        "destination": dest,
                        "mode_label": f"{target_outbound} -> {target_return}",
                        "options": [],
                        "error": str(exc),
                    }
                )
    else:
        print(
            f"Custom search -> origin={ORIGIN} destination={destination} "
            f"outbound={outbound_date or 'NONE'} return={return_date or 'NONE'} nonstop_only={nonstop_only}"
        )

        if not outbound_date:
            sections.append(
                {
                    "destination": destination,
                    "mode_label": "Invalid inquiry",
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

                sections.append(
                    {
                        "destination": destination,
                        "mode_label": mode_label,
                        "options": options,
                    }
                )
            except Exception as exc:
                sections.append(
                    {
                        "destination": destination,
                        "mode_label": "Search error",
                        "options": [],
                        "error": str(exc),
                    }
                )

    subject, body = build_email_body(
        is_weekly_digest=is_weekly_digest,
        event_name=event_name,
        agent=agent,
        destination=destination,
        outbound_date=outbound_date,
        return_date=return_date,
        nonstop_only=nonstop_only,
        sections=sections,
    )

    print("\n" + body)
    send_email(email_user=email_user, email_pass=email_pass, subject=subject, body=body)
    print(f"Email sent successfully to {email_user}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
