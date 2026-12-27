import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests

API_URL = "https://serpapi.com/search.json"
LOCATION = "Regina, Saskatchewan, Canada"

RETAILER_SALES = [
    ("Adidas Canada", "site:adidas.ca sale OR outlet OR clearance OR promo code"),
    ("Nike Canada", "site:nike.com/ca sale OR clearance OR promo"),
    ("Sport Chek", "site:sportchek.ca sale OR clearance OR boxing week"),
    ("Best Buy Canada", "site:bestbuy.ca sale OR clearance OR top deals"),
    ("Canadian Tire", "site:canadiantire.ca clearance OR weekly deals OR sale"),
    ("Costco Canada", "site:costco.ca warehouse savings OR online offers"),
    ("Home Depot Canada", "site:homedepot.ca savings OR clearance OR special buy"),
]

GROCERY_SEARCHES = [
    ("Meat & BBQ Specials (Regina)", "Regina flyer beef steak tri tip chicken thighs ribs pork sale"),
    ("Superstore & No Frills", 'Regina Superstore OR "No Frills" weekly flyer meat grocery deals'),
    ("Costco Regina Warehouse", "Costco Regina weekly deals meat grocery savings"),
    ("Sobeys, Safeway & Co-op", "Regina Sobeys OR Safeway OR Co-op weekly flyer meat grocery sale"),
    ("FreshCo, Save-On-Foods & Walmart", 'Regina FreshCo OR "Save-On-Foods" OR Walmart grocery flyer deals'),
    ("Grocery Staples", "Regina grocery flyer cheese butter bacon coffee eggs produce sale"),
]

SHOPPING_SEARCHES = [
    ("Amazon & Online Electronics", "wireless headphones earbuds bluetooth speaker"),
    ("TVs, Monitors & Gaming", "4k smart tv gaming monitor mechanical keyboard"),
    ("Laptops, Tablets & Smart Home", "laptop tablet smart home thermostat security camera"),
    ("Kitchen & Small Appliances", "air fryer espresso machine blender instant pot"),
    ("Home, Tools & Outdoor", "cordless drill tool set vacuum cleaner pizza oven"),
    ("Seasonal & Clearance", "clearance electronics home kitchen canada"),
]

MAX_PER_SECTION = 8
MAX_RETAILER_LINKS = 2
MAX_GROCERY_LINKS = 3
MIN_DISCOUNT_PCT = 40
MIN_REVIEWS = 500
PREFERRED_STORES = ("amazon", "best buy", "costco", "canadian tire", "walmart")


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse_reviews(value):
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


def serpapi_get(params):
    resp = requests.get(API_URL, params=params, timeout=20)
    resp.raise_for_status()
    return resp.json()


def build_link_section(section_id, heading, toc_label, sources, max_links, tbs, accent):
    cards = []
    plain = ["=== " + heading.upper() + " ==="]

    if accent == "blue":
        border_color, summary_bg, badge_color, link_color, toc_bg, toc_color = (
            "#bfdbfe", "#eff6ff", "#1d4ed8", "#2563eb", "#dbeafe", "#1e40af"
        )
    else:
        border_color, summary_bg, badge_color, link_color, toc_bg, toc_color = (
            "#86efac", "#f0fdf4", "#15803d", "#15803d", "#dcfce7", "#166534"
        )

    for label, query in sources:
        params = {
            "engine": "google",
            "q": query,
            "location": LOCATION,
            "gl": "ca",
            "hl": "en",
            "num": 6,
            "api_key": os.environ["SERPAPI_KEY"],
        }
        if tbs:
            params["tbs"] = tbs

        try:
            data = serpapi_get(params)
            organic = data.get("organic_results", [])[:max_links]
        except Exception as exc:
            plain.append("- " + label + ": Error fetching (" + str(exc) + ")")
            continue

        links_html = []
        for row in organic:
            title = row.get("title", label)
            link = row.get("link", "")
            snippet = row.get("snippet", "")
            if not link:
                continue
            plain.append("- [" + label + "] " + title + "\n  " + snippet + "\n  Link: " + link)
            links_html.append(
                '<div style="margin-bottom:8px;">'
                '<a href="' + html.escape(link) + '" style="color:' + link_color + ';font-weight:600;text-decoration:none;">'
                + html.escape(title) + '</a>'
                '<div style="color:#4b5563;font-size:12px;margin-top:2px;">' + html.escape(snippet) + '</div>'
                '</div>'
            )

        if links_html:
            cards.append(
                '<details style="margin:0 0 8px;border:1px solid ' + border_color + ';border-radius:8px;background:#ffffff;overflow:hidden;">'
                '<summary style="cursor:pointer;padding:10px 12px;font-size:14px;color:#111827;background:' + summary_bg + ';list-style:none;">'
                '<strong>' + html.escape(label) + '</strong>'
                '<span style="color:' + badge_color + ';font-size:12px;font-weight:600;margin-left:8px;">'
                + str(len(links_html)) + ' link(s)</span>'
                '</summary>'
                '<div style="padding:10px 12px;font-size:13px;border-top:1px solid ' + border_color + ';">'
                + "".join(links_html) +
                '</div>'
                '</details>'
            )

    plain.append("")
    if not cards:
        return "", "\n".join(plain), ""

    toc_html = (
        '<a href="#' + section_id + '" style="display:inline-block;margin:0 8px 8px 0;'
        'padding:6px 10px;background:' + toc_bg + ';color:' + toc_color + ';text-decoration:none;'
        'border-radius:6px;font-size:13px;font-weight:600;">'
        + html.escape(toc_label) + " (" + str(len(cards)) + ")</a>"
    )
    section_html = (
        '<section id="' + section_id + '" style="margin:24px 0;">'
        '<h2 style="margin:0 0 10px;font-size:18px;color:#111827;border-bottom:2px solid ' + border_color + ';padding-bottom:6px;">'
        + html.escape(heading) + '</h2>'
        + "".join(cards) +
        '</section>'
    )
    return toc_html, "\n".join(plain), section_html


def main():
    seen_links = set()
    plain_lines = ["Canadian Retailer, Amazon & Regina Grocery Deals Digest\n"]
    toc_links = []
    html_sections = []

    toc_r, plain_r, sec_r = build_link_section(
        "retailer-sales",
        "Live Retailer & Brand Sales",
        "Retailer Sales",
        RETAILER_SALES,
        MAX_RETAILER_LINKS,
        None,
        "blue",
    )
    if sec_r:
        toc_links.append(toc_r)
        html_sections.append(sec_r)
    plain_lines.append(plain_r)

    toc_g, plain_g, sec_g = build_link_section(
        "regina-groceries",
        "Regina Grocery & Meat Sales",
        "Regina Groceries & Meat",
        GROCERY_SEARCHES,
        MAX_GROCERY_LINKS,
        "qdr:w",
        "green",
    )
    if sec_g:
        toc_links.append(toc_g)
        html_sections.append(sec_g)
    plain_lines.append(plain_g)

    for section_title, query in SHOPPING_SEARCHES:
        section_id = slugify(section_title)
        params = {
            "engine": "google_shopping",
            "q": query,
            "location": LOCATION,
            "gl": "ca",
            "hl": "en",
            "num": 40,
            "api_key": os.environ["SERPAPI_KEY"],
        }

        try:
            raw_results = serpapi_get(params).get("shopping_results", [])
        except Exception as exc:
            plain_lines.append("=== " + section_title.upper() + " ===\nError fetching deals: " + str(exc) + "\n")
            html_sections.append(
                '<section id="' + section_id + '" style="margin:24px 0;">'
                '<h2 style="margin:0 0 8px;font-size:18px;color:#111827;border-bottom:2px solid #e5e7eb;padding-bottom:6px;">'
                + html.escape(section_title) + '</h2>'
                '<p style="color:#b91c1c;font-size:14px;">Error fetching deals: ' + html.escape(str(exc)) + '</p>'
                '</section>'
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
            if isinstance(old_price, (int, float)) and isinstance(current_val, (int, float)) and old_price > current_val > 0:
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
            qualified.append((score, pct_off, reviews_count, is_popular, item, link))

        qualified.sort(key=lambda x: x[0], reverse=True)
        picked = qualified[:MAX_PER_SECTION]

        toc_links.append(
            '<a href="#' + section_id + '" style="display:inline-block;margin:0 8px 8px 0;'
            'padding:6px 10px;background:#f3f4f6;color:#1f2937;text-decoration:none;'
            'border-radius:6px;font-size:13px;font-weight:600;">'
            + html.escape(section_title) + " (" + str(len(picked)) + ")</a>"
        )

        plain_lines.append("=== " + section_title.upper() + " ===")
        if not picked:
            plain_lines.append("No items matched >=40% off or high-traffic filter right now.\n")
            html_sections.append(
                '<section id="' + section_id + '" style="margin:24px 0;">'
                '<h2 style="margin:0 0 8px;font-size:18px;color:#111827;border-bottom:2px solid #e5e7eb;padding-bottom:6px;">'
                + html.escape(section_title) + '</h2>'
                '<p style="color:#6b7280;font-size:14px;">No items matched &ge;' + str(MIN_DISCOUNT_PCT) + '% off or popular (' + f"{MIN_REVIEWS:,}" + '+ reviews) right now.</p>'
                '</section>'
            )
            continue

        cards_html = []
        for idx, (_, pct_off, reviews_count, is_popular, item, link) in enumerate(picked):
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
                    '<span style="background:#dcfce7;color:#166534;padding:2px 6px;'
                    'border-radius:4px;font-size:12px;font-weight:700;margin-left:6px;">-' + str(pct_off) + '%</span>'
                )
                tags_plain.append("-" + str(pct_off) + "%")
            if is_popular:
                badges_html.append(
                    '<span style="background:#fef3c7;color:#92400e;padding:2px 6px;'
                    'border-radius:4px;font-size:12px;font-weight:700;margin-left:6px;">&#128293; ' + f"{reviews_count:,}" + ' reviews</span>'
                )
                tags_plain.append("Popular: " + f"{reviews_count:,}" + " reviews")

            tag_suffix = " [" + " | ".join(tags_plain) + "]" if tags_plain else ""
            old_str = " (Was $" + f"{old_price:.2f}" + ")" if isinstance(old_price, (int, float)) else ""
            plain_lines.append("- " + title + "\n  Price: " + str(price) + old_str + tag_suffix + " at " + source + "\n  Link: " + link)

            meta_bits = ["<strong>Store:</strong> " + html.escape(source)]
            if isinstance(old_price, (int, float)):
                meta_bits.append("<strong>Original Price:</strong> $" + f"{old_price:.2f}")
            elif old_price:
                meta_bits.append("<strong>Original Price:</strong> $" + html.escape(str(old_price)))
            if rating:
                review_str = " (" + f"{reviews_count:,}" + " reviews)" if reviews_count else ""
                meta_bits.append("<strong>Rating:</strong> " + str(rating) + "/5" + review_str)
            elif reviews_count:
                meta_bits.append("<strong>Reviews:</strong> " + f"{reviews_count:,}")
            if delivery:
                meta_bits.append("<strong>Shipping:</strong> " + html.escape(str(delivery)))

            open_attr = " open" if idx == 0 else ""
            cards_html.append(
                '<details' + open_attr + ' style="margin:0 0 10px;border:1px solid #e5e7eb;border-radius:8px;background:#ffffff;overflow:hidden;">'
                '<summary style="cursor:pointer;padding:10px 12px;font-size:14px;color:#111827;background:#f9fafb;list-style:none;">'
                '<strong>' + html.escape(short_title) + '</strong>'
                '<span style="color:#0f766e;font-weight:700;margin-left:6px;">' + html.escape(str(price)) + '</span>'
                + "".join(badges_html) +
                '</summary>'
                '<div style="padding:10px 12px;font-size:13px;color:#374151;line-height:1.5;border-top:1px solid #e5e7eb;">'
                '<div style="margin-bottom:6px;"><strong>Item:</strong> ' + html.escape(title) + '</div>'
                '<div style="margin-bottom:10px;">' + "<br>".join(meta_bits) + '</div>'
                '<a href="' + html.escape(link) + '" style="display:inline-block;padding:6px 12px;'
                'background:#2563eb;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:600;font-size:
