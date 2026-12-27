REDTAG_SEARCHES = [
    ("RedTag All-Inclusive (Regina)", 'site:redtag.ca/vacation-packages/all-inclusive-vacations/regina/'),
    ("RedTag Regina Deals", 'site:redtag.ca/deals/regina/ "All Inclusive"'),
    ("RedTag Regina Exclusives", 'site:redtag.ca/exclusive-deals/regina/ "All Inclusive"'),
    ("RedTag Regina Under $999", 'site:redtag.ca/vacation-packages/vacations-under-999/regina/'),
    ("RedTag Regina Cancun", 'site:redtag.ca/vacation-packages/regina/cancun-vacations/ "All Inclusive"'),
    ("RedTag Regina Riviera Maya", 'site:redtag.ca/deals/regina/riviera-maya/ "All Inclusive"'),
]

OTHER_HUBS = (
    "toronto", "yyz", "vancouver", "yvr", "calgary", "yyc",
    "edmonton", "yeg", "montreal", "yul", "winnipeg", "ywg", "ottawa", "yow",
)

PP_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})*)\s*(?:CAD\s*)?PP", re.IGNORECASE)
DAYS_RE = re.compile(r"\b(7|8)\s*(?:or\s*(7|8)\s*)?days?\b", re.IGNORECASE)


def is_regina_only(title, link, snippet):
    link_l = (link or "").lower()
    text_l = f"{title} {snippet}".lower()
    has_regina = ("/regina/" in link_l) or ("regina to " in text_l) or ("from regina" in text_l) or ("yqr" in text_l)
    if not has_regina:
        return False
    # Reject pages/snippets that explicitly advertise another departure city unless Regina is the stated origin
    if "regina to " not in text_l and "/regina/" not in link_l:
        if any(h in text_l for h in OTHER_HUBS):
            return False
    return True


def parse_redtag_result(title, link, snippet, guests=GUESTS, max_total_cad=MAX_SOUTH_CAD):
    if not is_regina_only(title, link, snippet):
        return None

    blob = f"{title} {snippet}"
    lower = blob.lower()
    if "all inclusive" not in lower and "vacations-under-999" not in (link or "").lower():
        return None

    days_match = DAYS_RE.search(blob)
    days_label = days_match.group(0) if days_match else "7-8d?"

    pp_matches = [int(m.replace(",", "")) for m in PP_RE.findall(blob)]
    pp_price = min(pp_matches) if pp_matches else extract_cad(blob)

    total_est = (pp_price * guests) if pp_price else None
    if total_est is not None and total_est > max_total_cad:
        return None

    return {
        "title": title,
        "link": link,
        "snippet": snippet,
        "days": days_label,
        "pp": pp_price,
        "total_est": total_est,
    }


def fetch_redtag_packages():
    seen, cards, plain = set(), [], ["=== REDTAG.CA REGINA-ONLY ALL-INCLUSIVE (7-8 DAYS) ==="]
    for label, q in REDTAG_SEARCHES:
        try:
            rows = api_get({
                "engine": "google",
                "q": q,
                "location": "Regina, Saskatchewan, Canada",
                "gl": "ca",
                "hl": "en",
                "num": 8,
                "api_key": KEY,
            }).get("organic_results", [])
        except Exception as exc:
            plain.append(f"- {label}: Error {exc}")
            continue

        matched = []
        for row in rows:
            link = row.get("link", "")
            if not link or link in seen:
                continue
            parsed = parse_redtag_result(row.get("title", label), link, row.get("snippet", ""))
            if parsed:
                seen.add(link)
                matched.append(parsed)

        matched.sort(key=lambda x: x["total_est"] if x["total_est"] is not None else 999999)
        for m in matched[:4]:
            price_tag = (
                f"${m['pp']:,} PP (~${m['total_est']:,} for {GUESTS})"
                if m["pp"] and GUESTS > 1
                else (f"${m['pp']:,} PP" if m["pp"] else "Check site")
            )
            plain.append(f"- [{label}] {m['title']} | {m['days']} | {price_tag}\n  {m['link']}")

        if matched:
            lis = []
            for m in matched[:4]:
                pp_text = f"${m['pp']:,} PP" if m["pp"] else "Check site"
                lis.append(
                    f'<li><a href="{html.escape(m["link"])}">{html.escape(m["title"])}</a> '
                    f'<b>({html.escape(m["days"])}, {html.escape(pp_text)})</b>'
                    f'<br><small>{html.escape(m["snippet"])}</small></li>'
                )
            cards.append(f'<details open><summary><b>{html.escape(label)}</b> ({len(matched)})</summary><ul>{"".join(lis)}</ul></details>')

    section_html = (
        f'<section><h2>RedTag Regina-Only All-Inclusive (7-8 Days, &le;${MAX_SOUTH_CAD:,})</h2>'
        f'{"".join(cards) or "<p>No Regina-only RedTag packages matched under your cap today.</p>"}</section>'
    )
    return "\n".join(plain), section_html
