#!/usr/bin/env python3
NL=chr(10)
"""Daily AZAL (J2) cheapest one-way fares, MOW<->GYD, from tomorrow up to 3 months ahead.
Step 1: keyless Aviasales calendar (explore-api) with filters[airlines]=J2 -> candidate cheapest dates + 90-day median.
Step 2: headless Chrome opens Aviasales search for candidate dates and reads the
        search results JSON (seller-level proposals, baggage weight, refundability). No API key needed.
Step 3: check AZAL public Telegram channel and Google News RSS for active campaigns (fault-tolerant).
Output: JSON + Telegram-ready text (printed)."""
import json, subprocess, sys, os, statistics, datetime as dt
from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent
os.chdir(BASE_DIR)

from campaigns import fetch_campaigns, active_conditional_offers, AZAL_TG_URL

def chrome_kwargs():
    for c in ('/usr/bin/google-chrome','/usr/bin/google-chrome-stable','/usr/bin/chromium','/usr/bin/chromium-browser'):
        if os.path.exists(c): return {'executable_path': c}
    return {}
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
PAIRS={"MOW-GYD":[("VKO","GYD"),("DME","GYD"),("SVO","GYD")],
       "GYD-MOW":[("GYD","VKO"),("GYD","DME"),("GYD","SVO")]}

def calendar(o,d,start,end,extra="&filters[airlines]=J2"):
    u=("https://explore-api.aviasales.ru/api/v7/calendar.json?one_way=true&currency=rub&brand=AS&locale=ru_RU"
       f"&depart_date_from={start}&depart_date_to={end}&origin_type=airport&destination_type=airport"
       f"&origin_iata={o}&destination_iata={d}{extra}")
    out=subprocess.run(["curl","-sg","--max-time","30","-A",UA,"-H","Origin: https://www.aviasales.ru",u],capture_output=True,text=True).stdout
    return [x for x in json.loads(out)["prices"] if x["state"]=="EXISTS"]

def calendar_direction(direction,start,end,n):
    best={}
    for o,d in PAIRS[direction]:
        for x in calendar(o,d,start,end):
            if x["depart_date"] not in best or x["price"]<best[x["depart_date"]]:
                best[x["depart_date"]]=x["price"]
    vals=list(best.values())
    median_price=int(round(statistics.median(vals))) if vals else None
    stats={
        "median_price": median_price,
        "days_count": len(vals),
        "threshold_15pct": int(round(median_price * 0.85)) if median_price else None,
    }
    top_cands=sorted(best.items(), key=lambda kv:(kv[1],kv[0]))[:n]
    return top_cands, stats

def search_url(direction,date):
    o,d=direction.split("-"); dd=dt.date.fromisoformat(date)
    return f"https://www.aviasales.ru/search/{o}{dd:%d%m}{d}1"

def live(urls, wait_ms=35000):
    from playwright.sync_api import sync_playwright
    res={}
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True, **chrome_kwargs(), args=["--disable-blink-features=AutomationControlled"])
        ctx=b.new_context(locale="ru-RU", user_agent=UA, viewport={"width":1400,"height":1000})
        for url in urls:
            pg=ctx.new_page(); caps=[]
            def on_resp(r,caps=caps):
                if "tickets-api" in r.url and "results" in r.url:
                    try: caps.append(r.text())
                    except Exception: pass
            pg.on("response", on_resp)
            try:
                pg.goto(url, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(wait_ms)
            except Exception as e:
                print("ERR", url, e, file=sys.stderr)
            res[url]=caps; pg.close()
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

def parse(caps):
    """returns list of J2 nonstop flights with seller offers, baggage weight & refundability"""
    agents={}; flights={}
    for c in caps:
        if not c.startswith('['): continue
        for d in json.loads(c):
            agents.update(d.get("agents") or {})
            legs=d.get("flight_legs",[])
            ts=list(d.get("tickets",[]))
            for x in d.get("direct_flights_v2") or []: ts.append(x["cheapest_ticket"])
            for t in ts:
                fl=[legs[i] for s in t["segments"] for i in s["flights"]]
                if len(fl)!=1 or fl[0]["operating_carrier_designator"]["carrier"]!="J2": continue
                l=fl[0]
                key=(l["origin"],l["destination"],l["local_departure_date_time"],l["local_arrival_date_time"],"J2"+l["operating_carrier_designator"]["number"])
                for pr in t["proposals"]:
                    ft=list(pr["flight_terms"].values())[0]
                    if ft["marketing_carrier_designator"]["carrier"]!="J2": continue
                    a=agents.get(str(pr["agent_id"]),{}).get("label",{}).get("ru",{}).get("default",str(pr["agent_id"]))
                    has_bag=bool(ft.get("total_baggage_count"))
                    bag_kg, handbag_kg, refundable = _extract_tariff_meta(ft, has_bag)
                    flights.setdefault(key,[]).append((pr["price"]["value"], a, has_bag, bag_kg, handbag_kg, refundable))
    out=[]
    for k,rows in flights.items():
        def best(bag_flag):
            m={}
            for p,a,b,bag_kg,hb_kg,ref in rows:
                if b!=bag_flag: continue
                if a not in m or p<m[a][0]:
                    m[a]=(p, bag_kg, hb_kg, ref)
            ranked=sorted([(v[0], a, v[1], v[2], v[3]) for a,v in m.items()])
            offers=[[p,a] for p,a,_,_,_ in ranked]
            info=None
            if ranked:
                _, _, bag_kg, hb_kg, ref = ranked[0]
                info={}
                if bag_kg is not None: info["bag_kg"]=bag_kg
                if hb_kg is not None: info["handbag_kg"]=hb_kg
                if ref is not None: info["refundable"]=ref
            return offers, info
        nobag, nobag_info = best(False)
        bag, bag_info = best(True)
        item={"from":k[0],"to":k[1],"dep":k[2],"arr":k[3],"flight":k[4],"nobag":nobag,"bag":bag}
        if nobag_info: item["nobag_info"]=nobag_info
        if bag_info: item["bag_info"]=bag_info
        out.append(item)
    out.sort(key=lambda f:(f["nobag"][0][0] if f["nobag"] else 10**9))
    return out

def main():
    today=dt.date.today()
    start=(today+dt.timedelta(days=1)).isoformat(); end=(today+dt.timedelta(days=90)).isoformat()
    n_cand=int(sys.argv[1]) if len(sys.argv)>1 else 8
    top=5
    plan=[]
    calendar_stats={}
    for direction in PAIRS:
        cands, stats = calendar_direction(direction,start,end,n_cand)
        calendar_stats[direction]=stats
        for date,price in cands:
            plan.append((direction,date,price,search_url(direction,date)))
    live_res=live([p[3] for p in plan])
    result={
        "window":[start,end],
        "generated":dt.datetime.now().isoformat(timespec="minutes"),
        "calendar_stats":calendar_stats,
        "directions":{},
    }
    for direction,date,cprice,url in plan:
        fl=parse(live_res.get(url,[]))
        if not fl or not fl[0]["nobag"]: continue
        best_offer=fl[0]["nobag"][0]
        median_p=calendar_stats.get(direction,{}).get("median_price")
        pct_below=round((1 - best_offer[0] / median_p) * 100, 1) if median_p else None
        is_discount=bool(median_p and best_offer[0] <= median_p * 0.85)
        result["directions"].setdefault(direction,[]).append({
            "date":date,
            "calendar_price":cprice,
            "median_price":median_p,
            "pct_below_median":pct_below,
            "is_discount_moment":is_discount,
            "url":url,
            "flights":fl,
            "best":best_offer,
        })
    for d in result["directions"]:
        result["directions"][d].sort(key=lambda r:(r["best"][0],r["date"]))
        result["directions"][d]=result["directions"][d][:top]

    # Fault-tolerant campaign check: never block the price card if a source fails
    try:
        result["campaigns"]=fetch_campaigns(today)
    except Exception as e:
        print("WARN campaigns fetch failed:", e, file=sys.stderr)
        result["campaigns"]={
            "checked_at": dt.datetime.now().isoformat(timespec="minutes"),
            "active_sales": [],
            "conditional_offers": active_conditional_offers(today),
            "sources_status": {"error": str(e)},
            "azal_telegram_url": AZAL_TG_URL,
        }

    json.dump(result,open("azal_daily_result.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    lines=["AZAL (J2) ucuz biletler, {} - {}, birterefli, 1 sernisin, RUB".format(start,end)]
    for d,rows in result["directions"].items():
        med=calendar_stats.get(d,{}).get("median_price")
        lines.append(NL+d.replace('-',' -> ')+(f" (90g median: {med} RUB)" if med else ""))
        for r in rows:
            f=r["flights"][0]
            sellers=", ".join("{} {}".format(a,p) for p,a in f["nobag"][:3])
            bag=(" | baqajla: {} {}".format(f["bag"][0][1], f["bag"][0][0])) if f["bag"] else ""
            dm=" [ENDIRIM ANI]" if r.get("is_discount_moment") else ""
            lines.append("- {} {} {}->{} {}-{}: {} RUB{}{}{}  {}".format(r['date'], f['flight'], f['from'], f['to'], f['dep'][11:], f['arr'][11:], sellers, bag, dm, NL, r['url']))
    print(NL.join(lines))
if __name__=="__main__": main()
