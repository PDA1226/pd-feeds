#!/usr/bin/env python3
"""
Nightly feed builder for Party Dresses Australia (PD).

Reads the St Frock and Blue Illusion catalogues from the Impact Partner API
and writes one tab-separated file per brand, in the SAME column layout as the
Impact FTP catalogue files that PD's WP All Import imports already use:

  - one row per style (the parent product), EVERY style in the brand's
    catalogue, including sold-out and pre-order styles (marked Y = at least
    one size in stock, N = no size in stock right now)
  - same affiliate links as before (your Impact ID 7426706, same link format)
  - Blue Illusion NZ-store links left out (as decided before)

SAFETY: if anything looks wrong (download failed, pages missing, far fewer
products than last night), the script stops with an error and nothing is
published, so WP All Import keeps using last night's file.

Only uses Python's standard library. Credentials come from GitHub secrets
IMPACT_SID and IMPACT_TOKEN and are never printed.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://api.impact.com"

BRANDS = [
    # key, catalogue id, output file, minimum styles we must get
    {"name": "St Frock", "catalog": "36596", "file": "st-frock.txt", "min_rows": 1500},
    {"name": "Blue Illusion", "catalog": "27037", "file": "blue-illusion.txt", "min_rows": 500},
]

# A night's file may not drop below this share of last night's file.
MAX_DROP = 0.80

COLUMNS = [
    "Unique Merchant SKU", "Product Name", "Product URL", "Image URL", "Current Price",
    "Stock Availability", "Condition", "EAN", "UPC", "ISBN", "MPN", "Shipping Rate",
    "Original Price", "Coupon Code", "Coupon Code Description", "Manufacturer",
    "Product Description", "Product Type", "Category", "Category ID", "Parent SKU",
    "Parent Name", "Top Seller Rank", "Estimated Ship Date", "Gender", "Color", "Material",
    "Size", "Size Unit of Measure", "Age Range", "Cell Phone Plan Type",
    "Cell Phone Service Provider", "Stock Description", "Product Launch Date",
    "Product Bullet Point 1", "Product Bullet Point 2", "Product Bullet Point 3",
    "Product Bullet Point 4", "Product Bullet Point 5", "Alternative Image URL 1",
    "Alternative Image URL 2", "Alternative Image URL 3", "Alternative Image URL 4",
    "Alternative Image URL 5", "Mobile URL", "Related Products", "Merchandising Type",
    "Product Weight", "Zip Code", "Shipping Weight", "Weight Unit of Measure", "Format",
    "Unit Price", "Bundle", "Software Platform", "Watch Display Type", "ProductBid",
    "Text1", "Text2", "Text3", "Numeric1", "Numeric2", "Numeric3", "Money1", "Money2",
    "Money3", "Currency", "Shipping Region", "Labels", "Promotion",
]


def fail(msg):
    print("STOPPED: " + msg, file=sys.stderr)
    sys.exit(1)


def get_json(url, auth, tries=5):
    req = urllib.request.Request(url, headers={"Authorization": "Basic " + auth,
                                               "Accept": "application/json"})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                fail("Impact refused the login (HTTP %s). Check IMPACT_SID / IMPACT_TOKEN." % e.code)
            if attempt == tries:
                fail("Impact request failed after %d tries (HTTP %s)." % (tries, e.code))
        except Exception as e:  # network hiccup
            if attempt == tries:
                fail("Impact request failed after %d tries (%s)." % (tries, type(e).__name__))
        time.sleep(10 * attempt)


def fetch_catalog(sid, auth, catalog):
    url = "%s/Mediapartners/%s/Catalogs/%s/Items.json?PageSize=1000" % (API, sid, catalog)
    items, total, pages = [], None, 0
    while url:
        data = get_json(url, auth)
        pages += 1
        if total is None:
            total = int(data.get("@total") or 0)
        items.extend(data.get("Items") or [])
        nxt = data.get("@nextpageuri") or ""
        url = (API + nxt) if nxt else ""
        if pages > 200:
            fail("Too many pages for catalogue %s." % catalog)
        time.sleep(1)
    return items, total, pages


def clean(v):
    """Text safe for a tab-separated file (no tabs, line breaks or double quotes)."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        v = ",".join(clean(x) for x in v if x not in (None, ""))
    s = str(v)
    s = s.replace("\t", " ").replace("\r", " ").replace("\n", " ").replace('"', "")
    return re.sub(r" {2,}", " ", s).strip()


def ymd(v):
    """2026-08-19T00:00:00+10:00 -> 20260819 (the old file's date format)."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(v or ""))
    return "".join(m.groups()) if m else clean(v)


def same_link_format(url):
    # Keep links byte-for-byte like the existing catalogue-file links.
    return re.sub(r"intsrc=APIG_", "intsrc=CATF_", url or "")


def parent_link(variant_url, parent_sku):
    """Turn a size (variant) link into the style (parent) link."""
    u = same_link_format(variant_url)
    u = re.sub(r"prodsku=\d+", "prodsku=%s" % parent_sku, u)
    u = re.sub(r"%3Fvariant%3D\d+", "", u)
    return u


def in_stock(item):
    return str(item.get("StockAvailability", "")).replace(" ", "").lower() in ("instock", "y", "yes", "true")


def to_row(it, stock_flag):
    gtin, gtype = clean(it.get("Gtin")), clean(it.get("GtinType")).upper()
    bullets = [clean(b) for b in (it.get("Bullets") or [])][:5]
    alts = [clean(a) for a in (it.get("AdditionalImageUrls") or [])][:5]
    promos = it.get("Promotions")
    row = {c: "" for c in COLUMNS}
    row.update({
        "Unique Merchant SKU": clean(it.get("CatalogItemId")),
        "Product Name": clean(it.get("Name")),
        "Product URL": clean(same_link_format(it.get("Url"))),
        "Image URL": clean(it.get("ImageUrl")),
        "Current Price": clean(it.get("CurrentPrice")),
        "Stock Availability": stock_flag,
        "Condition": clean(it.get("Condition")),
        "EAN": gtin if gtype == "EAN" else "",
        "UPC": gtin if gtype == "UPC" else "",
        "ISBN": gtin if gtype == "ISBN" else "",
        "MPN": clean(it.get("Mpn")),
        "Shipping Rate": clean(it.get("ShippingRate")),
        "Original Price": clean(it.get("OriginalPrice")),
        "Manufacturer": clean(it.get("Manufacturer")),
        "Product Description": clean(it.get("Description")),
        "Product Type": clean(it.get("OriginalFormatCategory")),
        "Category": clean(it.get("Category")),
        "Estimated Ship Date": ymd(it.get("EstimatedShipDate")) if it.get("EstimatedShipDate") else "",
        "Gender": clean(it.get("Gender")),
        "Color": clean(it.get("Colors")),
        "Material": clean(it.get("Material")),
        "Age Range": clean(it.get("AgeGroup")),
        "Product Launch Date": ymd(it.get("LaunchDate")) if it.get("LaunchDate") else "",
        "Mobile URL": clean(same_link_format(it.get("MobileUrl"))),
        "Product Weight": clean(it.get("Weight")),
        "Shipping Weight": clean(it.get("ShippingWeight")),
        "Weight Unit of Measure": clean(it.get("WeightUnit")),
        "ProductBid": clean(it.get("ProductBid")),
        "Currency": clean(it.get("Currency")),
        "Labels": clean(it.get("Labels")),
        "Promotion": clean(promos) if isinstance(promos, (str, list)) else "",
    })
    for k in ("Text1", "Text2", "Text3", "Numeric1", "Numeric2", "Numeric3", "Money1", "Money2", "Money3"):
        row[k] = clean(it.get(k))
    for i, b in enumerate(bullets):
        row["Product Bullet Point %d" % (i + 1)] = b
    for i, a in enumerate(alts):
        row["Alternative Image URL %d" % (i + 1)] = a
    return row


def is_nz(url):
    return "%2Fen-nz%2F" in (url or "") or "blueillusion.co.nz" in (url or "")


def build(items):
    parents = {}
    variants = {}
    for it in items:
        is_parent = str(it.get("IsParent", "")).lower() == "true" or it.get("IsParent") is True
        psku = clean(it.get("ParentSku"))
        if is_parent or not psku:
            parents[clean(it.get("CatalogItemId"))] = it
        else:
            variants.setdefault(psku, []).append(it)

    rows = []
    styles = set(parents) | set(variants)
    for sku in styles:
        vs = variants.get(sku, [])
        stocked = [v for v in vs if in_stock(v)]
        p = parents.get(sku)
        if vs:
            flag = "Y" if stocked else "N"
        else:
            flag = "Y" if (p and in_stock(p)) else "N"
        pool = stocked or vs  # sizes used for the link and price
        if p:
            row = to_row(p, flag)
            if not row["Product URL"] and pool:
                row["Product URL"] = clean(parent_link(pool[0].get("Url"), sku))
        else:
            base = pool[0]
            row = to_row(base, flag)
            row["Unique Merchant SKU"] = sku
            row["Product Name"] = clean(base.get("ParentName")) or row["Product Name"]
            row["Product URL"] = clean(parent_link(base.get("Url"), sku))
            prices = [float(v["CurrentPrice"]) for v in pool if v.get("CurrentPrice") not in (None, "")]
            if prices:
                row["Current Price"] = "%.2f" % min(prices)
        if is_nz(row["Product URL"]):
            continue
        if not row["Product URL"] or "7426706" not in row["Product URL"]:
            continue  # never publish a product without your affiliate link
        rows.append(row)
    rows.sort(key=lambda r: r["Product Name"].lower())
    return rows, len(parents), sum(len(v) for v in variants.values())


def count_rows(path):
    try:
        with open(path, encoding="utf-8") as f:
            return max(sum(1 for _ in f) - 1, 0)
    except OSError:
        return None


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "out"
    prev_dir = sys.argv[2] if len(sys.argv) > 2 else "prev"
    sid, token = os.environ.get("IMPACT_SID", "").strip(), os.environ.get("IMPACT_TOKEN", "").strip()
    if not sid or not token:
        fail("IMPACT_SID / IMPACT_TOKEN secrets are missing.")
    auth = base64.b64encode(("%s:%s" % (sid, token)).encode()).decode()
    os.makedirs(out_dir, exist_ok=True)

    summary = {"built_utc": time.strftime("%Y-%m-%d %H:%M"), "brands": {}}
    results = []
    for b in BRANDS:
        items, total, pages = fetch_catalog(sid, auth, b["catalog"])
        print("%s: %d items downloaded over %d pages (Impact says %d)." % (b["name"], len(items), pages, total))
        if total and len(items) < total * 0.98:
            fail("%s: only %d of %d items came through." % (b["name"], len(items), total))
        rows, n_par, n_var = build(items)
        prev = count_rows(os.path.join(prev_dir, b["file"]))
        n_in = sum(1 for r in rows if r["Stock Availability"] == "Y")
        print("%s: %d styles to publish, %d with a size in stock (last night: %s)." % (b["name"], len(rows), n_in, prev))
        if len(rows) < b["min_rows"]:
            fail("%s: only %d styles, expected at least %d." % (b["name"], len(rows), b["min_rows"]))
        if prev and len(rows) < prev * MAX_DROP:
            fail("%s: %d styles is a big drop from last night's %d." % (b["name"], len(rows), prev))
        results.append((b, rows))
        summary["brands"][b["name"]] = {"file": b["file"], "styles": len(rows), "impact_items": len(items),
                                        "parents_in_api": n_par, "sizes_in_api": n_var, "last_night": prev}

    # Write files only after BOTH brands passed every check.
    for b, rows in results:
        # clean() already removed tabs, line breaks and quotes, so a plain join is safe.
        with open(os.path.join(out_dir, b["file"]), "w", encoding="utf-8", newline="") as f:
            f.write("\t".join(COLUMNS) + "\n")
            for r in rows:
                f.write("\t".join(r[c] for c in COLUMNS) + "\n")
    with open(os.path.join(out_dir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))
    print("All checks passed.")


if __name__ == "__main__":
    main()
