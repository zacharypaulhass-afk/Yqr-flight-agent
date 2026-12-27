import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests

URL = "https://serpapi.com/search.json"

# 1. Brand / Retailer sitewide sales (Google Search engine)
RETAILER_SALES = [
    ("Adidas Canada", "site:adidas.ca sale OR outlet OR clearance OR promo code"),
    ("Nike Canada", "site:nike.com/ca sale OR clearance OR promo"),
    ("Sport Chek", "site:sportchek.ca sale OR clearance OR boxing week"),
    ("Best Buy Canada", "site:bestbuy.ca sale OR clearance OR top deals"),
    ("Canadian Tire", "site:canadiantire.ca clearance OR weekly deals OR sale"),
    ("Costco Canada", "site:costco.ca warehouse savings OR online offers"),
    ("Home Depot Canada", "site:homedepot.ca savings OR clearance OR special buy"),
]

# 2. Regina Grocery & Meat Sales (Google Search + past week flyers)
GROCERY_SEARCHES = [
    ("Meat & BBQ Specials (Regina)", "Regina flyer beef steak tri tip chicken thighs ribs pork sale"),
    ("Real Canadian Superstore & No Frills", 'Regina Superstore OR "No Frills" weekly flyer meat grocery deals'),
    ("Costco Regina Warehouse Deals", "Costco Regina weekly deals meat grocery savings"),
    ("Sobeys, Safeway & Co-op", "Regina Sobeys OR Safeway OR Co-op weekly flyer meat grocery sale"),
    ("FreshCo, Save-On-Foods & Walmart", 'Regina FreshCo OR "Save-On-Foods" OR Walmart grocery flyer deals'),
    ("Specific Grocery Staples", "Regina grocery flyer cheese butter bacon coffee eggs produce sale"),
]

# 3. Individual product searches (Google Shopping engine)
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
            return
