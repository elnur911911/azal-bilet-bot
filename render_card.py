import json, sys, os
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE_DIR = Path(__file__).resolve().parent

def chrome_kwargs():
    for c in ('/usr/bin/google-chrome','/usr/bin/google-chrome-stable','/usr/bin/chromium','/usr/bin/chromium-browser'):
        if os.path.exists(c): return {'executable_path': c}
    return {}

MONTHS_AZ = {
    1: "Yan", 2: "Fev", 3: "Mar", 4: "Apr", 5: "May", 6: "İyn",
    7: "İyl", 8: "Avq", 9: "Sen", 10: "Okt", 11: "Noy", 12: "Dek"
}
WEEKDAYS_AZ = {
    0: "B.e", 1: "Ç.a", 2: "Çər", 3: "C.a", 4: "Cüm", 5: "Şən", 6: "Baz"
}

def fmt_rub(val):
    return f"{int(val):,}".replace(",", " ") + " ₽"

def fmt_date_az(iso_date):
    dt = datetime.strptime(iso_date, "%Y-%m-%d")
    return f"{dt.day} {MONTHS_AZ[dt.month]}", WEEKDAYS_AZ[dt.weekday()]

def fmt_window_az(start_iso, end_iso):
    d1 = datetime.strptime(start_iso, "%Y-%m-%d")
    d2 = datetime.strptime(end_iso, "%Y-%m-%d")
    return f"{d1.day} {MONTHS_AZ[d1.month]} – {d2.day} {MONTHS_AZ[d2.month]} {d2.year}"

def render_section(title, badge_text, rows, accent_color):
    if not rows:
        return f'<div class="section"><div class="sec-head"><h2>{title}</h2></div><p class="empty">Uyğun AZAL reysi tapılmadı.</p></div>'
    # Find max price for bar chart scaling
    all_prices = []
    for r in rows:
        f = r["flights"][0]
        if f.get("nobag"):
            all_prices.append(f["nobag"][0][0])
            for p, a in f["nobag"]:
                if a == "AZAL":
                    all_prices.append(p)
    min_p = min(all_prices) if all_prices else 10000
    max_p = max(all_prices) if all_prices else 20000
    span = max(max_p - min_p, 1500)

    trs = []
    for idx, r in enumerate(rows[:5]):
        f = r["flights"][0]
        d_label, wd = fmt_date_az(r["date"])
        dep_t = f["dep"][11:16]
        arr_t = f["arr"][11:16]
        fl_code = f["flight"].replace("J2", "J2 ")
        nobag = f.get("nobag", [])
        bag = f.get("bag", [])

        best_p, best_seller = nobag[0] if nobag else (0, "—")
        azal_p = next((p for p, a in nobag if a == "AZAL"), None)
        others = [(p, a) for p, a in nobag[1:3]]
        others_html = "<br>".join(f'<span class="other-seller">{a}: <b>{fmt_rub(p)}</b></span>' for p, a in others) or "—"

        if bag:
            bag_p, bag_seller = bag[0]
            bag_html = f'<div class="bag-price">{fmt_rub(bag_p)}</div><div class="bag-seller">{bag_seller}</div>'
        else:
            bag_html = "—"

        # Visual bar width (45% to 95%)
        pct = 45 + int(50 * (best_p - min_p) / span) if max_p > min_p else 55
        save_html = ""
        if azal_p and azal_p > best_p:
            diff = azal_p - best_p
            save_html = f'<span class="save-badge">AZAL-dan -{fmt_rub(diff)}</span>'

        row_cls = "best-row" if idx == 0 else ""
        trs.append(f"""
        <tr class="{row_cls}">
          <td class="col-date">
            <div class="date-main">{d_label}</div>
            <div class="date-wd">{wd}</div>
          </td>
          <td class="col-flight">
            <div class="fl-route">{f['from']} → {f['to']} <span class="fl-num">{fl_code}</span></div>
            <div class="fl-time">{dep_t} – {arr_t}</div>
          </td>
          <td class="col-best">
            <div class="best-top">
              <span class="best-price">{fmt_rub(best_p)}</span>
              <span class="best-seller">{best_seller}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width:{pct}%; background:{accent_color};"></div>
            </div>
            <div class="bar-meta">{save_html}</div>
          </td>
          <td class="col-others">{others_html}</td>
          <td class="col-bag">{bag_html}</td>
        </tr>
        """)

    return f"""
    <div class="section">
      <div class="sec-head">
        <div class="sec-title-wrap">
          <span class="sec-dot" style="background:{accent_color};"></span>
          <h2>{title}</h2>
        </div>
        <span class="sec-badge">{badge_text}</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>Tarix</th>
            <th>Reys və Saat</th>
            <th>Ən ucuz (baqajsız)</th>
            <th>Digər satıcılar</th>
            <th>Baqajla</th>
          </tr>
        </thead>
        <tbody>
          {''.join(trs)}
        </tbody>
      </table>
    </div>
    """

def build_html(data):
    win = fmt_window_az(data["window"][0], data["window"][1])
    gen = data.get("generated", "")
    gen_str = gen.replace("T", ", ") + " MSK" if gen else ""

    mow_rows = data["directions"].get("MOW-GYD", [])
    gyd_rows = data["directions"].get("GYD-MOW", [])

    mow_min = fmt_rub(mow_rows[0]["best"][0]) if mow_rows else "—"
    gyd_min = fmt_rub(gyd_rows[0]["best"][0]) if gyd_rows else "—"

    sec1 = render_section("Moskva → Bakı", f"ən ucuz {mow_min}", mow_rows, "#0ea5e9")
    sec2 = render_section("Bakı → Moskva", f"ən ucuz {gyd_min}", gyd_rows, "#10b981")

    return f"""<!DOCTYPE html>
<html lang="az">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 920px;
    background: #f1f5f9;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "DejaVu Sans", Roboto, Arial, sans-serif;
    color: #0f172a;
    padding: 20px;
  }}
  .card {{
    background: #ffffff;
    border-radius: 20px;
    overflow: hidden;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
    border: 1px solid #e2e8f0;
  }}
  .header {{
    background: linear-gradient(135deg, #002b5c 0%, #0052a5 100%);
    color: #ffffff;
    padding: 22px 28px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .header h1 {{
    font-size: 24px;
    font-weight: 800;
    letter-spacing: -0.3px;
  }}
  .header .sub {{
    margin-top: 6px;
    font-size: 13.5px;
    color: #cbd5e1;
    font-weight: 500;
  }}
  .pill {{
    background: rgba(255,255,255,0.16);
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 12px;
    padding: 10px 14px;
    text-align: right;
    font-size: 12.5px;
    line-height: 1.45;
  }}
  .pill b {{ font-size: 14px; color: #ffffff; display: block; }}
  .body {{ padding: 20px 24px 14px 24px; }}
  .section {{ margin-bottom: 22px; }}
  .section:last-child {{ margin-bottom: 6px; }}
  .sec-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
  }}
  .sec-title-wrap {{ display: flex; align-items: center; gap: 10px; }}
  .sec-dot {{ width: 12px; height: 12px; border-radius: 50%; display: inline-block; }}
  .sec-head h2 {{ font-size: 18px; font-weight: 800; color: #0f172a; }}
  .sec-badge {{
    background: #f1f5f9;
    color: #334155;
    font-size: 13px;
    font-weight: 700;
    padding: 5px 12px;
    border-radius: 999px;
  }}
  table {{
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    overflow: hidden;
  }}
  thead th {{
    background: #f8fafc;
    color: #475569;
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    text-align: left;
    padding: 10px 12px;
    border-bottom: 1px solid #e2e8f0;
  }}
  tbody td {{
    padding: 11px 12px;
    border-bottom: 1px solid #f1f5f9;
    vertical-align: middle;
    font-size: 13.5px;
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr.best-row {{ background: #f0f9ff; }}
  .col-date {{ width: 11%; }}
  .date-main {{ font-weight: 800; font-size: 15px; color: #0f172a; }}
  .date-wd {{ font-size: 12px; color: #64748b; margin-top: 2px; }}
  .col-flight {{ width: 22%; }}
  .fl-route {{ font-weight: 700; color: #1e293b; }}
  .fl-num {{
    background: #e2e8f0;
    color: #334155;
    font-size: 11px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 5px;
    margin-left: 4px;
  }}
  .fl-time {{ font-size: 12.5px; color: #64748b; margin-top: 3px; }}
  .col-best {{ width: 29%; }}
  .best-top {{ display: flex; align-items: baseline; gap: 8px; }}
  .best-price {{ font-size: 17px; font-weight: 800; color: #0f172a; }}
  .best-seller {{ font-size: 12.5px; font-weight: 600; color: #0369a1; }}
  .bar-track {{
    width: 100%;
    height: 7px;
    background: #e2e8f0;
    border-radius: 999px;
    margin-top: 6px;
    overflow: hidden;
  }}
  .bar-fill {{ height: 100%; border-radius: 999px; }}
  .bar-meta {{ margin-top: 4px; min-height: 16px; }}
  .save-badge {{
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    color: #047857;
    background: #d1fae5;
    padding: 1px 7px;
    border-radius: 999px;
  }}
  .col-others {{ width: 23%; line-height: 1.5; }}
  .other-seller {{ font-size: 12.5px; color: #475569; }}
  .other-seller b {{ color: #1e293b; }}
  .col-bag {{ width: 15%; text-align: right; }}
  .bag-price {{ font-weight: 700; font-size: 14px; color: #1e293b; }}
  .bag-seller {{ font-size: 11.5px; color: #64748b; margin-top: 2px; }}
  .footer {{
    background: #f8fafc;
    border-top: 1px solid #e2e8f0;
    padding: 12px 24px;
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div>
        <h1>AZAL (J2) · Moskva ↔ Bakı ucuz biletlər</h1>
        <div class="sub">3 aylıq interval: {win} · Birtərəfli, 1 sərnişin · Bütün satıcılar</div>
      </div>
      <div class="pill">
        <b>Yenilənmə</b>
        {gen_str}
      </div>
    </div>
    <div class="body">
      {sec1}
      {sec2}
    </div>
    <div class="footer">
      <span>Mənbə: Aviasales (Kupibilet, OneTwoTrip, Aviakassa, AZAL və s.)</span>
      <span>Bilet linkləri mesajın altındadır ↓</span>
    </div>
  </div>
</body>
</html>"""

def main():
    in_json = sys.argv[1] if len(sys.argv) > 1 else str(BASE_DIR / "azal_daily_result.json")
    out_png = sys.argv[2] if len(sys.argv) > 2 else str(BASE_DIR / "sample_card.png")
    data = json.load(open(in_json))
    html = build_html(data)
    html_path = str(BASE_DIR / "card.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, **chrome_kwargs())
        page = browser.new_page(viewport={"width": 920, "height": 1000}, device_scale_factor=2)
        page.goto(f"file://{html_path}")
        page.wait_for_timeout(300)
        el = page.locator("body")
        el.screenshot(path=out_png)
        browser.close()
    print("Saved:", out_png, os.path.getsize(out_png), "bytes")

if __name__ == "__main__":
    main()
