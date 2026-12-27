import os
import smtplib
from email.message import EmailMessage
import requests

slash = chr(47)
url = f"https:{slash}{slash}serpapi.com{slash}search.json"

# Edit these search topics anytime to match what you shop for
searches = [
    ("Top Amazon Canada Deals", "Amazon.ca deals on sale"),
    ("Electronics & Tech Deals", "electronics deals Best Buy Canada Amazon.ca"),
    ("Home & Kitchen Deals", "kitchen home deals Canadian Tire Costco Amazon.ca"),
]

lines = ["🛍️ Canadian Retailer & Amazon Deals Digest\n"]

for section_title, query in searches:
    params = {
        "engine": "google_shopping",
        "q": query,
        "location": "Regina, Saskatchewan, Canada",
        "gl": "ca",
        "hl": "en",
        "tbs": "mr:1,sales:1",  # Filters specifically for items currently on sale
        "api_key": os.environ["SERPAPI_KEY"],
    }
    res = requests.get(url, params=params).json()
    results = res.get("shopping_results", [])[:6]

    lines.append(f"=== {section_title.upper()} ===\n")
    if not results:
        lines.append("No sale items found right now.\n")
        continue

    for item in results:
        title = item.get("title", "Unknown Item")
        price = item.get("price", "N/A")
        old_price = item.get("extracted_old_price")
        source = item.get("source", "Retailer")
        link = item.get("product_link") or item.get("link", "")

        discount_tag = f" (Was ${old_price})" if old_price else ""
        lines.append(
            f"• {title}\n"
            f"  Price: {price}{discount_tag} at {source}\n"
            f"  Link: {link}\n"
        )
    lines.append("\n")

msg = EmailMessage()
msg.set_content("\n".join(lines))
msg["Subject"] = "🛍️ Canadian Retail & Amazon Deals Alert"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]

smtp_host = "smtp." + "gmail.com"
with smtplib.SMTP_SSL(smtp_host, 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
