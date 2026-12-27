import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests

URL = "https://serpapi.com/search.json"

# 1. Brand / Retailer sitewide sales (uses standard Google Search engine)
RETAILER_SALES = [
    ("Adidas Canada", "site:adidas.ca sale OR outlet OR clearance OR promo code"),
    ("Nike Canada", "site:nike.com/ca sale OR clearance OR promo"),
    ("Sport Chek", "site:sportchek.ca sale OR clearance OR boxing week"),
    ("Best Buy Canada", "site:bestbuy.ca sale OR clearance OR top deals"),
    ("Canadian Tire", "site:canadiantire.ca clearance OR weekly deals OR sale"),
    ("Costco Canada", "site:costco.ca warehouse savings OR online offers"),
    ("Home Depot Canada", "site:homedepot.ca savings OR clearance OR special buy"),
]

# 2. Regina Grocery & Meat Sales (uses Google Search + tbs=qdr:w for this week's flyers)
GROCERY_SEARCHES = [
    ("Meat & BBQ Specials (Regina)", "Regina flyer beef steak tri tip chicken thighs ribs pork sale"),
    ("Real Canadian Superstore & No Frills", "Regina Superstore OR \"No Frills\" weekly flyer meat grocery deals"),
    ("Costco Regina Warehouse Deals", "Costco Regina weekly deals meat grocery savings"),
    ("Sobeys, Safeway & Co-op", "Regina Sobeys OR Safeway OR Co-op weekly flyer meat grocery sale"),
    ("FreshCo, Save-On-Foods & Walmart", "Regina FreshCo OR \"Save-On-Foods\" OR Walmart grocery flyer deals"),
    ("Specific Grocery Staples", "Regina grocery flyer cheese butter bacon coffee eggs produce sale"),
]

# 3. Individual product searches (uses Google Shopping engine)
SEARCHES = [
    ("Amazon & Online Electronics", "wireless headphones earbuds bluetooth speaker"),
    ("TVs, Monitors & Gaming", "4k smart tv gaming monitor mechanical keyboard"),
    ("Laptops, Tablets & Smart Home", "laptop tablet smart home thermostat security camera"),
    ("Kitchen & Small Appliances", "air fryer espresso machine blender instant pot"),
    ("Home, Tools & Outdoor", "cordless drill tool set vacuum cleaner pizza oven"),
    ("Seasonal & Boxing Week Deals", "clearance electronics home kitchen canada"),
]

MAX_PER_SECTION = 8
MAX_RETAILER_LINKS = 2
MAX_GROCERY_LINKS = 3
MIN_DISCOUNT_PCT = 40      # Rule 1: >= 40% off
MIN_REVIEWS = 500          # Rule 2: High-traffic proxy (>= 500 reviews)
PREFERRED_STORES = ("amazon", "best buy", "costco", "canadian tire", "walmart")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse_reviews(value) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().upper().replace(",", "")
    try:
        if text.endswith("K"):
            return int(float(text[:-1]) * 1000)
        if text.endswith("M"):
            return int(float(text[:-1]) * 1_000_000)
        return int(float(re.sub(r"[^\d.]", "", text) or 0))
    except ValueError:
        return 0


seen_links = set()
plain_lines = ["Canadian Retailer, Amazon & Regina Grocery Deals Digest\n"]
toc_links = []
html_sections = []

# ---------------------------------------------------------
# 1. RETAILER & BRAND SITEWIDE SALES (Google Search engine)
# ---------------------------------------------------------
retailer_cards = []
plain_lines.append("=== LIVE RETAILER & BRAND SALES ===")

for brand, query in RETAILER_SALES:
    params = {
        "engine": "google",
        "q": query,
        "location": "Regina, Saskatchewan, Canada",
        "gl": "ca",
        "hl": "en",
        "num": 5,
        "api_key": os.environ["SERPAPI_KEY"],
    }
    try:
        resp = requests.get(URL, params=params, timeout=20)
        resp.raise_for_status()
        organic = resp.json().get("organic_results", [])[:MAX_RETAILER_LINKS]
    except Exception as exc:
        plain_lines.append(f"• {brand}: Error fetching ({exc})")
        continue

    if not organic:
        continue

    links_html = []
    for r in organic:
        title = r.get("title", brand)
        link = r.get("link", "")
        snippet = r.get("snippet", "")
        if not link:
            continue
        plain_lines.append(f"• [{brand}] {title}\n  {snippet}\n  Link: {link}")
        links_html.append(
            f'<div style="margin-bottom:8px;">'
            f'<a href="{html.escape(link)}" style="color:#2563eb;font-weight:600;text-decoration:none;">'
            f'{html.escape(title)}</a>'
            f'<div style="color:#4b5563;font-size:12px;margin-top:2px;">{html.escape(snippet)}</div>'
            f'</div>'
        )

    if links_html:
        retailer_cards.append(
            f'<details style="margin:0 0 8px;border:1px solid #e5e7eb;border-radius:8px;background:#ffffff;overflow:hidden;">'
            f'<summary style="cursor:pointer;padding:10px 12px;font-size:14px;color:#111827;background:#eff6ff;list-style:none;">'
            f'<strong>{html.escape(brand)}</strong>'
            f'<span style="color:#1d4ed8;font-size:12px;font-weight:600;margin-left:8px;">{len(links_html)} sale page(s)</span>'
            f'</summary>'
            f'<div style="padding:10px 12px;font-size:13px;border-top:1px solid #e5e7eb;">'
            f'{"".join(links_html)}'
            f'</div>'
            f'</details>'
        )

plain_lines.append("")
if retailer_cards:
    toc_links.append(
        '<a href="#retailer-sales" style="display:inline-block;margin:0 8px 8px 0;'
        'padding:6px 10px;background:#dbeafe;color:#1e40af;text-decoration:none;'
        'border-radius:6px;font-size:13px;font-weight:600;">'
        f'Retailer Sales ({len(retailer_cards)})</a>'
    )
    html_sections.append(
        '<section id="retailer-sales" style="margin:24px 0;">'
        '<h2 style="margin:0 0 10px;font-size:18px;color:#111827;border-bottom:2px solid #bfdbfe;padding-bottom:6px;">'
        'Live Retailer &amp; Brand Sales</h2>'
        f'{"".join(retailer_cards)}'
        '</section>'
    )

# ---------------------------------------------------------
# 2. REGINA GROCERY & MEAT SALES (Google Search + past week)
# ---------------------------------------------------------
grocery_cards = []
plain_lines.append("=== REGINA GROCERY & MEAT SALES ===")

for category, query in GROCERY_SEARCHES:
    params = {
        "engine": "google",
        "q": query,
        "location": "Regina, Saskatchewan, Canada",
        "gl": "ca",
        "hl": "en",
        "tbs": "qdr:w",  # Only results from the past week so flyers stay current
        "num": 6,
        "api_key": os.environ["SERPAPI_KEY"],
    }
    try:
        resp = requests.get(URL, params=params, timeout=20)
        resp.raise_for_status()
        organic = resp.json().get("organic_results", [])[:MAX_GROCERY_LINKS]
    except Exception as exc:
        plain_lines.append(f"• {category}: Error fetching ({exc})")
        continue

    if not organic:
        continue

    links_html = []
    for r in organic:
        title = r.get("title", category)
        link = r.get("link", "")
        snippet = r.get("snippet", "")
        if not link:
            continue
        plain_lines.append(f"• [{category}] {title}\n  {snippet}\n  Link: {link}")
        links_html.append(
            f'<div style="margin-bottom:8px;">'
            f'<a href="{html.escape(link)}" style="color:#15803d;font-weight:600;text-decoration:none;">'
            f'{html.escape(title)}</a>'
            f'<div style="color:#4b5563;font-size:12px;margin-top:2px;">{html.escape(snippet)}</div>'
            f'</div>'
        )

    if links_html:
