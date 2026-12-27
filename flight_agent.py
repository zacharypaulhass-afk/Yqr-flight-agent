import os
import smtplib
from email.message import EmailMessage
import requests

slash = chr(47)
url = f"https:{slash}{slash}serpapi.com{slash}search.json"

params = {
    "engine": "google_travel_explore",
    "departure_id": "YQR",
    "currency": "CAD",
    "gl": "ca",
    "hl": "en",
    "travel_duration": "2",  # 1 = Weekend, 2 = 1 week, 3 = 2 weeks
    "api_key": os.environ["SERPAPI_KEY"],
}

res = requests.get(url, params=params).json()
destinations = res.get("destinations", [])

# Keep only flights with a valid price and sort cheapest first
valid_deals = sorted(
    [d for d in destinations if d.get("flight_price")],
    key=lambda x: x["flight_price"]
)

# Split into USA and International (outside Canada & USA)
usa_deals = [d for d in valid_deals if d.get("country") == "United States"][:8]
intl_deals = [
    d for d in valid_deals
    if d.get("country") not in ("Canada", "United States")
][:8]

def format_section(title, deals):
    section = [f"=== {title} ===\n"]
    if not deals:
        section.append("No deals found for this category.\n")
        return section
    for d in deals:
        section.append(
            f"• {d['name']}, {d['country']} — ${d['flight_price']} CAD\n"
            f"  Dates: {d['start_date']} to {d['end_date']} | {d['airline']} ({d['number_of_stops']} stops)\n"
            f"  Book: {d['link']}\n"
        )
    return section

lines = ["✈️ 1-Week Flight Deals from Regina (YQR) — Next 6 Months\n"]
lines.extend(format_section("TOP USA DEALS", usa_deals))
lines.append("\n")
lines.extend(format_section("TOP INTERNATIONAL DEALS", intl_deals))

msg = EmailMessage()
msg.set_content("\n".join(lines))
msg["Subject"] = "✈️ YQR Flight Deals: USA & International"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]

smtp_host = "smtp." + "gmail.com"
with smtplib.SMTP_SSL(smtp_host, 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
