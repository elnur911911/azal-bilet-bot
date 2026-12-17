#!/usr/bin/env python3
"""Renders the AZAL ticket table PNG and posts it with clickable links to Telegram."""
import html, json, os, re, sys, subprocess, urllib.request
from datetime import datetime

CHAT_ID = "-5040479147"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(BASE_DIR, "azal_daily_result.json")
PNG_PATH = os.path.join(BASE_DIR, "latest_card.png")
MAX_CAPTION_CHARS = 1024

MONTHS_AZ = {
    1: "Yan", 2: "Fev", 3: "Mar", 4: "Apr", 5: "May", 6: "İyn",
    7: "İyl", 8: "Avq", 9: "Sen", 10: "Okt", 11: "Noy", 12: "Dek"
}

def fmt_rub(val):
    return f"{int(val):,}".replace(",", " ") + " ₽"

def fmt_date(iso_date):
    dt = datetime.strptime(iso_date, "%Y-%m-%d")
    return f"{dt.day} {MONTHS_AZ[dt.month]}"

def plain_len(html_text):
    """Telegram counts the 1024-char caption limit on parsed plain text (without HTML tags)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", html_text)))

def build_caption(data):
    lines = ["✈️ <b>AZAL (J2) · Moskva ↔ Bakı ən ucuz biletlər</b>", ""]
    for key, label in [("MOW-GYD", "🔵 <b>Moskva → Bakı</b>"), ("GYD-MOW", "🟢 <b>Bakı → Moskva</b>")]:
        rows = data.get("directions", {}).get(key, [])[:5]
        if not rows:
            continue
        lines.append(label)
        for r in rows:
            f = r["flights"][0]
            p, seller = f["nobag"][0]
            d = fmt_date(r["date"])
            url = r["url"]
            flag = " 🔥" if r.get("is_discount_moment") else ""
            lines.append(f'• <a href="{url}">{d} — {fmt_rub(p)} ({html.escape(seller)})</a>{flag}')
        lines.append("")

    # Campaigns & source links (added only while staying strictly <= 1024 parsed chars)
    campaigns = data.get("campaigns") or {}
    active_sales = campaigns.get("active_sales") or []
    cond_offers = campaigns.get("conditional_offers") or []
    tg_url = campaigns.get("azal_telegram_url") or "https://t.me/s/azerbaijanairlines"

    extra_lines = []
    if active_sales:
        s0 = active_sales[0]
        title = s0.get("title", "AZAL kampaniyası")
        if len(title) > 70:
            title = title[:67].rstrip() + "…"
        promo = f' (Kod: <b>{html.escape(s0["promo_code"])}</b>)' if s0.get("promo_code") else ""
        extra_lines.append(f'🎁 <b>Kampaniya:</b> <a href="{s0["url"]}">{html.escape(title)}</a>{promo}')
    else:
        extra_lines.append(f'🎁 <b>Kampaniya:</b> Hazırda ümumi AZAL aksiyası yoxdur (<a href="{tg_url}">AZAL Telegram</a>).')

    src_links = [f'<a href="{o["url"]}">{html.escape(o.get("short_label") or o["title"])}</a>' for o in cond_offers if o.get("url")]
    if src_links:
        extra_lines.append("💳 <b>Şərtli təkliflər:</b> " + " · ".join(src_links))

    footer_line = "<i>Qiymətlər 1 sərnişin, birtərəfli (baqajsız) üçündür.</i>"

    base = "\n".join(lines).strip()
    parts = [base]
    for ln in extra_lines:
        cand = "\n".join(parts + ["", ln]) if len(parts) == 1 else "\n".join(parts + [ln])
        if plain_len(cand + "\n" + footer_line) <= MAX_CAPTION_CHARS:
            if len(parts) == 1:
                parts.append("")
            parts.append(ln)
    if plain_len("\n".join(parts + [footer_line])) <= MAX_CAPTION_CHARS:
        parts.append(footer_line)

    return "\n".join(parts).strip()

def send_photo(token, chat_id, photo_path, caption):
    import uuid
    boundary = uuid.uuid4().hex
    parts = []
    def add_field(name, value):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8"))
    add_field("chat_id", str(chat_id))
    add_field("caption", caption)
    add_field("parse_mode", "HTML")

    with open(photo_path, "rb") as f:
        img_bytes = f.read()
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="azal_tickets.png"\r\nContent-Type: image/png\r\n\r\n'.encode("utf-8")
        + img_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

def main():
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("AZAL_TELEGRAM_BOT_TOKEN", "")
    if not dry_run and not token:
        raise SystemExit("Missing AZAL_TELEGRAM_BOT_TOKEN env var")
    venv_py = sys.executable
    subprocess.run([venv_py, os.path.join(BASE_DIR, "render_card.py"), JSON_PATH, PNG_PATH], check=True)
    data = json.load(open(JSON_PATH, encoding="utf-8"))
    caption = build_caption(data)
    print("Caption plain length:", plain_len(caption), "raw HTML length:", len(caption))
    if dry_run:
        print("--- CAPTION (DRY RUN) ---")
        print(caption)
        return
    res = send_photo(token, CHAT_ID, PNG_PATH, caption)
    print("Telegram sendPhoto ok:", res.get("ok"), "message_id:", res.get("result", {}).get("message_id"))

if __name__ == "__main__":
    main()
