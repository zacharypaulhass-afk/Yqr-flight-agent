import os
import smtplib
from email.message import EmailMessage
import requests

URL = "https://serpapi.com/search.json"

# Product-focused queries work much better on Google Shopping than "deals on sale"
SEARCHES = [
    ("Amazon & Online Electronics", "wireless headphones earbuds bluetooth speaker"),
    ("TVs, Monitors & Gaming", "4k smart tv gaming monitor mechanical keyboard"),
    ("Laptops, Tablets & Smart Home", "laptop tablet smart home thermostat security camera"),
    ("Kitchen & Small Appliances", "air fryer espresso machine blender instant pot"),
    ("Home, Tools & Outdoor", "cordless drill tool set vacuum cleaner pizza oven"),
    ("Seasonal & Boxing Week Deals", "clearance electronics home kitchen canada"),
]

MAX_PER_SECTION = 8
PREFERRED_STORES = ("amazon", "best buy", "costco", "canadian tire", "walmart")

seen_links = set()
lines = ["Canadian Retailer & Amazon Deals Digest\n"]

for section_title, query in SEARCHES:
    params = {
        "engine": "google_shopping",
        "q": query,
        "location": "Regina, Saskatchewan, Canada",
        "gl": "ca",
        "hl": "en",
        # Omit strict tbs="mr:1,sales:1" so we catch more discounted listings;
        # we prioritize items with old_price/sale tags below.
        "num": 20,
        "api_key": os.environ["SERPAPI_KEY"],
    }

    try:
        resp = requests.get(URL, params=params, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        raw_results = data.get("shopping_results", [])
    except Exception as exc:
        lines.append(f"=== {section_title.upper()} ===\n")
        lines.append(f"Error fetching deals: {exc}\n\n")
        continue

    # Prioritize items that actually show a discount (old price) or come from major CA retailers
    scored = []
    for item in raw_results:
        link = item.get("product_link") or item.get("link", "")
        if not link or link in seen_links:
            continue

        source = item.get("source", "Retailer")
        old_price = item.get("extracted_old_price")
        is_preferred = any(store in source.lower() for store in PREFERRED_STORES)

        score = (2 if old_price else 0) + (1 if is_preferred else 0)
        scored.append((score, item, link))

    scored.sort(key=lambda x: x[0], reverse=True)
    picked = scored[:MAX_PER_SECTION]

    lines.append(f"=== {section_title.upper()} ===\n")
    if not picked:
        lines.append("No items found right now.\n\n")
        continue

    for _, item, link in picked:
        seen_links.add(link)
        title = item.get("title", "Unknown Item")
        price = item.get("price", "N/A")
        old_price = item.get("extracted_old_price")
        current_val = item.get("extracted_price")
        source = item.get("source", "Retailer")

        discount_tag = ""
        if old_price and current_val and old_price > current_val:
            pct = round((old_price - current_val) / old_price * 100)
            discount_tag = f" (Was ${old_price:.2f}, -{pct}%)"
        elif old_price:
            discount_tag = f" (Was ${old_price})"

        lines.append(
            f"• {title}\n"
            f"  Price: {price}{discount_tag} at {source}\n"
            f"  Link: {link}\n"
        )
    lines.append("\n")

msg = EmailMessage()
msg.set_content("\n".join(lines))
msg["Subject"] = "Canadian Retail & Amazon Deals Alert"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]

with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
