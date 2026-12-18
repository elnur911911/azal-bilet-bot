#!/usr/bin/env python3
"""Daily cheapest one-way fares across ALL airlines, MOW<->GYD, from tomorrow up to 90 days ahead.
Step 1: keyless Aviasales calendar (explore-api, all airlines) -> full 90-day calendar + candidate cheapest dates + 90-day median.
Step 2: headless Chrome opens Aviasales search for candidate dates (4 pages concurrently) and reads the
        search results JSON (all airlines, direct & 1-stop, seller-level proposals, baggage weight, refundability).
Step 3: check AZAL public Telegram channel and Google News RSS for active campaigns (fault-tolerant).
Output: JSON (azal_daily_result.json) + concise text summary."""
import json, subprocess, sys, os, statistics, datetime as dt
from pathlib import Path

NL = chr(10)
BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)

from campaigns import fetch_campaigns, active_conditional_offers, AZAL_TG_URL

def chrome_kwargs():
    for c in ('/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser'):
        if os.path.exists(c):
            return {'executable_path': c}
    return {}

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
PAIRS = {
    # Moscow side: only Vnukovo (VKO) and Domodedovo (DME); Sheremetyevo (SVO) and Zhukovsky (ZIA) excluded.
    "MOW-GYD": [("VKO", "GYD"), ("DME", "GYD")],
    "GYD-MOW": [("GYD", "VKO"), ("GYD", "DME")],
}

ALLOWED_MOW = {"VKO", "DME"}


def mow_airport(direction, f):
    """Moscow-side airport of a flight (origin for MOW->GYD, final destination for GYD->MOW)."""
    return f["from"] if direction == "MOW-GYD" else f["to"]


def keep_flight(direction, f):
    """Keep only flights that depart from / arrive at VKO or DME in Moscow and do not connect via SVO/ZIA."""
    if mow_airport(direction, f) not in ALLOWED_MOW:
        return False
    if f.get("via") in ("SVO", "ZIA"):
        return False
    other = f["to"] if direction == "MOW-GYD" else f["from"]
    return other == "GYD"


AIRLINE_DISPLAY = {
    "J2": "AZAL",
    "UT": "Utair",
    "U6": "Ural Airlines",
    "SU": "Aeroflot",
    "FV": "Rossiya",
    "DP": "Pobeda",
    "S7": "S7 Airlines",
    "A4": "Azimuth",
    "WZ": "Red Wings",
    "N4": "Nordwind",
    "5N": "Smartavia",
    "IO": "IrAero",
    "PC": "Pegasus",
    "VF": "AJet",
    "TK": "Turkish Airlines",
    "FZ": "flydubai",
    "G9": "Air Arabia",
    "3L": "Air Arabia Abu Dhabi",
    "B2": "Belavia",
    "HY": "Uzbekistan Airways",
    "KC": "Air Astana",
    "DV": "SCAT",
    "EY": "Etihad",
    "QR": "Qatar Airways",
    "EK": "Emirates",
}

def calendar(o, d, start, end, extra=""):
    u = (
        "https://explore-api.aviasales.ru/api/v7/calendar.json?one_way=true&currency=rub&brand=AS&locale=ru_RU"
        f"&depart_date_from={start}&depart_date_to={end}&origin_type=airport&destination_type=airport"
        f"&origin_iata={o}&destination_iata={d}{extra}"
    )
    out = subprocess.run(
        ["curl", "-sg", "--max-time", "30", "-A", UA, "-H", "Origin: https://www.aviasales.ru", u],
        capture_output=True, text=True
    ).stdout
    data = json.loads(out) if out.strip() else {}
    return [x for x in data.get("prices", []) if x.get("state") == "EXISTS"]

def calendar_direction(direction, start, end, n):
    best = {}  # date -> (price, moscow_airport)
    for o, d in PAIRS[direction]:
        mow_ap = o if direction == "MOW-GYD" else d
        for x in calendar(o, d, start, end, extra=""):
            dt_s = x["depart_date"]
            p = int(round(x["price"]))
            if mow_ap not in ALLOWED_MOW:
                continue
            if dt_s not in best or p < best[dt_s][0]:
                best[dt_s] = (p, mow_ap)
    vals = [v[0] for v in best.values()]
    median_price = int(round(statistics.median(vals))) if vals else None
    stats = {
        "median_price": median_price,
        "min_price": min(vals) if vals else None,
        "max_price": max(vals) if vals else None,
        "days_count": len(vals),
        "threshold_15pct": int(round(median_price * 0.85)) if median_price else None,
    }
    calendar_days = [
        {"date": dt_s, "price": best[dt_s][0], "airport": best[dt_s][1]}
        for dt_s in sorted(best.keys())
    ]
    # Pick candidates from every month in the window, starting with the current month,
    # so the detailed list is not limited to whichever single month is cheapest overall.
    by_month = {}
    for dt_s in best:
        by_month.setdefault(dt_s[:7], []).append((dt_s, best[dt_s][0]))
    months = sorted(by_month)
    top_cands = []
    if months:
        per_month = max(2, -(-n // len(months)))  # at least 2 per month, so a failed date has a backup
        for m in months:
            ranked = sorted(by_month[m], key=lambda kv: (kv[1], kv[0]))
            top_cands.extend(ranked[:per_month])
    top_cands.sort(key=lambda kv: kv[0])
    return top_cands, stats, calendar_days

def search_url(direction, date, mow_ap="VKO"):
    """Airport-specific Aviasales search (VKO or DME), never the MOW city code, so excluded airports are not shown."""
    dd = dt.date.fromisoformat(date)
    if direction == "MOW-GYD":
        return f"https://www.aviasales.ru/search/{mow_ap}{dd:%d%m}GYD1"
    return f"https://www.aviasales.ru/search/GYD{dd:%d%m}{mow_ap}1"

def live(urls, wait_ms=28000, concurrency=4):
    from playwright.sync_api import sync_playwright
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch(
            headless=True,
            **chrome_kwargs(),
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx = b.new_context(locale="ru-RU", user_agent=UA, viewport={"width": 1400, "height": 1000})
        for i in range(0, len(urls), concurrency):
            batch = urls[i:i + concurrency]
            pages = []
            for url in batch:
                pg = ctx.new_page()
                caps = []
                def make_cb(c_list):
                    def on_resp(r):
                        if "tickets-api" in r.url and "results" in r.url:
                            try:
                                c_list.append(r.text())
                            except Exception:
                                pass
                    return on_resp
                pg.on("response", make_cb(caps))
                try:
                    pg.goto(url, wait_until="domcontentloaded", timeout=60000)
                except Exception as e:
                    print("ERR", url, e, file=sys.stderr)
                pages.append((url, pg, caps))
            if pages:
                pages[0][1].wait_for_timeout(wait_ms)
            for url, pg, caps in pages:
                res[url] = caps
                try:
                    pg.close()
                except Exception:
                    pass
        b.close()
    return res

def _extract_tariff_meta(ft, has_bag):
    bag_kg = None
    if has_bag:
        bag_obj = ft.get("baggage")
        if isinstance(bag_obj, dict) and isinstance(bag_obj.get("weight"), (int, float)) and bag_obj["weight"] > 0:
            bag_kg = int(bag_obj["weight"])
    handbag_kg = None
    hb_obj = ft.get("handbags")
    if isinstance(hb_obj, dict) and isinstance(hb_obj.get("weight"), (int, float)) and hb_obj["weight"] > 0:
        handbag_kg = int(hb_obj["weight"])
    refundable = None
    ati = ft.get("additional_tariff_info")
    if isinstance(ati, dict):
        rbf = ati.get("return_before_flight")
        if isinstance(rbf, dict) and isinstance(rbf.get("available"), bool):
            refundable = rbf["available"]
    return bag_kg, handbag_kg, refundable

def _airline_name(code, airlines_map):
    if code in AIRLINE_DISPLAY:
        return AIRLINE_DISPLAY[code]
    info = airlines_map.get(code)
    if isinstance(info, dict):
        name_obj = info.get("name")
        if isinstance(name_obj, dict):
            ru = name_obj.get("ru")
            if isinstance(ru, dict) and ru.get("default"):
                return ru["default"]
            en = name_obj.get("en")
            if isinstance(en, dict) and en.get("default"):
                return en["default"]
        elif isinstance(name_obj, str) and name_obj:
            return name_obj
        ru = info.get("ru")
        if isinstance(ru, dict) and ru.get("default"):
            return ru["default"]
    return code

def parse(caps):
    """Returns list of flights across ALL airlines (direct and 1-stop) with seller offers, baggage & refundability."""
    agents = {}
    airlines_map = {}
    flights = {}
    for c in caps:
        if not c.startswith('['):
            continue
        try:
            chunks = json.loads(c)
        except Exception:
            continue
        for d in chunks:
            agents.update(d.get("agents") or {})
            airlines_map.update(d.get("airlines") or {})
            legs = d.get("flight_legs", [])
            ts = list(d.get("tickets", []))
            for x in d.get("direct_flights_v2") or []:
                if isinstance(x, dict) and x.get("cheapest_ticket"):
                    ts.append(x["cheapest_ticket"])
            for t in ts:
                fl = [legs[i] for s in t.get("segments", []) for i in s.get("flights", [])]
                if not fl or len(fl) > 2:
                    continue
                l0, l_last = fl[0], fl[-1]
                carrier = l0["operating_carrier_designator"]["carrier"]
                fl_num = carrier + str(l0["operating_carrier_designator"]["number"])
                stops = len(fl) - 1
                via = l0["destination"] if stops == 1 else None
                key = (
                    l0["origin"],
                    l_last["destination"],
                    l0["local_departure_date_time"],
                    l_last["local_arrival_date_time"],
                    fl_num,
                    carrier,
                    stops,
                    via,
                )
                for pr in t.get("proposals", []):
                    fts = list((pr.get("flight_terms") or {}).values())
                    if not fts:
                        continue
                    ft = fts[0]
                    a = agents.get(str(pr["agent_id"]), {}).get("label", {}).get("ru", {}).get("default", str(pr["agent_id"]))
                    has_bag = bool(ft.get("total_baggage_count"))
                    bag_kg, handbag_kg, refundable = _extract_tariff_meta(ft, has_bag)
                    flights.setdefault(key, []).append((int(round(pr["price"]["value"])), a, has_bag, bag_kg, handbag_kg, refundable))

    out = []
    for k, rows in flights.items():
        def best(bag_flag):
            m = {}
            for p, a, b, bag_kg, hb_kg, ref in rows:
                if b != bag_flag:
                    continue
                if a not in m or p < m[a][0]:
                    m[a] = (p, bag_kg, hb_kg, ref)
            ranked = sorted([(v[0], a, v[1], v[2], v[3]) for a, v in m.items()])
            offers = [[p, a] for p, a, _, _, _ in ranked]
            info = None
            if ranked:
                _, _, bag_kg, hb_kg, ref = ranked[0]
                info = {}
                if bag_kg is not None:
                    info["bag_kg"] = bag_kg
                if hb_kg is not None:
                    info["handbag_kg"] = hb_kg
                if ref is not None:
                    info["refundable"] = ref
            return offers, info

        nobag, nobag_info = best(False)
        bag, bag_info = best(True)
        if not nobag and not bag:
            continue
        carrier = k[5]
        item = {
            "from": k[0],
            "to": k[1],
            "dep": k[2],
            "arr": k[3],
            "flight": k[4],
            "carrier": carrier,
            "airline": _airline_name(carrier, airlines_map),
            "stops": k[6],
            "nobag": nobag,
            "bag": bag,
        }
        if k[7]:
            item["via"] = k[7]
        if nobag_info:
            item["nobag_info"] = nobag_info
        if bag_info:
            item["bag_info"] = bag_info
        out.append(item)

    out.sort(key=lambda f: (f["nobag"][0][0] if f["nobag"] else (f["bag"][0][0] if f["bag"] else 10**9)))
    return out

def main():
    today = dt.date.today()
    start = (today + dt.timedelta(days=1)).isoformat()
    end = (today + dt.timedelta(days=90)).isoformat()
    n_cand = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    top = int(sys.argv[2]) if len(sys.argv) > 2 else 6

    plan = []
    calendar_stats = {}
    calendar_days = {}
    for direction in PAIRS:
        cands, stats, days = calendar_direction(direction, start, end, n_cand)
        calendar_stats[direction] = stats
        calendar_days[direction] = days
        for date, price in cands:
            for ap in sorted(ALLOWED_MOW):
                plan.append((direction, date, price, ap, search_url(direction, date, ap)))

    live_res = live([p[4] for p in plan], wait_ms=30000, concurrency=4)

    result = {
        "moscow_airports": sorted(ALLOWED_MOW),
        "window": [start, end],
        "generated": dt.datetime.now().isoformat(timespec="minutes"),
        "calendar_stats": calendar_stats,
        "calendar_days": calendar_days,
        "airlines_found": [],
        "directions": {},
    }
    airlines_seen = {}

    merged = {}  # (direction, date) -> row; flights from the VKO and DME searches combined
    for direction, date, cprice, ap, url in plan:
        fl = [f for f in parse(live_res.get(url, [])) if keep_flight(direction, f)]
        if not fl:
            continue
        row = merged.setdefault((direction, date), {
            "date": date,
            "calendar_price": cprice,
            "flights": [],
            "urls": {},
        })
        row["urls"][ap] = url
        seen = {(f["from"], f["to"], f["dep"], f["arr"], f["flight"]) for f in row["flights"]}
        for f in fl:
            k = (f["from"], f["to"], f["dep"], f["arr"], f["flight"])
            if k not in seen:
                seen.add(k)
                row["flights"].append(f)

    def price_of(f):
        if f["nobag"]:
            return f["nobag"][0][0]
        if f["bag"]:
            return f["bag"][0][0]
        return 10**9

    for (direction, date), row in merged.items():
        row["flights"].sort(key=price_of)
        fl = row["flights"]
        if not fl or not fl[0]["nobag"]:
            continue
        for f in fl:
            airlines_seen[f["carrier"]] = f["airline"]
        best_offer = fl[0]["nobag"][0]
        best_ap = mow_airport(direction, fl[0])
        url = row["urls"].get(best_ap) or search_url(direction, date, best_ap)
        median_p = calendar_stats.get(direction, {}).get("median_price")
        pct_below = round((1 - best_offer[0] / median_p) * 100, 1) if median_p else None
        is_discount = bool(median_p and best_offer[0] <= median_p * 0.85)
        result["directions"].setdefault(direction, []).append({
            "date": date,
            "calendar_price": row["calendar_price"],
            "median_price": median_p,
            "pct_below_median": pct_below,
            "is_discount_moment": is_discount,
            "url": url,
            "moscow_airport": best_ap,
            "flights": fl[:8],
            "best": best_offer,
        })

    for d in result["directions"]:
        rows = result["directions"][d]
        by_month = {}
        for r in rows:
            by_month.setdefault(r["date"][:7], []).append(r)
        chosen = []
        # First take the cheapest verified date of each month, beginning with the current month.
        for m in sorted(by_month):
            chosen.append(min(by_month[m], key=lambda r: (r["best"][0], r["date"])))
        chosen_dates = {r["date"] for r in chosen}
        rest = sorted(
            [r for r in rows if r["date"] not in chosen_dates],
            key=lambda r: (r["best"][0], r["date"]),
        )
        # Fill the remaining places with the next cheapest dates, spread across months.
        while len(chosen) < top and rest:
            counts = {}
            for r in chosen:
                counts[r["date"][:7]] = counts.get(r["date"][:7], 0) + 1
            rest.sort(key=lambda r: (counts.get(r["date"][:7], 0), r["best"][0], r["date"]))
            chosen.append(rest.pop(0))
        chosen = chosen[:top]
        chosen.sort(key=lambda r: r["date"])
        result["directions"][d] = chosen

    result["airlines_found"] = sorted(
        [{"code": k, "name": v} for k, v in airlines_seen.items()],
        key=lambda x: x["name"].lower()
    )

    # Fault-tolerant campaign check: never block the price card if a source fails
    try:
        result["campaigns"] = fetch_campaigns(today)
    except Exception as e:
        print("WARN campaigns fetch failed:", e, file=sys.stderr)
        result["campaigns"] = {
            "checked_at": dt.datetime.now().isoformat(timespec="minutes"),
            "active_sales": [],
            "conditional_offers": active_conditional_offers(today),
            "sources_status": {"error": str(e)},
            "azal_telegram_url": AZAL_TG_URL,
        }

    with open("azal_daily_result.json", "w", encoding="utf-8") as fp:
        json.dump(result, fp, ensure_ascii=False, indent=1)

    lines = [f"Moskva <-> Baki ucuz biletler (butun aviasirketler), {start} - {end}, birterefli, 1 sernisin, RUB"]
    lines.append("Tapilan aviasirketler: " + ", ".join(f'{a["name"]} ({a["code"]})' for a in result["airlines_found"]))
    for d, rows in result["directions"].items():
        med = calendar_stats.get(d, {}).get("median_price")
        dcnt = calendar_stats.get(d, {}).get("days_count", 0)
        lines.append(NL + d.replace('-', ' -> ') + f" ({dcnt} gun teqvim, median: {med} RUB)")
        for r in rows:
            f = r["flights"][0]
            sellers = ", ".join(f"{a} {p}" for p, a in f["nobag"][:3])
            bag = f" | baqajla: {f['bag'][0][1]} {f['bag'][0][0]}" if f["bag"] else ""
            dm = " [ENDIRIM ANI]" if r.get("is_discount_moment") else ""
            st = "birbasa" if f.get("stops", 0) == 0 else f"{f['stops']} aktarma"
            lines.append(f"- {r['date']} {f['airline']} ({f['flight']}, {st}) {f['from']}->{f['to']} {f['dep'][11:]}-{f['arr'][11:]}: {sellers} RUB{bag}{dm}")
    print(NL.join(lines))

if __name__ == "__main__":
    main()
