#!/usr/bin/env python3
"""Render 3 phone-readable PNG cards for Telegram album:
  1) card_1_top.png (+ latest_card.png): Top live-verified cheapest flights across ALL airlines + agency comparison + campaigns/discounts
  2) card_2_cal_mow_gyd.png: Full 90-day calendar of Aviasales prices for Moskva -> Baki
  3) card_3_cal_gyd_mow.png: Full 90-day calendar of Aviasales prices for Baki -> Moskva
"""
import calendar as pycal
import datetime as dt
import html
import json
import os
import shutil
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent

def chrome_kwargs():
    for c in ('/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser'):
        if os.path.exists(c):
            return {'executable_path': c}
    return {}

MONTHS_AZ_SHORT = {
    1: "Yan", 2: "Fev", 3: "Mar", 4: "Apr", 5: "May", 6: "İyn",
    7: "İyl", 8: "Avq", 9: "Sen", 10: "Okt", 11: "Noy", 12: "Dek",
}
MONTHS_AZ_FULL = {
    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel", 5: "May", 6: "İyun",
    7: "İyul", 8: "Avqust", 9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr",
}
WEEKDAYS_AZ = {
    0: "B.e", 1: "Ç.a", 2: "Çər", 3: "C.a", 4: "Cüm", 5: "Şən", 6: "Baz",
}
AIRLINE_COLORS = {
    "J2": ("#003b73", "#e0f2fe"),
    "UT": ("#1d4ed8", "#dbeafe"),
    "U6": ("#b91c1c", "#fee2e2"),
    "SU": ("#0f3d91", "#e0e7ff"),
    "DP": ("#0369a1", "#e0f2fe"),
    "S7": ("#3f6212", "#ecfccb"),
    "A4": ("#0f766e", "#ccfbf1"),
    "VF": ("#9a3412", "#ffedd5"),
    "PC": ("#a16207", "#fef9c3"),
    "HY": ("#15803d", "#dcfce7"),
}

def fmt_rub(val):
    return f"{int(round(val)):,}".replace(",", " ") + " ₽"

def fmt_rub_compact(val):
    return f"{int(round(val)):,}".replace(",", " ")

def fmt_date_az(iso_date):
    d = dt.date.fromisoformat(iso_date)
    return f"{d.day} {MONTHS_AZ_SHORT[d.month]}", WEEKDAYS_AZ[d.weekday()]

def fmt_window_az(start_iso, end_iso):
    d1 = dt.date.fromisoformat(start_iso)
    d2 = dt.date.fromisoformat(end_iso)
    return f"{d1.day} {MONTHS_AZ_SHORT[d1.month]} {d1.year} – {d2.day} {MONTHS_AZ_SHORT[d2.month]} {d2.year}"

def esc(s):
    return html.escape(str(s)) if s is not None else ""

def fmt_refund(val):
    if val is True:
        return '<span class="tariff-tag ref-yes">Qaytarılır</span>'
    if val is False:
        return '<span class="tariff-tag ref-no">Qaytarılmır</span>'
    return ""

def render_airline_pill(carrier, airline):
    fg, bg = AIRLINE_COLORS.get(carrier, ("#334155", "#f1f5f9"))
    return f'<span class="airline-pill" style="color:{fg}; background:{bg};">{esc(airline)}</span>'

def render_section(title, badge_text, rows, accent_color):
    rows = rows[:10]
    if not rows:
        return f"""
        <div class="section">
          <div class="sec-head">
            <div class="sec-title-wrap">
              <span class="sec-dot" style="background:{accent_color};"></span>
              <h2>{esc(title)}</h2>
            </div>
            <span class="sec-badge">{esc(badge_text)}</span>
          </div>
          <div class="empty">Uyğun reys tapılmadı.</div>
        </div>
        """

    prices = [r["flights"][0]["nobag"][0][0] for r in rows]
    min_p, max_p = min(prices), max(prices)
    span = max(max_p - min_p, 1)

    trs = []
    for idx, r in enumerate(rows):
        f = r["flights"][0]
        best_p, best_seller = f["nobag"][0]
        others = f["nobag"][1:4]
        bag = f["bag"][0] if f.get("bag") else None
        nobag_info = f.get("nobag_info") or {}
        bag_info = f.get("bag_info") or {}

        d_label, wd = fmt_date_az(r["date"])
        dep_t = f["dep"][11:16]
        arr_t = f["arr"][11:16]
        # Overnight arrival: mark how many days later the flight lands, so the
        # arrival time is never mistaken for a different departure date.
        arr_day_html = ""
        try:
            dep_d = dt.date.fromisoformat(f["dep"][:10])
            arr_d = dt.date.fromisoformat(f["arr"][:10])
            day_diff = (arr_d - dep_d).days
            if day_diff > 0:
                arr_lbl, _ = fmt_date_az(arr_d.isoformat())
                arr_day_html = f'<span class="arr-day" title="Eniş: {esc(arr_lbl)}">+{day_diff}</span>'
        except (ValueError, KeyError, TypeError):
            pass
        fl_code = f["flight"]
        carrier = f.get("carrier", fl_code[:2])
        airline = f.get("airline") or carrier
        stops = f.get("stops", 0)
        stop_badge = (
            '<span class="stop-tag direct">Birbaşa</span>'
            if stops == 0
            else f'<span class="stop-tag conn">{stops} aktarma' + (f' ({esc(f.get("via"))})' if f.get("via") else '') + '</span>'
        )

        pct = 30 if span == 1 else int(30 + (best_p - min_p) / span * 68)
        diff = best_p - min_p

        badges = []
        if idx == 0:
            badges.append('<span class="best-tag">ƏN UCUZ</span>')
        else:
            badges.append(f'<span class="diff-tag">+{fmt_rub(diff)}</span>')
        if r.get("is_discount_moment"):
            p_below = r.get("pct_below_median")
            dm_txt = f"Endirim anı -{int(round(p_below))}%" if p_below is not None else "Endirim anı"
            badges.append(f'<span class="deal-tag">{esc(dm_txt)}</span>')

        others_html = ""
        for op, oa in others:
            others_html += f'<div class="other-row"><span class="o-name">{esc(oa)}</span><span class="o-price">{fmt_rub(op)}</span></div>'
        if not others_html:
            others_html = '<div class="muted">—</div>'

        if bag:
            bag_kg_txt = f' · {bag_info["bag_kg"]} kq' if bag_info.get("bag_kg") else ""
            bag_ref_html = fmt_refund(bag_info.get("refundable"))
            bag_html = (
                f'<div class="bag-price">{fmt_rub(bag[0])}</div>'
                f'<div class="bag-seller">{esc(bag[1])}{bag_kg_txt}</div>'
                + (f'<div class="tariff-row">{bag_ref_html}</div>' if bag_ref_html else '')
            )
        else:
            bag_html = '<div class="muted">—</div>'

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
            <div class="fl-top">{render_airline_pill(carrier, airline)} <span class="fl-num">{esc(fl_code)}</span></div>
            <div class="fl-route">{esc(f['from'])} → {esc(f['to'])} · <span class="fl-times">{dep_t}–{arr_t}{arr_day_html}</span></div>
            <div class="fl-stop">{stop_badge}</div>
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
            <th>Aviaşirkət və Reys</th>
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
        sales_html = '<div class="no-sale">Hazırda ümumi AZAL bilet aksiyası yoxdur (AZAL aksiyaları yalnız AZAL reyslərinə aiddir).</div>'

    deals = []
    for key, dir_label in [("MOW-GYD", "Moskva → Bakı"), ("GYD-MOW", "Bakı → Moskva")]:
        for r in data.get("directions", {}).get(key, [])[:6]:
            if r.get("is_discount_moment"):
                d_label, _ = fmt_date_az(r["date"])
                f = r["flights"][0]
                p_below = r.get("pct_below_median")
                p_txt = f"-{int(round(p_below))}%" if p_below is not None else "≥15% ucuz"
                deals.append(
                    f'<span class="deal-pill"><b>{dir_label} · {d_label}</b> ({esc(f.get("airline",""))}) — {fmt_rub(r["best"][0])} ({p_txt})</span>'
                )

    if deals:
        deals_html = (
            '<div class="deals-wrap">' + "".join(deals[:6]) + '</div>'
            '<div class="sub-note">«Endirim anı» həmin istiqamətin 90 günlük təqvim medianından ən azı 15% ucuz yoxlanılmış tarixləri göstərir (bütün aviaşirkətlər).</div>'
        )
    else:
        cal_stats = data.get("calendar_stats") or {}
        m1 = cal_stats.get("MOW-GYD", {}).get("median_price")
        m2 = cal_stats.get("GYD-MOW", {}).get("median_price")
        med_txt = f" (90g median: M→B {fmt_rub(m1)}, B→M {fmt_rub(m2)})." if (m1 and m2) else "."
        deals_html = f'<div class="muted-line">90 günlük təqvim medianından 15%+ ucuz tarix hazırda yoxdur{med_txt}</div>'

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
          <div class="promo-label">AZAL kampaniyaları və promokodlar (yalnız AZAL reysləri)</div>
          {sales_html}
        </div>
        <div class="promo-block">
          <div class="promo-label">Endirim anları (90 günlük mediandan ≥15% ucuz · bütün aviaşirkətlər)</div>
          {deals_html}
        </div>
        <div class="promo-block">
          <div class="promo-label">Şərtli kart və ödəniş təklifləri</div>
          {offers_html}
          <div class="sub-note">Qeyd: AZAL bank təklifləri digər aviaşirkətlərə aid deyil. Promokod/keşbek sonrası yekun qiymət avtomatik hesablanmır.</div>
        </div>
      </div>
    </div>
    """

def build_top_html(data):
    win = fmt_window_az(data["window"][0], data["window"][1])
    gen = data.get("generated", "")
    gen_str = gen.replace("T", ", ") + " MSK" if gen else ""

    mow_rows = data["directions"].get("MOW-GYD", [])
    gyd_rows = data["directions"].get("GYD-MOW", [])
    cal_stats = data.get("calendar_stats") or {}

    mow_min = fmt_rub(min(r["best"][0] for r in mow_rows)) if mow_rows else "—"
    gyd_min = fmt_rub(min(r["best"][0] for r in gyd_rows)) if gyd_rows else "—"
    mow_med = cal_stats.get("MOW-GYD", {}).get("median_price")
    gyd_med = cal_stats.get("GYD-MOW", {}).get("median_price")

    mow_badge = f"ən ucuz {mow_min}" + (f" · 90g median {fmt_rub(mow_med)}" if mow_med else "")
    gyd_badge = f"ən ucuz {gyd_min}" + (f" · 90g median {fmt_rub(gyd_med)}" if gyd_med else "")

    airlines = data.get("airlines_found") or []
    airlines_str = ", ".join(a["name"] for a in airlines) if airlines else "Bütün aviaşirkətlər"

    sec1 = render_section("Moskva → Bakı · 10 ardıcıl gün (satıcı səhifələrində yoxlanılmış)", mow_badge, mow_rows, "#0ea5e9")
    sec2 = render_section("Bakı → Moskva · 10 ardıcıl gün (satıcı səhifələrində yoxlanılmış)", gyd_badge, gyd_rows, "#10b981")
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
    padding: 18px;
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
    padding: 20px 26px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 14px;
  }}
  .header h1 {{ font-size: 23px; font-weight: 800; letter-spacing: -0.3px; }}
  .header .sub {{ margin-top: 5px; font-size: 13px; color: #cbd5e1; font-weight: 500; line-height: 1.35; }}
  .pill {{
    background: rgba(255,255,255,0.16);
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 12px;
    padding: 9px 13px;
    text-align: right;
    font-size: 12px;
    line-height: 1.4;
    white-space: nowrap;
  }}
  .pill b {{ font-size: 13.5px; color: #ffffff; display: block; }}
  .body {{ padding: 18px 22px 14px 22px; }}
  .section {{ margin-bottom: 18px; }}
  .section:last-child {{ margin-bottom: 4px; }}
  .sec-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 9px;
  }}
  .sec-title-wrap {{ display: flex; align-items: center; gap: 9px; }}
  .sec-dot {{ width: 11px; height: 11px; border-radius: 50%; display: inline-block; }}
  .sec-head h2 {{ font-size: 16.5px; font-weight: 800; color: #0f172a; }}
  .sec-badge {{
    background: #f1f5f9;
    color: #334155;
    font-size: 12px;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 999px;
  }}
  table {{ width: 100%; border-collapse: separate; border-spacing: 0; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; }}
  thead th {{
    background: #f8fafc;
    color: #475569;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    padding: 8px 10px;
    text-align: left;
    border-bottom: 1px solid #e2e8f0;
  }}
  tbody tr {{ background: #ffffff; }}
  tbody tr.best-row {{ background: #f0f9ff; }}
  tbody td {{
    padding: 9px 10px;
    border-bottom: 1px solid #f1f5f9;
    vertical-align: top;
    font-size: 12.5px;
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  .col-date {{ width: 78px; white-space: nowrap; }}
  .date-main {{ font-size: 14px; font-weight: 800; color: #0f172a; }}
  .date-wd {{ font-size: 11.5px; color: #64748b; margin-top: 2px; }}
  .col-flight {{ width: 195px; }}
  .fl-top {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
  .airline-pill {{
    display: inline-block;
    font-size: 11.5px;
    font-weight: 800;
    padding: 2px 7px;
    border-radius: 6px;
  }}
  .fl-num {{ font-size: 11.5px; font-weight: 700; color: #64748b; }}
  .col-flight {{ min-width: 215px; }}
  .fl-route {{ font-size: 12.5px; font-weight: 700; color: #1e293b; margin-top: 4px; }}
  .fl-times {{ white-space: nowrap; }}
  .arr-day {{ font-size: 10px; font-weight: 800; color: #b45309; vertical-align: super; margin-left: 1px; }}
  .fl-stop {{ margin-top: 3px; }}
  .stop-tag {{
    display: inline-block;
    font-size: 10.5px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
  }}
  .stop-tag.direct {{ background: #ecfdf5; color: #047857; }}
  .stop-tag.conn {{ background: #fef3c7; color: #92400e; }}
  .col-best {{ width: 220px; }}
  .best-top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 6px; }}
  .best-price {{ font-size: 16px; font-weight: 800; color: #0f172a; }}
  .best-seller {{ font-size: 12px; font-weight: 700; color: #0369a1; }}
  .bar-track {{ height: 6px; background: #e2e8f0; border-radius: 999px; margin: 5px 0 4px 0; overflow: hidden; }}
  .bar-fill {{ height: 100%; border-radius: 999px; }}
  .bar-meta {{ display: flex; gap: 5px; flex-wrap: wrap; align-items: center; }}
  .best-tag {{ background: #0284c7; color: #ffffff; font-size: 10px; font-weight: 800; padding: 1.5px 6px; border-radius: 4px; }}
  .diff-tag {{ background: #f1f5f9; color: #475569; font-size: 10.5px; font-weight: 700; padding: 1.5px 6px; border-radius: 4px; }}
  .deal-tag {{ background: #fef3c7; color: #b45309; font-size: 10.5px; font-weight: 800; padding: 1.5px 6px; border-radius: 4px; }}
  .tariff-row {{ display: flex; gap: 4px; flex-wrap: wrap; margin-top: 4px; }}
  .tariff-tag {{ font-size: 10.5px; font-weight: 700; padding: 1px 6px; border-radius: 4px; background: #f1f5f9; color: #475569; }}
  .tariff-tag.ref-yes {{ background: #dcfce7; color: #15803d; }}
  .tariff-tag.ref-no {{ background: #fee2e2; color: #b91c1c; }}
  .col-others {{ width: 205px; }}
  .other-row {{ display: flex; justify-content: space-between; gap: 6px; font-size: 11.8px; line-height: 1.45; }}
  .o-name {{ color: #475569; }}
  .o-price {{ font-weight: 700; color: #0f172a; white-space: nowrap; }}
  .col-bag {{ width: 130px; }}
  .bag-price {{ font-size: 13.5px; font-weight: 800; color: #0f172a; }}
  .bag-seller {{ font-size: 11.5px; color: #475569; margin-top: 2px; }}
  .muted {{ color: #94a3b8; font-size: 12px; }}
  .empty {{ padding: 16px; text-align: center; color: #64748b; background: #f8fafc; border-radius: 12px; }}
  .promo-box {{ border: 1px solid #e2e8f0; border-radius: 14px; background: #fffbeb; padding: 12px 14px; }}
  .promo-block {{ padding: 7px 0; border-bottom: 1px solid #fde68a; }}
  .promo-block:first-child {{ padding-top: 0; }}
  .promo-block:last-child {{ border-bottom: none; padding-bottom: 0; }}
  .promo-label {{ font-size: 11.5px; font-weight: 800; text-transform: uppercase; color: #92400e; letter-spacing: 0.3px; margin-bottom: 5px; }}
  .no-sale, .muted-line {{ font-size: 12.5px; color: #475569; }}
  .sale-item {{ margin-bottom: 5px; }}
  .sale-title {{ font-size: 13px; font-weight: 700; color: #0f172a; }}
  .promo-meta {{ font-size: 11.5px; color: #475569; margin-top: 2px; display: flex; gap: 6px; flex-wrap: wrap; }}
  .promo-chip {{ background: #fef08a; color: #854d0e; font-weight: 800; padding: 1px 6px; border-radius: 4px; }}
  .src-chip {{ background: #e2e8f0; color: #334155; padding: 1px 6px; border-radius: 4px; font-weight: 600; }}
  .deals-wrap {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .deal-pill {{ background: #dcfce7; color: #166534; font-size: 11.8px; padding: 3px 8px; border-radius: 8px; }}
  .offer-row {{ background: #ffffff; border: 1px solid #fde68a; border-radius: 10px; padding: 7px 10px; margin-bottom: 6px; }}
  .offer-row:last-of-type {{ margin-bottom: 0; }}
  .offer-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .offer-title {{ font-size: 12.8px; font-weight: 800; color: #0f172a; }}
  .offer-exp {{ font-size: 11px; font-weight: 700; color: #92400e; background: #fef3c7; padding: 2px 7px; border-radius: 999px; white-space: nowrap; }}
  .offer-desc {{ font-size: 12px; color: #475569; margin-top: 2px; line-height: 1.35; }}
  .sub-note {{ font-size: 11.2px; color: #64748b; margin-top: 4px; line-height: 1.35; }}
  .footer {{
    background: #f8fafc;
    border-top: 1px solid #e2e8f0;
    padding: 11px 22px;
    display: flex;
    justify-content: space-between;
    font-size: 11.8px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div>
        <h1>Moskva ↔ Bakı · Ən ucuz aviabiletlər</h1>
        <div class="sub">Bütün aviaşirkətlər ({esc(airlines_str)}) · {win} · Moskva: Vnukovo (VKO) / Domodedovo (DME) · Birtərəfli, 1 sərnişin</div>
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
      <span>Mənbə: Aviasales satıcı səhifələri, AZAL Telegram, Google News</span>
      <span>19 dekabrdan 18 marta qədər hər günün bileti ilk iki şəkildə ardıcıllıqla göstərilib</span>
    </div>
  </div>
</body>
</html>"""

def build_calendar_html(data, direction, title, header_grad, accent_color):
    days = (data.get("calendar_days") or {}).get(direction) or []
    stats = (data.get("calendar_stats") or {}).get(direction) or {}
    verified_dates = {r["date"] for r in (data.get("directions") or {}).get(direction, [])}

    win = fmt_window_az(data["window"][0], data["window"][1])
    gen = data.get("generated", "")
    gen_str = gen.replace("T", ", ") + " MSK" if gen else ""

    median_p = stats.get("median_price") or 0
    min_p = stats.get("min_price") or 0
    max_p = stats.get("max_price") or 0
    days_count = stats.get("days_count") or len(days)
    cheap_thr = int(round(median_p * 0.85)) if median_p else min_p
    high_thr = int(round(median_p * 1.25)) if median_p else max_p

    by_date = {item["date"]: item for item in days}
    months = []
    seen_ym = set()
    for item in days:
        d = dt.date.fromisoformat(item["date"])
        ym = (d.year, d.month)
        if ym not in seen_ym:
            seen_ym.add(ym)
            months.append(ym)

    month_blocks = []
    cal = pycal.Calendar(firstweekday=0)  # Monday first
    for year, month in months:
        weeks = cal.monthdatescalendar(year, month)
        # Keep only weeks that have at least one day in our window OR in this month with data
        week_rows = []
        for wk in weeks:
            if not any((d.month == month and d.isoformat() in by_date) for d in wk):
                continue
            cells = []
            for d in wk:
                iso = d.isoformat()
                if d.month != month or iso not in by_date:
                    cells.append('<div class="day-cell empty"></div>')
                else:
                    info = by_date[iso]
                    p = info["price"]
                    ap = info.get("airport", "")
                    is_ver = iso in verified_dates
                    cls = "day-cell"
                    if p == min_p:
                        cls += " best"
                    elif p <= cheap_thr:
                        cls += " cheap"
                    elif p >= high_thr:
                        cls += " high"
                    ver_mark = '<span class="v-mark">✓</span>' if is_ver else ''
                    cells.append(f"""
                    <div class="{cls}">
                      <div class="d-top">
                        <span class="d-num">{d.day}</span>
                        <span class="d-ap">{esc(ap)}{ver_mark}</span>
                      </div>
                      <div class="d-price">{fmt_rub_compact(p)}</div>
                    </div>
                    """)
            week_rows.append(f'<div class="week-row">{"".join(cells)}</div>')

        month_blocks.append(f"""
        <div class="month-card">
          <div class="month-title">{MONTHS_AZ_FULL[month]} {year}</div>
          <div class="wd-row">
            <span>B.e</span><span>Ç.a</span><span>Çər</span><span>C.a</span><span>Cüm</span><span>Şən</span><span>Baz</span>
          </div>
          {"".join(week_rows)}
        </div>
        """)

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
    padding: 18px;
  }}
  .card {{
    background: #ffffff;
    border-radius: 20px;
    overflow: hidden;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
    border: 1px solid #e2e8f0;
  }}
  .header {{
    background: {header_grad};
    color: #ffffff;
    padding: 18px 24px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }}
  .header h1 {{ font-size: 22px; font-weight: 800; letter-spacing: -0.3px; }}
  .header .sub {{ margin-top: 5px; font-size: 13px; color: rgba(255,255,255,0.88); font-weight: 500; }}
  .pill {{
    background: rgba(255,255,255,0.16);
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 12px;
    padding: 8px 12px;
    text-align: right;
    font-size: 12px;
    line-height: 1.4;
    white-space: nowrap;
  }}
  .pill b {{ font-size: 13.5px; display: block; }}
  .notice {{
    background: #eff6ff;
    border-bottom: 1px solid #bfdbfe;
    color: #1e3a8a;
    padding: 10px 22px;
    font-size: 12.2px;
    line-height: 1.4;
    font-weight: 600;
  }}
  .stats-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    padding: 11px 22px;
    background: #f8fafc;
    border-bottom: 1px solid #e2e8f0;
    font-size: 12.5px;
  }}
  .stat-chips {{ display: flex; gap: 10px; flex-wrap: wrap; }}
  .stat-chip {{ background: #ffffff; border: 1px solid #e2e8f0; padding: 4px 10px; border-radius: 8px; font-weight: 700; color: #334155; }}
  .stat-chip b {{ color: {accent_color}; }}
  .legend {{ display: flex; gap: 10px; align-items: center; font-size: 11.5px; color: #475569; font-weight: 600; }}
  .lg-dot {{ width: 10px; height: 10px; border-radius: 3px; display: inline-block; margin-right: 4px; vertical-align: middle; }}
  .months-grid {{
    padding: 16px 20px 18px 20px;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
  }}
  .month-card {{
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 11px;
    background: #ffffff;
  }}
  .month-title {{
    font-size: 15px;
    font-weight: 800;
    color: #0f172a;
    margin-bottom: 7px;
    padding-left: 2px;
  }}
  .wd-row {{
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
    margin-bottom: 5px;
    text-align: center;
    font-size: 10.5px;
    font-weight: 700;
    color: #64748b;
  }}
  .week-row {{
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
    margin-bottom: 4px;
  }}
  .week-row:last-child {{ margin-bottom: 0; }}
  .day-cell {{
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 4px 3px 5px 3px;
    background: #ffffff;
    min-height: 44px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .day-cell.empty {{ border: none; background: transparent; }}
  .day-cell.cheap {{ background: #ecfdf5; border-color: #6ee7b7; }}
  .day-cell.best {{ background: #dcfce7; border-color: #16a34a; box-shadow: inset 0 0 0 1px #16a34a; }}
  .day-cell.high {{ background: #fff7ed; border-color: #fed7aa; }}
  .d-top {{ display: flex; justify-content: space-between; align-items: center; padding: 0 2px; }}
  .d-num {{ font-size: 11.5px; font-weight: 800; color: #0f172a; }}
  .d-ap {{ font-size: 8.8px; font-weight: 700; color: #64748b; }}
  .v-mark {{ color: #0284c7; font-weight: 900; margin-left: 1px; }}
  .d-price {{ font-size: 10.8px; font-weight: 800; color: #0f172a; text-align: center; margin-top: 3px; white-space: nowrap; letter-spacing: -0.3px; }}
  .day-cell.best .d-price, .day-cell.cheap .d-price {{ color: #166534; }}
  .day-cell.high .d-price {{ color: #c2410c; }}
  .footer {{
    background: #f8fafc;
    border-top: 1px solid #e2e8f0;
    padding: 10px 22px;
    display: flex;
    justify-content: space-between;
    font-size: 11.5px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div>
        <h1>{esc(title)} · 90 günlük qiymət təqvimi</h1>
        <div class="sub">{days_count} gün · {win} · Bütün aviaşirkətlər · Moskva: yalnız Vnukovo (VKO) / Domodedovo (DME)</div>
      </div>
      <div class="pill">
        <b>Yenilənmə</b>
        {gen_str}
      </div>
    </div>
    <div class="notice">
      ℹ️ Aviasales təqvim qiymətləri (bütün aviaşirkətlər, 1 sərnişin, baqajsız minimum). Satıcı səhifəsində fərdi yoxlanılmamışdır — yoxlanılmış satıcı qiymətləri və aviaşirkət adları 1-ci şəkildədir (✓ işarəli günlər).
    </div>
    <div class="stats-bar">
      <div class="stat-chips">
        <span class="stat-chip">Ən ucuz: <b>{fmt_rub(min_p)}</b></span>
        <span class="stat-chip">Median: <b>{fmt_rub(median_p)}</b></span>
        <span class="stat-chip">Ən baha: <b>{fmt_rub(max_p)}</b></span>
      </div>
      <div class="legend">
        <span><i class="lg-dot" style="background:#dcfce7; border:1px solid #16a34a;"></i>Ən ucuz / ≥15% ucuz</span>
        <span><i class="lg-dot" style="background:#fff7ed; border:1px solid #fed7aa;"></i>Bahalı</span>
        <span>Qiymətlər: <b>₽</b></span>
        <span><b>✓</b> Satıcıda yoxlanılıb</span>
      </div>
    </div>
    <div class="months-grid">
      {"".join(month_blocks)}
    </div>
    <div class="footer">
      <span>Mənbə: Aviasales təqvim məlumatı (explore-api) · Yoxlanılmamış təqvim qiymətləri</span>
      <span>Kliklənən linklər mesajdadır ↓</span>
    </div>
  </div>
</body>
</html>"""


def build_daily_list_html(data, direction, title, header_grad, accent_color):
    """Every day from the start of the window to its end, in date order: 19, 20, 21, 22 ..."""
    days = sorted(
        (data.get("calendar_days") or {}).get(direction) or [],
        key=lambda item: item["date"],
    )
    stats = (data.get("calendar_stats") or {}).get(direction) or {}
    win = fmt_window_az(data["window"][0], data["window"][1])
    gen = data.get("generated", "")
    gen_str = gen.replace("T", ", ") + " MSK" if gen else ""

    median_p = stats.get("median_price") or 0
    min_p = stats.get("min_price") or 0
    max_p = stats.get("max_price") or 0
    cheap_thr = int(round(median_p * 0.85)) if median_p else min_p
    high_thr = int(round(median_p * 1.25)) if median_p else max_p

    # Link for each day goes to the Aviasales search for that day and Moscow airport.
    def day_url(item):
        d = dt.date.fromisoformat(item["date"])
        ap = item.get("airport") or "VKO"
        if direction == "MOW-GYD":
            return f"https://www.aviasales.ru/search/{ap}{d:%d%m}GYD1"
        return f"https://www.aviasales.ru/search/GYD{d:%d%m}{ap}1"

    n_cols = 3
    per_col = (len(days) + n_cols - 1) // n_cols if days else 0
    columns = []
    for c in range(n_cols):
        chunk = days[c * per_col:(c + 1) * per_col]
        rows = []
        prev_month = None
        for item in chunk:
            d = dt.date.fromisoformat(item["date"])
            label, wd = fmt_date_az(item["date"])
            p = item["price"]
            ap = item.get("airport", "")
            cls = "day-row"
            if p == min_p:
                cls += " best"
            elif p <= cheap_thr:
                cls += " cheap"
            elif p >= high_thr:
                cls += " high"
            month_html = ""
            if d.month != prev_month:
                month_html = f'<div class="month-sep">{MONTHS_AZ_FULL[d.month]} {d.year}</div>'
                prev_month = d.month
            rows.append(month_html + f"""
            <a class="{cls}" href="{esc(day_url(item))}">
              <span class="d-date">{esc(label)}</span>
              <span class="d-wd">{esc(wd)}</span>
              <span class="d-ap">{esc(ap)}</span>
              <span class="d-price">{fmt_rub(p)}</span>
            </a>""")
        if rows:
            columns.append(f"""
            <div class="day-col">
              <div class="col-head"><span>Tarix</span><span>Gün</span><span>Liman</span><span>Qiymət</span></div>
              {"".join(rows)}
            </div>""")

    first_label = fmt_date_az(days[0]["date"])[0] if days else ""
    last_label = fmt_date_az(days[-1]["date"])[0] if days else ""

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
    padding: 18px;
  }}
  .card {{
    background: #ffffff;
    border-radius: 20px;
    overflow: hidden;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
    border: 1px solid #e2e8f0;
  }}
  .header {{
    background: {header_grad};
    color: #ffffff;
    padding: 18px 24px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }}
  .header h1 {{ font-size: 24px; font-weight: 800; }}
  .header .sub {{ margin-top: 5px; font-size: 14px; color: rgba(255,255,255,0.9); font-weight: 500; }}
  .pill {{
    background: rgba(255,255,255,0.16);
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 12px;
    padding: 8px 12px;
    text-align: right;
    font-size: 12px;
    line-height: 1.4;
    white-space: nowrap;
  }}
  .pill b {{ font-size: 13.5px; display: block; }}
  .notice {{
    background: #eff6ff;
    border-bottom: 1px solid #bfdbfe;
    color: #1e3a8a;
    padding: 10px 22px;
    font-size: 13px;
    line-height: 1.45;
    font-weight: 600;
  }}
  .stats-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    padding: 11px 22px;
    background: #f8fafc;
    border-bottom: 1px solid #e2e8f0;
    font-size: 13px;
  }}
  .stat-chips {{ display: flex; gap: 10px; flex-wrap: wrap; }}
  .stat-chip {{ background: #fff; border: 1px solid #e2e8f0; padding: 4px 10px; border-radius: 8px; font-weight: 700; color: #334155; }}
  .stat-chip b {{ color: {accent_color}; }}
  .legend {{ display: flex; gap: 12px; align-items: center; font-size: 12px; color: #475569; font-weight: 600; }}
  .lg-dot {{ width: 10px; height: 10px; border-radius: 3px; display: inline-block; margin-right: 4px; vertical-align: middle; }}
  .cols {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 12px;
    padding: 14px 16px 16px;
    align-items: start;
  }}
  .day-col {{ border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; }}
  .col-head {{
    display: grid;
    grid-template-columns: 1.25fr 0.75fr 0.7fr 1.2fr;
    gap: 4px;
    padding: 7px 9px;
    background: #f1f5f9;
    font-size: 12px;
    font-weight: 800;
    color: #475569;
  }}
  .col-head span:last-child {{ text-align: right; }}
  .month-sep {{
    padding: 6px 9px 4px;
    background: {accent_color};
    color: #fff;
    font-size: 13px;
    font-weight: 800;
  }}
  .day-row {{
    display: grid;
    grid-template-columns: 1.25fr 0.75fr 0.7fr 1.2fr;
    gap: 4px;
    align-items: center;
    padding: 6px 9px;
    border-top: 1px solid #eef2f7;
    text-decoration: none;
    color: #0f172a;
    font-size: 14px;
    background: #fff;
  }}
  .d-date {{ font-weight: 800; white-space: nowrap; }}
  .d-wd {{ color: #64748b; font-size: 12.5px; }}
  .d-ap {{ color: #334155; font-size: 12.5px; font-weight: 700; }}
  .d-price {{ text-align: right; font-weight: 800; white-space: nowrap; }}
  .day-row.cheap {{ background: #f0fdf4; }}
  .day-row.cheap .d-price {{ color: #15803d; }}
  .day-row.best {{ background: #dcfce7; box-shadow: inset 0 0 0 2px #16a34a; }}
  .day-row.best .d-price {{ color: #166534; }}
  .day-row.high .d-price {{ color: #c2410c; }}
  .footer {{
    display: flex;
    justify-content: space-between;
    padding: 10px 22px 14px;
    font-size: 12px;
    color: #64748b;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div>
        <h1>{esc(title)} · Günlük biletlər</h1>
        <div class="sub">{esc(first_label)} – {esc(last_label)} · {len(days)} gün, ardıcıl: 19, 20, 21, 22... · Bütün aviaşirkətlər · Moskva: yalnız Vnukovo (VKO) / Domodedovo (DME)</div>
      </div>
      <div class="pill"><b>Yenilənmə</b>{esc(gen_str)}</div>
    </div>
    <div class="notice">Günlər {esc(win)} aralığında tarix sırası ilə düzülüb: hər sütunu yuxarıdan aşağı oxuyun, sonra sağdakı sütuna keçin. Qiymətlər Aviasales təqvimindəki ən ucuz qiymətlərdir (1 sərnişin, baqajsız minimum).</div>
    <div class="stats-bar">
      <div class="stat-chips">
        <span class="stat-chip">Ən ucuz: <b>{fmt_rub(min_p)}</b></span>
        <span class="stat-chip">Median: <b>{fmt_rub(median_p)}</b></span>
        <span class="stat-chip">Ən baha: <b>{fmt_rub(max_p)}</b></span>
      </div>
      <div class="legend">
        <span><span class="lg-dot" style="background:#16a34a"></span>Ən ucuz</span>
        <span><span class="lg-dot" style="background:#86efac"></span>≥15% ucuz</span>
        <span><span class="lg-dot" style="background:#fdba74"></span>Bahalı</span>
      </div>
    </div>
    <div class="cols">
      {"".join(columns)}
    </div>
    <div class="footer">
      <span>Mənbə: Aviasales təqvim məlumatı</span>
      <span>Dövr: {esc(win)}</span>
    </div>
  </div>
</body>
</html>"""

def render_all(in_json, out_prefix=None):
    data = json.load(open(in_json, encoding="utf-8"))
    if out_prefix:
        p1 = str(out_prefix)
        p2 = str(BASE_DIR / "card_2_cal_mow_gyd.png")
        p3 = str(BASE_DIR / "card_3_cal_gyd_mow.png")
    else:
        p1 = str(BASE_DIR / "card_1_top.png")
        p2 = str(BASE_DIR / "card_2_cal_mow_gyd.png")
        p3 = str(BASE_DIR / "card_3_cal_gyd_mow.png")

    jobs = [
        (build_top_html(data), str(BASE_DIR / "card.html"), p1),
        (build_daily_list_html(data, "MOW-GYD", "Moskva → Bakı", "linear-gradient(135deg, #0369a1 0%, #0284c7 100%)", "#0284c7"), str(BASE_DIR / "cal_mow_gyd.html"), p2),
        (build_daily_list_html(data, "GYD-MOW", "Bakı → Moskva", "linear-gradient(135deg, #047857 0%, #059669 100%)", "#059669"), str(BASE_DIR / "cal_gyd_mow.html"), p3),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, **chrome_kwargs())
        page = browser.new_page(viewport={"width": 920, "height": 1200}, device_scale_factor=2)
        for html_str, html_path, png_path in jobs:
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html_str)
            page.goto(f"file://{html_path}")
            page.wait_for_timeout(250)
            page.locator("body").screenshot(path=png_path)
            print("Saved:", png_path, os.path.getsize(png_path), "bytes")
        browser.close()

    # Keep latest_card.png in sync with card_1_top.png
    latest = str(BASE_DIR / "latest_card.png")
    if os.path.abspath(p1) != os.path.abspath(latest):
        shutil.copyfile(p1, latest)
    return [p1, p2, p3]

def main():
    in_json = sys.argv[1] if len(sys.argv) > 1 else str(BASE_DIR / "azal_daily_result.json")
    out_p1 = sys.argv[2] if len(sys.argv) > 2 else None
    render_all(in_json, out_p1)

if __name__ == "__main__":
    main()
