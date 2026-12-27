import os
import smtplib
from email.message import EmailMessage
import requests

# 1. Fetch open-ended deals from Regina (YQR)
url = "https://" + "https://serpapi.com"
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

# 2. Sort by cheapest flight price and grab the top 10
valid_deals = [d for d in destinations if d.get("flight_price")]
top_deals = sorted(valid_deals, key=lambda x: x["flight_price"])[:10]

# 3. Format the email body
lines = ["Top 1-Week Flight Deals from Regina (YQR) - Next 6 Months:\n"]
for d in top_deals:
    lines.append(
        f"• {d['name']}, {d['country']} — ${d['flight_price']} CAD\n"
        f"  Dates: {d['start_date']} to {d['end_date']} | {d['airline']} ({d['number_of_stops']} stops)\n"
        f"  Book: {d['link']}\n"
    )

# 4. Send via Gmail
msg = EmailMessage()
msg.set_content("\n".join(lines))
msg["Subject"] = "✈️ YQR Flight Deals Alert"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]

smtp_host = "smtp." + "gmail.com"
with smtplib.SMTP_SSL(smtp_host, 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
