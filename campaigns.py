#!/usr/bin/env python3
"""Fetch and filter active AZAL campaigns, special-day sales, promo codes,
and verified conditional bank/card offers.

Pure Python stdlib (no extra dependencies). Any network/parse error in a source
is caught and recorded in sources_status so it never blocks the daily price card.
"""
import datetime as dt
import email.utils
import html
import re
import urllib.request
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
AZAL_TG_URL = "https://t.me/s/azerbaijanairlines"
GOOGLE_NEWS_RSS_URL = (
    "https://news.google.com/rss/search?q="
    "AZAL+(aksiya+OR+endirim+OR+promokod+OR+kampaniya+OR+"
    "%D1%81%D0%BA%D0%B8%D0%B4%D0%BA%D0%B8+OR+%D0%B0%D0%BA%D1%86%D0%B8%D1%8F+OR+"
    "%D1%80%D0%B0%D1%81%D0%BF%D1%80%D0%BE%D0%B4%D0%B0%D0%B6%D0%B0)+when:14d"
    "&hl=az&gl=AZ&ceid=AZ:az"
)

# Verified conditional offers for Moscow <-> Baku (NO Türkiye-only student discount).
# Offers with an expiry date are automatically hidden after that date.
CONDITIONAL_OFFERS = [
    {
        "id": "unibank-cashback",
        "title": "Unibank kartı ilə 5%-dək keşbek (yalnız AZAL)",
        "short_label": "Unibank",
        "details": (
            "Yalnız AZAL reysləri üçün: azal.az saytı və AZAL tətbiqində Unibank kartı ilə alışlara "
            "(kart növündən asılıdır). Digər aviaşirkətlərə, Aviasales və agentliklərə aid deyil."
        ),
        "expiry_label": "31 Mar 2027-dək",
        "expires": "2027-03-31",
        "url": "https://www.azal.az/az/journey/offers",
    },
    {
        "id": "abb-installment",
        "title": "ABB ilə hissə-hissə ödəniş (yalnız AZAL)",
        "short_label": "ABB",
        "details": (
            "Yalnız azal.az üzərindən AZAL biletlərinə: 100–8 000 AZN 2, 3 və ya 6 aya faizsiz bölünür "
            "(bank komissiyası tutulur, qiyməti azaltmır). Digər aviaşirkətlərə aid deyil."
        ),
        "expiry_label": "Şərtli təklif",
        "expires": None,
        "url": "https://www.azal.az/en/journey/offers/buynowpaylater/",
    },
    {
        "id": "ozon-miles",
        "title": "Ozon Travel mil proqramı (Ozon Travel alışları)",
        "short_label": "Ozon Travel",
        "details": "Ozon hesabı ilə millərin toplanması və istifadəsi tələb olunur.",
        "expiry_label": "1 May 2027-dək",
        "expires": "2027-05-01",
        "url": "https://docs.ozon.ru/legal/promo/ozon-travel/miles-program-adventure/",
    },
]

MONTH_MAP = {
    # Azerbaijani
    "yanvar": 1, "yan": 1,
    "fevral": 2, "fev": 2,
    "mart": 3, "mar": 3,
    "aprel": 4, "apr": 4,
    "may": 5,
    "iyun": 6, "iyn": 6,
    "iyul": 7, "iyl": 7,
    "avqust": 8, "avq": 8,
    "sentyabr": 9, "sen": 9,
    "oktyabr": 10, "okt": 10,
    "noyabr": 11, "noy": 11,
    "dekabr": 12, "dek": 12,
    # Russian
    "января": 1, "январь": 1,
    "февраля": 2, "февраль": 2,
    "марта": 3,
    "апреля": 4, "апрель": 4,
    "мая": 5, "май": 5,
    "июня": 6, "июнь": 6,
    "июля": 7, "июль": 7,
    "августа": 8, "август": 8,
    "сентября": 9, "сентябрь": 9,
    "октября": 10, "октябрь": 10,
    "ноября": 11, "ноябрь": 11,
    "декабря": 12, "декабрь": 12,
    # English
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3,
    "april": 4,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

MONTH_NAMES_RE = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))

SALE_KEYWORDS_RE = re.compile(
    r"(endirim|aksiya|kampaniya|promokod|promo[\s\-]?kod|promo[\s\-]?code|"
    r"sərfəli\s+cümə|qara\s+cümə|black\s+friday|черн[а-я]+\s+пятниц|"
    r"выгодн[а-я]+\s+пятниц|скидк|распродаж|акци[яию]|промокод|"
    r"discount|special\s+offer|flash\s+sale|\bsale\b|снизил[аи]?\s+цен|ucuzlaş)",
    re.IGNORECASE,
)

TICKET_CONTEXT_RE = re.compile(
    r"(bilet|aviabilet|uçuş|reys|tarif|%|flight|ticket|fare|авиабилет|билет|тариф|рейс)",
    re.IGNORECASE,
)

EXCLUDE_GENERAL_RE = re.compile(
    r"(unibank|keşbek|cashback|hissə-hissə|taksit|ozon|dafar|"
    r"bulvar\s+möcüzəsi|yarmarka|stend|interaktiv\s+oyun|"
    r"aviasiya\s+gün|katastrof|крушени|авиакатастроф|погибш|"
    r"наград|mükafat|престижн|четверк|рейтинг|книг[еа]|котлер|"
    r"приостановил|dayandırdı|непогод|мальдив|maldiv)",
    re.IGNORECASE,
)

STUDENT_RE = re.compile(r"(tələbə|telebe|student|студент)", re.IGNORECASE)
TURKEY_RE = re.compile(r"(türkiyə|turkiye|turkey|турци)", re.IGNORECASE)
OTHER_COUNTRY_ONLY_RE = re.compile(
    r"(из\s+(шести\s+)?городов\s+казахстана|qazaxıstandan\s+olan\s+reys|"
    r"yalnız\s+türkiyə|only\s+(to|from)\s+t[uü]rkiye)",
    re.IGNORECASE,
)

PROMO_CODE_RE = re.compile(
    r"(?:promokod|promo[\s\-]?kod|promo[\s\-]?code|промокод)\s*[:\-–—]?\s*[\"'«“]?([A-Z0-9][A-Z0-9_-]{3,19})[\"'»”]?",
    re.IGNORECASE,
)

BOOKING_LINE_RE = re.compile(
    r"(?:satış\s+tarix|bron\s+tarix|alış\s+tarix|sales?\s+period|booking\s+period|"
    r"период\s+продаж|даты\s+продаж|kampaniya\s+müddət)[^\n]{0,120}",
    re.IGNORECASE,
)

TRAVEL_LINE_RE = re.compile(
    r"(?:uçuş\s+tarix|səyahət\s+tarix|travel\s+period|flight\s+dates?|"
    r"период\s+перелет|даты\s+перелет|даты\s+вылет)[^\n]{0,120}",
    re.IGNORECASE,
)


def _http_get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _clean_html(raw: str) -> str:
    txt = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = html.unescape(txt)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in txt.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _extract_dates_in_text(text: str, ref_date: dt.date) -> list[dt.date]:
    """Extract explicit calendar dates (DD Month [YYYY] or DD.MM.YYYY) from text."""
    found: list[dt.date] = []
    pat1 = re.compile(
        rf"(?:\d{{1,2}}\s*[-–—]\s*)?(\d{{1,2}})\s+({MONTH_NAMES_RE})(?:\s+(20\d{{2}}))?",
        re.IGNORECASE,
    )
    for m in pat1.finditer(text):
        day = int(m.group(1))
        month = MONTH_MAP.get(m.group(2).lower())
        year = int(m.group(3)) if m.group(3) else ref_date.year
        if not month or day < 1 or day > 31:
            continue
        if not m.group(3) and ref_date.month >= 10 and month <= 3:
            year = ref_date.year + 1
        try:
            found.append(dt.date(year, month, day))
        except ValueError:
            pass

    for m in re.finditer(r"(\d{1,2})\.(\d{2})\.(20\d{2})", text):
        try:
            found.append(dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError:
            pass
    return found


def _extract_sale_end_date(text: str, pub_date: dt.date) -> dt.date | None:
    """Try to find the booking/sale end date (ignoring travel dates when clearly separated)."""
    bm = BOOKING_LINE_RE.search(text)
    if bm:
        dates = _extract_dates_in_text(bm.group(0), pub_date)
        if dates:
            return max(dates)

    non_travel_lines = [ln for ln in text.splitlines() if not TRAVEL_LINE_RE.search(ln)]
    body = "\n".join(non_travel_lines)
    until_pat = re.compile(
        rf"(?:(\d{{1,2}})\s+({MONTH_NAMES_RE})(?:\s+(20\d{{2}}))?(?:-?(?:c[iıuü]|d[əa]|n[iı])?\s*ilədək|(?:-)?dək|(?:-)?d[əa]k)|"
        rf"(?:до|until|till|through)\s+(\d{{1,2}})\s+({MONTH_NAMES_RE})(?:\s+(20\d{{2}}))?)",
        re.IGNORECASE,
    )
    dates = []
    for m in until_pat.finditer(body):
        dates.extend(_extract_dates_in_text(m.group(0), pub_date))
    if dates:
        return max(dates)

    if re.search(r"(əlavə\s+bir\s+gün|ещё\s+на\s+один\s+день|extended\s+by\s+one\s+(more\s+)?day)", body, re.IGNORECASE):
        return pub_date + dt.timedelta(days=1)

    return None


def _is_relevant_sale(text: str, pub_date: dt.date, today: dt.date) -> bool:
    if not text:
        return False
    if STUDENT_RE.search(text) and TURKEY_RE.search(text):
        return False
    if OTHER_COUNTRY_ONLY_RE.search(text):
        return False
    if EXCLUDE_GENERAL_RE.search(text):
        return False
    if not SALE_KEYWORDS_RE.search(text):
        return False
    if not TICKET_CONTEXT_RE.search(text):
        return False

    sale_end = _extract_sale_end_date(text, pub_date)
    if sale_end is not None:
        return sale_end >= today

    age_days = (today - pub_date).days
    return -1 <= age_days <= 10


def _build_sale_item(text: str, url: str, pub_date: dt.date, source: str) -> dict:
    first_line = text.splitlines()[0].strip()
    title = first_line if len(first_line) <= 95 else first_line[:92].rstrip() + "…"

    pm = PROMO_CODE_RE.search(text)
    promo_code = pm.group(1).upper() if pm else None
    if promo_code in {"ILƏ", "ILE", "UCUN", "ÜÇÜN", "AZAL", "WITH", "CODE", "NONE"}:
        promo_code = None

    bm = BOOKING_LINE_RE.search(text)
    booking_dates = bm.group(0).strip(" .•-") if bm else None

    tm = TRAVEL_LINE_RE.search(text)
    travel_dates = tm.group(0).strip(" .•-") if tm else None

    return {
        "title": title,
        "promo_code": promo_code,
        "booking_dates": booking_dates,
        "travel_dates": travel_dates,
        "source": source,
        "url": url,
        "published": pub_date.isoformat(),
    }


def parse_telegram_html(html_body: str, today: dt.date) -> tuple[list[dict], int]:
    blocks = html_body.split('<div class="tgme_widget_message_wrap')
    checked = max(0, len(blocks) - 1)
    sales: list[dict] = []
    for blk in blocks[1:]:
        post_m = re.search(r'data-post="([^"]+)"', blk)
        dt_m = re.search(r'datetime="(\d{4}-\d{2}-\d{2})', blk)
        txt_m = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>', blk)
        if not post_m or not dt_m or not txt_m:
            continue
        pub_date = dt.date.fromisoformat(dt_m.group(1))
        text = _clean_html(txt_m.group(1))
        if _is_relevant_sale(text, pub_date, today):
            url = f"https://t.me/{post_m.group(1)}"
            sales.append(_build_sale_item(text, url, pub_date, "AZAL Telegram"))
    sales.sort(key=lambda x: x["published"], reverse=True)
    return sales, checked


def parse_google_news_rss(xml_body: str, today: dt.date) -> tuple[list[dict], int]:
    root = ET.fromstring(xml_body)
    items = root.findall(".//item")
    checked = len(items)
    sales: list[dict] = []
    for it in items:
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub_raw = (it.findtext("pubDate") or "").strip()
        if not title or not link:
            continue
        try:
            pub_dt = email.utils.parsedate_to_datetime(pub_raw)
            pub_date = pub_dt.date()
        except Exception:
            continue
        if (today - pub_date).days > 14:
            continue
        if not re.search(r"(azal|azerbaijan\s+airlines|azərbaycan\s+hava\s+yolları)", title, re.IGNORECASE):
            continue
        if _is_relevant_sale(title, pub_date, today):
            sales.append(_build_sale_item(title, link, pub_date, "Google News"))
    sales.sort(key=lambda x: x["published"], reverse=True)
    return sales, checked


def active_conditional_offers(today: dt.date) -> list[dict]:
    out = []
    for offer in CONDITIONAL_OFFERS:
        exp = offer.get("expires")
        if exp and today > dt.date.fromisoformat(exp):
            continue
        out.append(dict(offer))
    return out


def fetch_campaigns(today: dt.date | None = None) -> dict:
    if today is None:
        today = dt.date.today()

    sources_status = {
        "azal_telegram": {"ok": False, "checked": 0, "error": None},
        "google_news": {"ok": False, "checked": 0, "error": None},
    }
    tg_sales: list[dict] = []
    gn_sales: list[dict] = []

    try:
        tg_html = _http_get(AZAL_TG_URL, timeout=15)
        tg_sales, checked = parse_telegram_html(tg_html, today)
        sources_status["azal_telegram"] = {"ok": True, "checked": checked, "error": None}
    except Exception as e:
        sources_status["azal_telegram"]["error"] = str(e)

    try:
        gn_xml = _http_get(GOOGLE_NEWS_RSS_URL, timeout=15)
        gn_sales, checked = parse_google_news_rss(gn_xml, today)
        sources_status["google_news"] = {"ok": True, "checked": checked, "error": None}
    except Exception as e:
        sources_status["google_news"]["error"] = str(e)

    active_sales = list(tg_sales[:3])
    seen_titles = {s["title"].lower()[:40] for s in active_sales}
    for s in gn_sales:
        if len(active_sales) >= 3:
            break
        key = s["title"].lower()[:40]
        if key not in seen_titles and not tg_sales:
            active_sales.append(s)
            seen_titles.add(key)

    return {
        "checked_at": dt.datetime.now().isoformat(timespec="minutes"),
        "active_sales": active_sales,
        "conditional_offers": active_conditional_offers(today),
        "sources_status": sources_status,
        "azal_telegram_url": AZAL_TG_URL,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(fetch_campaigns(), ensure_ascii=False, indent=2))
