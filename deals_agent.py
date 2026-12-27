import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests

URL = "https://serpapi.com/search.json"

# Brand / Retailer sitewide sales (uses standard Google Search engine)
RETAILER_SALES = [
    ("Adidas Canada", "site:adidas.ca sale OR outlet OR clearance OR promo code"),
    ("Nike Canada", "site:nike.com/ca sale OR clearance OR promo"),
    ("Sport Chek", "site:sportchek.ca sale OR clearance OR boxing week"),
    ("Best Buy Canada", "site:bestbuy.ca sale OR clearance OR top deals"),
    ("Canadian Tire", "site:canadiantire.ca clearance OR weekly deals OR sale"),
    ("Costco Canada", "site:costco.ca warehouse savings OR online offers"),
    ("Home Depot Canada", "site:homedepot.ca savings OR clearance OR special buy"),
]

# Individual product searches (uses Google Shopping engine)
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
plain_lines = ["Canadian Retailer & Amazon Deals Digest\n"]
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
# 2. PRODUCT DEALS (Google Shopping engine)
# ---------------------------------------------------------
for section_title, query in SEARCHES:
    section_id = slugify(section_title)
    params = {
        "engine": "google_shopping",
        "q": query,
        "location": "Regina, Saskatchewan, Canada",
        "gl": "ca",
        "hl": "en",
        "num": 40,
        "api_key": os.environ["SERPAPI_KEY"],
    }

    try:
        resp = requests.get(URL, params=params, timeout=20)
        resp.raise_for_status()
        raw_results = resp.json().get("shopping_results", [])
    except Exception as exc:
        err_text = html.escape(str(exc))
        plain_lines.append(f"=== {section_title.upper()} ===\nError fetching deals: {exc}\n")
        html_sections.append(
            f'<section id="{section_id}" style="margin:24px 0;">'
            f'<h2 style="margin:0 0 8px;font-size:18px;color:#111827;border-bottom:2px solid #e5e7eb;padding-bottom:6px;">'
            f'{html.escape(section_title)}</h2>'
            f'<p style="color:#b91c1c;font-size:14px;">Error fetching deals: {err_text}</p>'
            f'</section>'
        )
        continue

    qualified = []
    for item in raw_results:
        link = item.get("product_link") or item.get("link", "")
        if not link or link in seen_links:
            continue

        old_price = item.get("extracted_old_price")
        current_val = item.get("extracted_price")
        reviews_count = parse_reviews(item.get("reviews"))

        pct_off = 0
        if (
            isinstance(old_price, (int, float))
            and isinstance(current_val, (int, float))
            and old_price > current_val > 0
        ):
            pct_off = round((old_price - current_val) / old_price * 100)

        is_big_discount = pct_off >= MIN_DISCOUNT_PCT
        is_popular = reviews_count >= MIN_REVIEWS

        if not (is_big_discount or is_popular):
            continue

        source = item.get("source", "Retailer")
        is_preferred = any(store in source.lower() for store in PREFERRED_STORES)

        score = (
            (100 if (is_big_discount and is_popular) else 0)
            + (pct_off if is_big_discount else 0)
            + (10 if is_preferred else 0)
            + min(reviews_count / 1000, 20)
        )
        qualified.append((score, pct_off, reviews_count, is_big_discount, is_popular, item, link))

    qualified.sort(key=lambda x: x[0], reverse=True)
    picked = qualified[:MAX_PER_SECTION]

    toc_links.append(
        f'<a href="#{section_id}" style="display:inline-block;margin:0 8px 8px 0;'
        f'padding:6px 10px;background:#f3f4f6;color:#1f2937;text-decoration:none;'
        f'border-radius:6px;font-size:13px;font-weight:600;">'
        f'{html.escape(section_title)} ({len(picked)})</a>'
    )

    plain_lines.append(f"=== {section_title.upper()} ===")
    if not picked:
        plain_lines.append("No items matched >=40% off or high-traffic filter right now.\n")
        html_sections.append(
            f'<section id="{section_id}" style="margin:24px 0;">'
            f'<h2 style="margin:0 0 8px;font-size:18px;color:#111827;border-bottom:2px solid #e5e7eb;padding-bottom:6px;">'
            f'{html.escape(section_title)}</h2>'
            f'<p style="color:#6b7280;font-size:14px;">No items matched &ge;{MIN_DISCOUNT_PCT}% off or popular ({MIN_REVIEWS:,}+ reviews) right now.</p>'
            f'</section>'
        )
        continue

    cards_html = []
    for idx, (_, pct_off, reviews_count, is_big_discount, is_popular, item, link) in enumerate(picked):
        seen_links.add(link)
        title = item.get("title", "Unknown Item")
        short_title = title if len(title) <= 68 else title[:65].rstrip() + "..."
        price = item.get("price", "N/A")
        old_price = item.get("extracted_old_price")
        source = item.get("source", "Retailer")
        rating = item.get("rating")
        delivery = item.get("delivery", "")

        badges_html = []
        tags_plain = []

        if pct_off > 0:
            badges_html.append(
                f'<span style="background:#dcfce7;color:#166534;padding:2px 6px;'
                f'border-radius:4px;font-size:12px;font-weight:700;margin-left:6px;">-{pct_off}%</span>'
            )
            tags_plain.append(f"-{pct_off}%")

        if is_popular:
            badges_html.append(
                f'<span style="background:#fef3c7;color:#92400e;padding:2px 6px;'
                f'border-radius:4px;font-size:12px;font-weight:700;margin-left:6px;">&#128293; {reviews_count:,} reviews</span>'
            )
            tags_plain.append(f"Popular: {reviews_count:,} reviews")

        tag_suffix = f" [{' | '.join(tags_plain)}]" if tags_plain else ""
        old_str = f" (Was ${old_price:.2f})" if isinstance(old_price, (int, float)) else ""

        plain_lines.append(
            f"• {title}\n"
            f"  Price: {price}{old_str}{tag_suffix} at {source}\n"
            f"  Link: {link}"
        )

        meta_bits = [f"<strong>Store:</strong> {html.escape(source)}"]
        if isinstance(old_price, (int, float)):
            meta_bits.append(f"<strong>Original Price:</strong> ${old_price:.2f}")
        elif old_price:
            meta_bits.append(f"<strong>Original Price:</strong> ${html.escape(str(old_price))}")
        if rating:
            review_str = f" ({reviews_count:,} reviews)" if reviews_count else ""
            meta_bits.append(f"<strong>Rating:</strong> {rating}/5{review_str}")
        elif reviews_count:
            meta_bits.append(f"<strong>Reviews:</strong> {reviews_count:,}")
        if delivery:
            meta_bits.append(f"<strong>Shipping:</strong> {html.escape(str(delivery))}")

        meta_html = "<br>".join(meta_bits)
        open_attr = " open" if idx == 0 else ""

        cards_html.append(
            f'<details{open_attr} style="margin:0 0 10px;border:1px solid #e5e7eb;'
            f'border-radius:8px;background:#ffffff;overflow:hidden;">'
            f'<summary style="cursor:pointer;padding:10px 12px;font-size:14px;'
            f'color:#111827;background:#f9fafb;list-style:none;">'
            f'<strong>{html.escape(short_title)}</strong>'
            f'<span style="color:#0f766e;font-weight:700;margin-left:6px;">{html.escape(str(price))}</span>'
            f'{"".join(badges_html)}'
            f'</summary>'
            f'<div style="padding:10px 12px;font-size:13px;color:#374151;line-height:1.5;'
            f'border-top:1px solid #e5e7eb;">'
            f'<div style="margin-bottom:6px;"><strong>Item:</strong> {html.escape(title)}</div>'
            f'<div style="margin-bottom:10px;">{meta_html}</div>'
            f'<a href="{html.escape(link)}" style="display:inline-block;padding:6px 12px;'
            f'background:#2563eb;color:#ffffff;text-decoration:none;border-radius:6px;'
            f'font-weight:600;font-size:13px;">View Deal</a>'
            f'</div>'
            f'</details>'
        )

    plain_lines.append("")
    html_sections.append(
        f'<section id="{section_id}" style="margin:24px 0;">'
        f'<h2 style="margin:0 0 10px;font-size:18px;color:#111827;border-bottom:2px solid #e5e7eb;padding-bottom:6px;">'
        f'{html.escape(section_title)}</h2>'
        f'{"".join(cards_html)}'
        f'</section>'
    )

html_body = f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Canadian Deals Digest</title>
</head>
<body style="margin:0;padding:16px;background:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
  <div style="max-width:680px;margin:0 auto;background:#ffffff;border-radius:10px;padding:20px;border:1px solid #e5e7eb;">
    <h1 style="margin:0 0 6px;font-size:22px;color:#111827;">Canadian Retail &amp; Amazon Deals</h1>
    <p style="margin:0 0 14px;font-size:13px;color:#6b7280;">Localized for Regina, SK &bull; Sitewide retailer sales + products <strong>&ge;{MIN_DISCOUNT_PCT}% off</strong> or <strong>popular ({MIN_REVIEWS:,}+ reviews)</strong>.</p>
    <div style="margin-bottom:8px;">{"".join(toc_links)}</div>
    {"".join(html_sections)}
  </div>
</body>
</html>
"""

msg = EmailMessage()
msg["Subject"] = f"Canadian Deals & Retailer Sales (≥{MIN_DISCOUNT_PCT}% Off or Popular)"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]
msg.set_content("\n".join(plain_lines))
msg.add_alternative(html_body, subtype="html")

with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
