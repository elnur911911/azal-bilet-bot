#!/usr/bin/env python3
"""Renders the AZAL ticket table PNG and posts it with clickable links to Telegram."""
import json, os, sys, subprocess, urllib.request
from datetime import datetime

CHAT_ID = "-5040479147"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(BASE_DIR, "azal_daily_result.json")
PNG_PATH = os.path.join(BASE_DIR, "latest_card.png")

MONTHS_AZ = {
    1: "Yan", 2: "Fev", 3: "Mar", 4: "Apr", 5: "May", 6: "İyn",
    7: "İyl", 8: "Avq", 9: "Sen", 10: "Okt", 11: "Noy", 12: "Dek"
}

def fmt_rub(val):
    return f"{int(val):,}".replace(",", " ") + " ₽"

def fmt_date(iso_date):
    dt = datetime.strptime(iso_date, "%Y-%m-%d")
    return f"{dt.day} {MONTHS_AZ[dt.month]}"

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
            lines.append(f'• <a href="{url}">{d} — {fmt_rub(p)} ({seller})</a>')
        lines.append("")
    lines.append("<i>Qiymətlər 1 sərnişin, birtərəfli (baqajsız) üçündür.</i>")
    return "\n".join(lines).strip()

def send_photo(token, chat_id, photo_path, caption):
    import mimetypes, uuid
    boundary = uuid.uuid4().hex
    parts = []
    def add_field(name, value):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    add_field("chat_id", str(chat_id))
    add_field("caption", caption)
    add_field("parse_mode", "HTML")

    with open(photo_path, "rb") as f:
        img_bytes = f.read()
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"azal_tickets.png\"\r\nContent-Type: image/png\r\n\r\n".encode("utf-8")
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
    token = os.environ.get("AZAL_TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise SystemExit("Missing AZAL_TELEGRAM_BOT_TOKEN env var")
    # Render latest PNG
    venv_py = sys.executable
    subprocess.run([venv_py, os.path.join(BASE_DIR, "render_card.py"), JSON_PATH, PNG_PATH], check=True)
    data = json.load(open(JSON_PATH, encoding="utf-8"))
    caption = build_caption(data)
    print("Caption length:", len(caption))
    res = send_photo(token, CHAT_ID, PNG_PATH, caption)
    print("Telegram sendPhoto ok:", res.get("ok"), "message_id:", res.get("result", {}).get("message_id"))

if __name__ == "__main__":
    main()
