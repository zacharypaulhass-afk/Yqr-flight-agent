import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests

URL = "https://serpapi.com/search.json"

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


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


seen_links = set()
plain_lines = ["Canadian Retailer & Amazon Deals Digest\n"]
toc_links = []
html_sections = []

for section_title, query in SEARCHES:
    section_id = slugify(section_title)
    params = {
        "engine": "google_shopping",
        "q": query,
        "location": "Regina, Saskatchewan, Canada",
        "gl": "ca",
        "hl": "en",
        "num": 20,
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

    toc_links.append(
        f'<a href="#{section_id}" style="display:inline-block;margin:0 8px 8px 0;'
        f'padding:6px 10px;background:#f3f4f6;color:#1f2937;text-decoration:none;'
        f'border-radius:6px;font-size:13px;font-weight:600;">'
        f'{html.escape(section_title)} ({len(picked)})</a>'
    )

    plain_lines.append(f"=== {section_title.upper()} ===")
    if not picked:
        plain_lines.append("No items found right now.\n")
        html_sections.append(
            f'<section id="{section_id}" style="margin:24px 0;">'
            f'<h2 style="margin:0 0 8px;font-size:18px;color:#111827;border-bottom:2px solid #e5e7eb;padding-bottom:6px;">'
            f'{html.escape(section_title)}</h2>'
            f'<p style="color:#6b7280;font-size:14px;">No items found right now.</p>'
            f'</section>'
        )
        continue

    cards_html = []
    for idx, (_, item, link) in enumerate(picked):
        seen_links.add(link)
        title = item.get("title", "Unknown Item")
        short_title = title if len(title) <= 68 else title[:65].rstrip() + "..."
        price = item.get("price", "N/A")
        old_price = item.get("extracted_old_price")
        current_val = item.get("extracted_price")
        source = item.get("source", "Retailer")
        rating = item.get("rating")
        reviews = item.get("reviews")
        delivery = item.get("delivery", "")

        discount_badge = ""
        discount_plain = ""
        if old_price and current_val and old_price > current_val:
            pct = round((old_price - current_val) / old_price * 100)
            discount_plain = f" (Was ${old_price:.2f}, -{pct}%)"
            discount_badge = (
                f'<span style="background:#dcfce7;color:#166534;padding:2px 6px;'
                f'border-radius:4px;font-size:12px;font-weight:700;margin-left:6px;">-{pct}%</span>'
            )
        elif old_price:
            discount_plain = f" (Was ${old_price})"

        plain_lines.append(
            f"• {title}\n"
            f"  Price: {price}{discount_plain} at {source}\n"
            f"  Link: {link}"
        )

        meta_bits = [f"<strong>Store:</strong> {html.escape(source)}"]
        if old_price:
            meta_bits.append(f"<strong>Original Price:</strong> ${old_price:.2f}" if isinstance(old_price, (int, float)) else f"<strong>Original Price:</strong> ${html.escape(str(old_price))}")
        if rating:
            review_str = f" ({reviews} reviews)" if reviews else ""
            meta_bits.append(f"<strong>Rating:</strong> {rating}/5{review_str}")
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
            f'{discount_badge}'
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
    <p style="margin:0 0 14px;font-size:13px;color:#6b7280;">Localized for Regina, SK &bull; Tap any heading below to jump, or expand a deal card for store, rating, and link details.</p>
    <div style="margin-bottom:8px;">{"".join(toc_links)}</div>
    {"".join(html_sections)}
  </div>
</body>
</html>
"""

msg = EmailMessage()
msg["Subject"] = "Canadian Retail & Amazon Deals Alert"
msg["From"] = os.environ["EMAIL_USER"]
msg["To"] = os.environ["EMAIL_USER"]
msg.set_content("\n".join(plain_lines))
msg.add_alternative(html_body, subtype="html")

with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
    smtp.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASS"])
    smtp.send_message(msg)
