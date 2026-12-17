import html, json, sys, os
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

def esc(val):
    return html.escape(str(val or ""))

def fmt_refund(val):
    if val is False:
        return '<span class="tariff-tag tag-noref">Qaytarılmır</span>'
    if val is True:
        return '<span class="tariff-tag tag-ref">Qaytarılır</span>'
    return ""

def render_section(title, badge_text, rows, accent_color):
    if not rows:
        return f'<div class="section"><div class="sec-head"><h2>{esc(title)}</h2></div><p class="empty">Uyğun AZAL reysi tapılmadı.</p></div>'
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
        nobag_info = f.get("nobag_info") or {}
        bag_info = f.get("bag_info") or {}

        best_p, best_seller = nobag[0] if nobag else (0, "—")
        azal_p = next((p for p, a in nobag if a == "AZAL"), None)
        others = [(p, a) for p, a in nobag[1:3]]
        others_html = "<br>".join(f'<span class="other-seller">{esc(a)}: <b>{fmt_rub(p)}</b></span>' for p, a in others) or "—"

        if bag:
            bag_p, bag_seller = bag[0]
            bag_meta_parts = []
            if bag_info.get("bag_kg"):
                bag_meta_parts.append(f'{bag_info["bag_kg"]} kq')
            if bag_info.get("refundable") is False:
                bag_meta_parts.append("Qaytarılmır")
            elif bag_info.get("refundable") is True:
                bag_meta_parts.append("Qaytarılır")
            bag_meta_html = f'<div class="bag-meta">{" · ".join(bag_meta_parts)}</div>' if bag_meta_parts else ""
            bag_html = f'<div class="bag-price">{fmt_rub(bag_p)}</div><div class="bag-seller">{esc(bag_seller)}</div>{bag_meta_html}'
        else:
            bag_html = "—"

        pct = 45 + int(50 * (best_p - min_p) / span) if max_p > min_p else 55
        badges = []
        if r.get("is_discount_moment"):
            p_below = r.get("pct_below_median")
            p_txt = f" (-{int(round(p_below))}%)" if p_below is not None else ""
            badges.append(f'<span class="deal-badge">Endirim anı{p_txt}</span>')
        if azal_p and azal_p > best_p:
            diff = azal_p - best_p
            badges.append(f'<span class="save-badge">AZAL-dan -{fmt_rub(diff)}</span>')

        tariff_parts = []
        if nobag_info.get("handbag_kg"):
            tariff_parts.append(f'<span class="tariff-tag">Əl yükü {nobag_info["handbag_kg"]} kq</span>')
        ref_tag = fmt_refund(nobag_info.get("refundable"))
        if ref_tag:
            tariff_parts.append(ref_tag)
        tariff_html = f'<div class="tariff-row">{"".join(tariff_parts)}</div>' if tariff_parts else ""

        row_cls = "best-row" if idx == 0 else ""
        trs.append(f"""
        <tr class="{row_cls}">
          <td class="col-date">
            <div class="date-main">{d_label}</div>
            <div class="date-wd">{wd}</div>
          </td>
          <td class="col-flight">
            <div class="fl-route">{esc(f['from'])} → {esc(f['to'])} <span class="fl-num">{esc(fl_code)}</span></div>
            <div class="fl-time">{dep_t} – {arr_t}</div>
          </td>
          <td class="col-best">
            <div class="best-top">
              <span class="best-price">{fmt_rub(best_p)}</span>
              <span class="best-seller">{esc(best_seller)}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width:{pct}%; background:{accent_color};"></div>
            </div>
            <div class="bar-meta">{"".join(badges)}</div>
            {tariff_html}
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
          <h2>{esc(title)}</h2>
        </div>
        <span class="sec-badge">{esc(badge_text)}</span>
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

def render_campaigns_section(data):
    campaigns = data.get("campaigns") or {}
    active_sales = campaigns.get("active_sales") or []
    cond_offers = campaigns.get("conditional_offers") or []

    # 1. Active general AZAL sales
    if active_sales:
        sale_items = []
        for s in active_sales[:3]:
            meta_bits = []
            if s.get("promo_code"):
                meta_bits.append(f'<span class="promo-chip">Promokod: {esc(s["promo_code"])}</span>')
            if s.get("booking_dates"):
                meta_bits.append(f'<span>{esc(s["booking_dates"])}</span>')
            if s.get("travel_dates"):
                meta_bits.append(f'<span>{esc(s["travel_dates"])}</span>')
            if s.get("source"):
                meta_bits.append(f'<span class="src-chip">{esc(s["source"])}</span>')
            meta_html = f'<div class="promo-meta">{" · ".join(meta_bits)}</div>' if meta_bits else ""
            sale_items.append(f'<div class="sale-item"><div class="sale-title">{esc(s.get("title"))}</div>{meta_html}</div>')
        sales_html = "".join(sale_items)
    else:
        sales_html = '<div class="no-sale">Hazırda ümumi AZAL bilet aksiyası yoxdur.</div>'

    # 2. Automatic "Endirim anı" dates (>=15% below 90-day calendar median)
    deals = []
    for key, dir_label in [("MOW-GYD", "Moskva → Bakı"), ("GYD-MOW", "Bakı → Moskva")]:
        for r in data.get("directions", {}).get(key, [])[:5]:
            if r.get("is_discount_moment"):
                d_label, _ = fmt_date_az(r["date"])
                p_below = r.get("pct_below_median")
                p_txt = f"90 günlük mediandan -{int(round(p_below))}%" if p_below is not None else "mediandan ≥15% ucuz"
                deals.append(
                    f'<span class="deal-pill"><b>{dir_label} · {d_label}</b> — {fmt_rub(r["best"][0])} ({p_txt})</span>'
                )

    if deals:
        deals_html = (
            '<div class="deals-wrap">' + "".join(deals) + '</div>'
            '<div class="sub-note">Qeyd: «Endirim anı» rəsmi AZAL kampaniyası deyil, həmin istiqamət üzrə 90 günlük təqvim qiymətlərinin medianından ən azı 15% ucuz tarixləri göstərir.</div>'
        )
    else:
        cal_stats = data.get("calendar_stats") or {}
        m1 = cal_stats.get("MOW-GYD", {}).get("median_price")
        m2 = cal_stats.get("GYD-MOW", {}).get("median_price")
        med_txt = ""
        if m1 and m2:
            med_txt = f" (90 günlük median: Moskva→Bakı {fmt_rub(m1)}, Bakı→Moskva {fmt_rub(m2)})."
        deals_html = f'<div class="muted-line">90 günlük təqvim medianından 15%+ ucuz tarix hazırda yoxdur{med_txt}</div>'

    # 3. Conditional bank / card offers
    if cond_offers:
        offer_cards = []
        for o in cond_offers:
            exp_html = f'<span class="offer-exp">{esc(o["expiry_label"])}</span>' if o.get("expiry_label") else ""
            offer_cards.append(f"""
            <div class="offer-row">
              <div class="offer-head">
                <span class="offer-title">{esc(o.get("title"))}</span>
                {exp_html}
              </div>
              <div class="offer-desc">{esc(o.get("details"))}</div>
            </div>
            """)
        offers_html = "".join(offer_cards)
    else:
        offers_html = '<div class="muted-line">Hazırda qüvvədə olan şərtli təklif yoxdur.</div>'

    return f"""
    <div class="section promo-section">
      <div class="sec-head">
        <div class="sec-title-wrap">
          <span class="sec-dot" style="background:#f59e0b;"></span>
          <h2>Kampaniyalar, endirim anları və şərtlər</h2>
        </div>
        <span class="sec-badge">Avtomatik yoxlama</span>
      </div>
      <div class="promo-box">
        <div class="promo-block">
          <div class="promo-label">AZAL kampaniyaları və promokodlar</div>
          {sales_html}
        </div>
        <div class="promo-block">
          <div class="promo-label">Endirim anları (90 günlük mediandan ≥15% ucuz)</div>
          {deals_html}
        </div>
        <div class="promo-block">
          <div class="promo-label">Şərtli kart və ödəniş təklifləri</div>
          {offers_html}
          <div class="sub-note">Promokod və ya kart keşbekindən sonrakı yekun qiymət avtomatik hesablanmır; şərtlər və mənbə linkləri aşağıdakı mesajdadır.</div>
        </div>
      </div>
    </div>
    """

def build_html(data):
    win = fmt_window_az(data["window"][0], data["window"][1])
    gen = data.get("generated", "")
    gen_str = gen.replace("T", ", ") + " MSK" if gen else ""

    mow_rows = data["directions"].get("MOW-GYD", [])
    gyd_rows = data["directions"].get("GYD-MOW", [])
    cal_stats = data.get("calendar_stats") or {}

    mow_min = fmt_rub(mow_rows[0]["best"][0]) if mow_rows else "—"
    gyd_min = fmt_rub(gyd_rows[0]["best"][0]) if gyd_rows else "—"
    mow_med = cal_stats.get("MOW-GYD", {}).get("median_price")
    gyd_med = cal_stats.get("GYD-MOW", {}).get("median_price")

    mow_badge = f"ən ucuz {mow_min}" + (f" · median {fmt_rub(mow_med)}" if mow_med else "")
    gyd_badge = f"ən ucuz {gyd_min}" + (f" · median {fmt_rub(gyd_med)}" if gyd_med else "")

    sec1 = render_section("Moskva → Bakı", mow_badge, mow_rows, "#0ea5e9")
    sec2 = render_section("Bakı → Moskva", gyd_badge, gyd_rows, "#10b981")
    sec3 = render_campaigns_section(data)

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
  .body {{ padding: 20px 24px 16px 24px; }}
  .section {{ margin-bottom: 20px; }}
  .section:last-child {{ margin-bottom: 4px; }}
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
    font-size: 12.5px;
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
    padding: 10px 12px;
    border-bottom: 1px solid #f1f5f9;
    vertical-align: middle;
    font-size: 13.5px;
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr.best-row {{ background: #f0f9ff; }}
  .col-date {{ width: 11%; }}
  .date-main {{ font-weight: 800; font-size: 15px; color: #0f172a; }}
  .date-wd {{ font-size: 12px; color: #64748b; margin-top: 2px; }}
  .col-flight {{ width: 21%; }}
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
  .col-best {{ width: 31%; }}
  .best-top {{ display: flex; align-items: baseline; gap: 8px; }}
  .best-price {{ font-size: 17px; font-weight: 800; color: #0f172a; }}
  .best-seller {{ font-size: 12.5px; font-weight: 600; color: #0369a1; }}
  .bar-track {{
    width: 100%;
    height: 7px;
    background: #e2e8f0;
    border-radius: 999px;
    margin-top: 5px;
    overflow: hidden;
  }}
  .bar-fill {{ height: 100%; border-radius: 999px; }}
  .bar-meta {{ margin-top: 4px; display: flex; flex-wrap: wrap; gap: 4px; }}
  .save-badge {{
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    color: #047857;
    background: #d1fae5;
    padding: 1px 7px;
    border-radius: 999px;
  }}
  .deal-badge {{
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    color: #b45309;
    background: #fef3c7;
    border: 1px solid #fde68a;
    padding: 1px 7px;
    border-radius: 999px;
  }}
  .tariff-row {{
    margin-top: 4px;
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
  }}
  .tariff-tag {{
    font-size: 11px;
    font-weight: 600;
    color: #475569;
    background: #f1f5f9;
    padding: 1px 6px;
    border-radius: 4px;
  }}
  .tag-noref {{ color: #991b1b; background: #fee2e2; }}
  .tag-ref {{ color: #065f46; background: #d1fae5; }}
  .col-others {{ width: 21%; line-height: 1.5; }}
  .other-seller {{ font-size: 12.5px; color: #475569; }}
  .other-seller b {{ color: #1e293b; }}
  .col-bag {{ width: 16%; text-align: right; }}
  .bag-price {{ font-weight: 700; font-size: 14px; color: #1e293b; }}
  .bag-seller {{ font-size: 11.5px; color: #64748b; margin-top: 2px; }}
  .bag-meta {{ font-size: 11px; font-weight: 600; color: #334155; margin-top: 2px; }}

  /* Campaigns & conditions section */
  .promo-box {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .promo-block {{
    padding-bottom: 10px;
    border-bottom: 1px solid #e2e8f0;
  }}
  .promo-block:last-child {{
    padding-bottom: 0;
    border-bottom: none;
  }}
  .promo-label {{
    font-size: 12px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    color: #334155;
    margin-bottom: 6px;
  }}
  .no-sale {{
    font-size: 13.5px;
    font-weight: 600;
    color: #475569;
  }}
  .sale-item {{
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-radius: 10px;
    padding: 8px 11px;
    margin-bottom: 6px;
  }}
  .sale-item:last-child {{ margin-bottom: 0; }}
  .sale-title {{
    font-size: 13.5px;
    font-weight: 700;
    color: #92400e;
  }}
  .promo-meta {{
    margin-top: 4px;
    font-size: 12px;
    color: #78350f;
    line-height: 1.45;
  }}
  .promo-chip {{
    display: inline-block;
    background: #f59e0b;
    color: #ffffff;
    font-weight: 800;
    padding: 1px 7px;
    border-radius: 5px;
    font-size: 11.5px;
  }}
  .src-chip {{
    font-weight: 600;
    color: #64748b;
  }}
  .deals-wrap {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 5px;
  }}
  .deal-pill {{
    display: inline-block;
    background: #fef3c7;
    border: 1px solid #fde68a;
    color: #92400e;
    font-size: 12.5px;
    padding: 4px 10px;
    border-radius: 999px;
  }}
  .muted-line {{
    font-size: 13px;
    color: #64748b;
  }}
  .offer-row {{
    margin-bottom: 8px;
  }}
  .offer-row:last-of-type {{
    margin-bottom: 6px;
  }}
  .offer-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }}
  .offer-title {{
    font-size: 13.5px;
    font-weight: 700;
    color: #0f172a;
  }}
  .offer-exp {{
    font-size: 11.5px;
    font-weight: 700;
    color: #0369a1;
    background: #e0f2fe;
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .offer-desc {{
    font-size: 12.5px;
    color: #475569;
    margin-top: 2px;
    line-height: 1.4;
  }}
  .sub-note {{
    font-size: 11.5px;
    color: #64748b;
    margin-top: 4px;
    line-height: 1.35;
  }}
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
      {sec3}
    </div>
    <div class="footer">
      <span>Mənbə: Aviasales, AZAL Telegram, Google News</span>
      <span>Bilet və kampaniya linkləri mesajdadır ↓</span>
    </div>
  </div>
</body>
</html>"""

def main():
    in_json = sys.argv[1] if len(sys.argv) > 1 else str(BASE_DIR / "azal_daily_result.json")
    out_png = sys.argv[2] if len(sys.argv) > 2 else str(BASE_DIR / "sample_card.png")
    data = json.load(open(in_json, encoding="utf-8"))
    html_str = build_html(data)
    html_path = str(BASE_DIR / "card.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_str)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, **chrome_kwargs())
        page = browser.new_page(viewport={"width": 920, "height": 1200}, device_scale_factor=2)
        page.goto(f"file://{html_path}")
        page.wait_for_timeout(300)
        el = page.locator("body")
        el.screenshot(path=out_png)
        browser.close()
    print("Saved:", out_png, os.path.getsize(out_png), "bytes")

if __name__ == "__main__":
    main()
