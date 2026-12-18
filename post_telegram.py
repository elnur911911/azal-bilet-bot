#!/usr/bin/env python3
"""Renders 3 ticket cards (top verified + 2x 90-day calendars) and posts them as a Telegram album."""
import html, json, os, re, sys, subprocess, urllib.request, uuid
from datetime import datetime

CHAT_ID = "-5040479147"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(BASE_DIR, "azal_daily_result.json")
CARD_PATHS = [
    os.path.join(BASE_DIR, "card_2_cal_mow_gyd.png"),  # daily list, Moskva -> Bakı, 19 Dek ... 18 Mar
    os.path.join(BASE_DIR, "card_3_cal_gyd_mow.png"),  # daily list, Bakı -> Moskva
    os.path.join(BASE_DIR, "card_1_top.png"),          # seller comparison and campaigns
]
MAX_CAPTION_CHARS = 1024

MONTHS_AZ = {
    1: "Yan", 2: "Fev", 3: "Mar", 4: "Apr", 5: "May", 6: "İyn",
    7: "İyl", 8: "Avq", 9: "Sen", 10: "Okt", 11: "Noy", 12: "Dek",
}

def fmt_rub(val):
    return f"{int(round(val)):,}".replace(",", " ") + " ₽"

def fmt_date(iso_date):
    dt = datetime.strptime(iso_date, "%Y-%m-%d")
    return f"{dt.day} {MONTHS_AZ[dt.month]}"

def plain_len(html_text):
    """Telegram counts the 1024-char caption limit on parsed plain text (without HTML tags)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", html_text)))

def build_caption(data):
    lines = ["✈️ <b>Moskva ↔ Bakı · Ən ucuz biletlər (Bütün aviaşirkətlər · VKO / DME)</b>", ""]
    for key, label in [("MOW-GYD", "🔵 <b>Moskva → Bakı</b>"), ("GYD-MOW", "🟢 <b>Bakı → Moskva</b>")]:
        rows = data.get("directions", {}).get(key, [])[:10]
        if not rows:
            continue
        lines.append(label)
        for r in rows:
            f = r["flights"][0]
            p, seller = f["nobag"][0]
            airline = f.get("airline") or f.get("carrier") or ""
            d = fmt_date(r["date"])
            url = r["url"]
            flag = " 🔥" if r.get("is_discount_moment") else ""
            lines.append(f'• <a href="{url}">{d} — {fmt_rub(p)} · {html.escape(airline)} ({html.escape(seller)})</a>{flag}')
        lines.append("")

    campaigns = data.get("campaigns") or {}
    active_sales = campaigns.get("active_sales") or []
    cond_offers = campaigns.get("conditional_offers") or []
    tg_url = campaigns.get("azal_telegram_url") or "https://t.me/s/azerbaijanairlines"

    extra_lines = [
        "📅 <i>1 və 2-ci şəkillərdə 19 dekabrdan 18 marta qədər hər günün bileti ardıcıllıqla göstərilib.</i>"
    ]
    if active_sales:
        s0 = active_sales[0]
        title = s0.get("title", "AZAL kampaniyası")
        if len(title) > 65:
            title = title[:62].rstrip() + "…"
        promo = f' (Kod: <b>{html.escape(s0["promo_code"])}</b>)' if s0.get("promo_code") else ""
        extra_lines.append(f'🎁 <b>AZAL kampaniya:</b> <a href="{s0["url"]}">{html.escape(title)}</a>{promo}')
    else:
        extra_lines.append(f'🎁 <b>AZAL kampaniya:</b> Hazırda ümumi aksiya yoxdur (<a href="{tg_url}">AZAL Telegram</a>).')

    src_links = [f'<a href="{o["url"]}">{html.escape(o.get("short_label") or o["title"])}</a>' for o in cond_offers if o.get("url")]
    if src_links:
        extra_lines.append("💳 <b>Şərtli təkliflər:</b> " + " · ".join(src_links))

    footer_line = "<i>1 sərnişin, birtərəfli (baqajsız). AZAL bank təklifləri yalnız AZAL-a aiddir.</i>"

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

def send_media_group(token, chat_id, photo_paths, caption):
    boundary = uuid.uuid4().hex
    parts = []

    def add_field(name, value):
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )

    media = []
    for idx, _ in enumerate(photo_paths):
        item = {"type": "photo", "media": f"attach://photo{idx}"}
        if idx == 0:
            item["caption"] = caption
            item["parse_mode"] = "HTML"
        media.append(item)

    add_field("chat_id", str(chat_id))
    add_field("media", json.dumps(media, ensure_ascii=False))

    for idx, path in enumerate(photo_paths):
        with open(path, "rb") as f:
            img_bytes = f.read()
        fname = os.path.basename(path)
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="photo{idx}"; filename="{fname}"\r\nContent-Type: image/png\r\n\r\n'.encode("utf-8")
            + img_bytes
            + b"\r\n"
        )

    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    url = f"https://api.telegram.org/bot{token}/sendMediaGroup"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))

def main():
    dry_run = "--dry-run" in sys.argv
    token = os.environ.get("AZAL_TELEGRAM_BOT_TOKEN", "")
    if not dry_run and not token:
        raise SystemExit("Missing AZAL_TELEGRAM_BOT_TOKEN env var")
    venv_py = sys.executable
    subprocess.run([venv_py, os.path.join(BASE_DIR, "render_card.py"), JSON_PATH], check=True)
    data = json.load(open(JSON_PATH, encoding="utf-8"))
    caption = build_caption(data)
    print("Caption plain length:", plain_len(caption), "raw HTML length:", len(caption))
    if dry_run:
        print("--- CAPTION (DRY RUN) ---")
        print(caption)
        return
    res = send_media_group(token, CHAT_ID, CARD_PATHS, caption)
    msg_ids = [m.get("message_id") for m in (res.get("result") or [])]
    print("Telegram sendMediaGroup ok:", res.get("ok"), "message_ids:", msg_ids)
    if not res.get("ok"):
        raise SystemExit(f"Telegram rejected the album: {res.get('description')}")

if __name__ == "__main__":
    main()
