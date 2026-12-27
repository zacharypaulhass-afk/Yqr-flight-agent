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
    "travel_duration": "2",
    "api_key": os.environ["SERPAPI_KEY"],
}

res = requests.get(url, params=params).json()
destinations = res.get("destinations", [])

valid_deals = [d for d in destinations if d.get("flight_price")]
top_deals = sorted(valid_deals, key=lambda x: x["flight_price"])[:10]

lines = ["Top 1-Week Flight Deals from Regina (YQR) - Next 6 Months:\n"]
for d in top_deals:
    lines.append(
        f"• {d['name']}, {d['country']} — ${d['flight_price']} CAD\n"
        f"  Dates: {d['start_date']} to {d['end_date']} | {d['airline']} ({d['number_of_stops']} stops)\n"
        f"  Book: {d['link']}\n"
    )

msg = EmailMessage()
msg.set_content("\n".join(lines))
msg["Subject"] = "✈️ YQR Flight Deals Alert"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]

smtp_host = "smtp." + "gmail.com"
with smtplib.SMTP_SSL(smtp_host, 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
