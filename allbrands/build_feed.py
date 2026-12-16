"""PD all-brands nightly feed (16 Dec 2026, v2).
Reads every brand's full Shopify catalogue, finds styles that are NOT on partydresses.com.au,
and writes allbrands/pd-all-brands.xml for ONE WP All Import import ("PD All Brands - missing styles").
- Every link carries May's affiliate ID. A brand with no affiliate link format set is skipped (never a plain brand link).
- Products this feed creates have SKUs starting "PDA-". If a style later arrives through a brand's own
  feed, it is dropped from this file, and the import moves its PDA- copy to Draft (no doubles).
"""
import json, re, time, html, sys, urllib.parse, urllib.request
from xml.sax.saxutils import escape

PD = "https://partydresses.com.au"
UA = {"User-Agent": "Mozilla/5.0 (PD feed bot; hello@partydresses.com.au)"}

def enc(u): return urllib.parse.quote(u, safe="")
BRANDS = [
  # name shown on PD, shop domain, affiliate link builder (None = skip brand until set)
  {"key":"SC",  "site":"https://saltycrush.com",          "brand":"Salty Crush",
   "link":lambda u,p: "https://saltycrush.sjv.io/WO2o1e?u="+enc(u)},
  {"key":"BI",  "site":"https://blueillusion.com",        "brand":"Blue Illusion",
   "link":lambda u,p: f"https://blueillusion.sjv.io/c/7426706/3273233/41456?prodsku={p['id']}&u={enc(u)}&intsrc=CATF_27037"},
  {"key":"SF",  "site":"https://www.stfrock.com.au",      "brand":"St Frock",
   "link":lambda u,p: f"https://stfrock.pxf.io/c/7426706/4030739/57514?prodsku={p['id']}&u={enc(u)}&intsrc=CATF_36596"},
  {"key":"NNL", "site":"https://needsnolabel.com",        "brand":"Needs No Label",
   "link":lambda u,p: "https://www.awin1.com/cread.php?awinmid=78586&awinaffid=3127246&ued="+enc(u)},
  {"key":"WB",  "site":"https://willandbear.com",         "brand":"Will & Bear",
   "link":lambda u,p: "https://www.awin1.com/cread.php?awinmid=119813&awinaffid=3127246&ued="+enc(u)},
  {"key":"LL",  "site":"https://www.loulouaustralia.com.au","brand":"Lou Lou",
   "link":lambda u,p: "https://t.cfjump.com/95042/t/94149?Url="+enc(u)},
  {"key":"WCO", "site":"https://whiteandco.com.au",       "brand":"White & Co",
   "link":lambda u,p: "https://t.cfjump.com/95042/t/88540?Url="+enc(u)},
]
SC_VENDORS = {"jaase":"Jaase","verali":"Verali","human shoes":"HUMAN SHOES","billini":"BILLINI"}
SKIP_TYPES = {"decor","toilt","vm","books","candl","homewares","home","gift card","gift cards"}
SKIP_WORDS = re.compile(r"gift card|shipping insurance|laundry bag|\bvase\b|candle|diffuser|perfume|\bsoap\b|sachet|\bbook\b|tea light|sculpture|\bbowl\b|\bjug\b|\bpot\b|hand cream|\btray\b|umbrella", re.I)

def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if i == tries-1: raise
            time.sleep(10*(i+1))

def shop_products(site):
    out, page = [], 1
    while True:
        j = get(f"{site}/products.json?limit=250&page={page}")
        ps = j.get("products", [])
        if not ps: break
        out += ps; page += 1; time.sleep(2)
    return out

def norm(s):
    s = html.unescape(str(s)).lower(); s = re.sub(r"\|.*", "", s)
    return re.sub(r"[^a-z0-9]", "", s)

def pd_products():
    """Published products on PD (public WooCommerce Store API): name + sku."""
    names, handles, ours, page = set(), set(), {}, 1
    while True:
        try: ps = get(f"{PD}/wp-json/wc/store/v1/products?per_page=100&page={page}")
        except Exception as e:
            if page == 1: raise
            break
        if not ps: break
        for p in ps:
            sku = p.get("sku") or ""
            if sku.startswith("PDA-"): ours[sku] = p.get("name")
            else:
                names.add(norm(p.get("name")))
                u = urllib.parse.unquote(urllib.parse.unquote(((p.get("add_to_cart") or {}).get("url")) or ""))
                m = re.search(r"/products/([^?&/#]+)", u)
                if m: handles.add(m.group(1).lower())
        page += 1; time.sleep(1)
    return names, handles, ours

def category(title, ptype):
    t = f"{title} {ptype or ''}".lower()
    R = [("short sleeve","Tops"),("boater","Accessories > Hats"),("straw bucket","Accessories > Hats"),("jumpsuit","Playsuits & Jumpsuits > Jumpsuit"),("playsuit","Playsuits & Jumpsuits"),
      ("maxi dress","Dresses > Maxi Dresses"),("midi dress","Dresses > Midi Dresses"),("midaxi","Dresses > Midi Dresses"),("mini dress","Dresses > Mini Dresses"),
      ("skirt","Bottoms > Skirts"),("skort","Bottoms > Skort"),("jean","Bottoms > Jeans"),("shorts?\\b","Bottoms > Shorts"),("pant","Bottoms > Pants"),("trouser","Bottoms > Pants"),
      ("cardigan","Knits & Outer > Cardigans"),("jumper","Knits & Outer > Jumpers"),("sweater","Knits & Outer > Jumpers"),("knit","Knits & Outer > Jumpers"),
      ("jacket","Knits & Outer > Jackets"),("blazer","Knits & Outer > Jackets"),("coat","Knits & Outer > Jackets"),
      ("sandal","Footwear"),("thong","Footwear"),("boot","Footwear"),("sneaker","Footwear"),("slide","Footwear"),("heel","Footwear"),("wedge","Footwear"),("flat","Footwear"),("shoe","Footwear"),
      ("sunglass","Accessories"),("sock","Accessories"),("huggie","Accessories > Jewellery"),("sleepers?\\b","Accessories > Jewellery"),("chain link","Accessories > Jewellery"),
      ("purse","Accessories > Bags"),("crossbody","Accessories > Bags"),("\\bbase\\b","Accessories > Bags"),("napili case","Accessories > Bags"),
      ("cap sleeve","Tops"),("outerwear","Knits & Outer > Jackets"),("beanie","Accessories > Hats"),("caps?\\b","Accessories > Hats"),
      ("hat","Accessories > Hats"),("fedora","Accessories > Hats"),("bags?\\b","Accessories > Bags"),("clutch","Accessories > Bags"),("tote","Accessories > Bags"),("belt","Accessories > Belts"),
      ("earring","Accessories > Jewellery"),("necklace","Accessories > Jewellery"),("bracelet","Accessories > Jewellery"),
      ("scrunchie","Accessories > Hair Accessories"),("headband","Accessories > Hair Accessories"),("scarf","Accessories"),
      ("dress","Dresses"),("kaftan","Dresses"),("swim","Swimwear"),("bikini","Swimwear"),
      ("top","Tops"),("tee","Tops"),("shirt","Tops"),("blouse","Tops"),("cami","Tops"),("tank","Tops"),("singlet","Tops"),("bodysuit","Tops"),("vest","Tops"),("accessor","Accessories")]
    for k, v in R:
        if re.search(r"\b"+k, t):
            return "|".join(dict.fromkeys([v.split(" > ")[0], v.split(" > ")[-1]]))
    return ""

def main():
    pd_names, pd_handles, ours = pd_products()
    print(f"PD: {len(pd_names)} names, {len(pd_handles)} brand links, {len(ours)} PDA- products")
    if len(pd_names) < 3000: sys.exit("STOP: could not read PD's product list properly - feed not changed")
    items, log, left = [], [], []
    for b in BRANDS:
        if not b["link"] or not b["site"]:
            log.append(f"{b['brand']}: skipped (affiliate link format not set yet)"); continue
        try: ps = shop_products(b["site"])
        except Exception as e:
            log.append(f"{b['brand']}: FAILED to read site ({e})"); continue
        add = 0
        for p in ps:
            title = html.unescape(p.get("title","")).strip()
            ptype = (p.get("product_type") or "").strip()
            if ptype.lower() in SKIP_TYPES or ptype.lower().startswith("kids") or SKIP_WORDS.search(title): continue
            if norm(title) in pd_names or p["handle"].lower() in pd_handles: continue   # already on PD
            cat = category(title, ptype)
            if cat and not cat.startswith("Accessories") and re.search(r"\bsets?\b", title, re.I): cat = "Sets"   # clothing sets
            if not cat:                                    # type not recognised: never drop silently
                left.append(f"{b['brand']}: {title} [{ptype or 'no type'}]"); continue
            vs = p.get("variants", [])
            prices = [float(v["price"]) for v in vs if v.get("price")]
            if not prices: continue
            now = min(prices)
            cmp_ = [float(v["compare_at_price"]) for v in vs if v.get("compare_at_price")]
            reg = max(cmp_) if cmp_ and max(cmp_) > now else now
            imgs = [i["src"].split("?")[0] for i in p.get("images", [])][:6]
            if not imgs: continue
            brand = b["brand"]
            if b["key"] == "SC": brand = SC_VENDORS.get((p.get("vendor") or "").strip().lower(), "Salty Crush")
            url = f"{b['site']}/products/{p['handle']}"
            items.append({"sku": f"PDA-{b['key']}-{p['id']}", "name": title, "regular": f"{reg:.2f}",
              "sale": f"{now:.2f}" if now < reg else "", "category": cat, "brand": brand,
              "images": "|".join(imgs), "url": b["link"](url, p),
              "stock": "Y" if any(v.get("available") for v in vs) else "N", "button": f"Shop at {brand}"})
            add += 1
        log.append(f"{b['brand']}: {len(ps)} on site, {add} missing from PD -> in feed")
    # safety: every link must carry May's affiliate ID
    ids = ("WO2o1e", "7426706", "3127246", "95042")
    bad = [i for i in items if not any(x in i["url"] for x in ids)]
    if bad: sys.exit(f"STOP: {len(bad)} links without affiliate ID")
    with open("allbrands/pd-all-brands.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<products>\n')
        for i in items:
            f.write("  <product>" + "".join(f"<{k}>{escape(v)}</{k}>" for k, v in i.items()) + "</product>\n")
        f.write("</products>\n")
    print("\n".join(log)); print(f"TOTAL in feed: {len(items)}")
    print(f"LEFT OUT - type not recognised ({len(left)}):"); print("\n".join("  "+x for x in left) or "  none")

if __name__ == "__main__":
    main()
