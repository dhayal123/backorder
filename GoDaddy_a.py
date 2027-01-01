import csv
import json
import os
import re
import zipfile
from datetime import datetime, timedelta

import requests

DATA_DIR = "/Users/dhayalmani/Downloads/Data/backorder"
OUTPUT_CSV = os.path.join(DATA_DIR, "processed_Godaddy.csv")
os.makedirs(DATA_DIR, exist_ok=True)

BASE_URL = "https://inventory.auctions.godaddy.com/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": BASE_URL,
}

ZIP_FILES = [
    "expiring_service_auctions.csv.zip",
    "bidding_service_auctions.csv.zip",
    "closeout_listings.json.zip",
]

EXPIRING_FILE = os.path.join(DATA_DIR, "godaddy_expiring_service_auctions.csv")
BIDDING_FILE = os.path.join(DATA_DIR, "godaddy_bidding_service_auctions.csv")
CLOSEOUT_FILE = os.path.join(DATA_DIR, "godaddy_closeout_listings.json")

INCLUDE_CLOSEOUTS = False
BUYNOW_MAX_PRICE = 2000

output_fields = ["DOMAIN", "TLD", "DROPDATE", "LENGTH", "LINK", "SOURCE", "APPRAISAL", "TYPE"]


def download_and_extract(zip_name):
    url = BASE_URL + zip_name
    zip_path = os.path.join(DATA_DIR, "godaddy_" + zip_name)
    with requests.get(url, headers=HEADERS, stream=True, timeout=600) as r:
        print(f"{r.status_code}  {url}")
        if not r.ok:
            print("   body:", r.text[:150].replace("\n", " "))
            return False
        with open(zip_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
    with zipfile.ZipFile(zip_path) as z:
        for member in z.namelist():
            target = os.path.join(DATA_DIR, "godaddy_" + os.path.basename(member))
            with z.open(member) as src, open(target, "wb") as dst:
                while True:
                    buf = src.read(1024 * 1024)
                    if not buf:
                        break
                    dst.write(buf)
            print(f"   extracted: {target}")
    os.remove(zip_path)
    return True


def money(value):
    cleaned = re.sub(r"[^0-9.]", "", str(value or ""))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def fmt_money(value):
    if value is None:
        return ""
    return int(value) if value == int(value) else round(value, 2)


def parse_time_left(text):
    text = (text or "").strip()
    m = re.match(r"(.+?)\s*\((P[SD]T)\)", text)
    if not m:
        return text
    try:
        dt = datetime.strptime(m.group(1).strip(), "%m/%d/%Y %I:%M %p")
    except ValueError:
        return text
    offset = 7 if m.group(2) == "PDT" else 8
    return (dt + timedelta(hours=offset)).strftime("%Y-%m-%d %H:%M:%S")


def parse_iso(text):
    text = (text or "").strip()
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return text


def build_row(domain, dropdate, link, appraisal):
    parts = domain.split(".")
    return {
        "DOMAIN": domain,
        "TLD": parts[-1] if len(parts) > 1 else "",
        "DROPDATE": dropdate,
        "LENGTH": len(parts[0]),
        "LINK": link,
        "SOURCE": "Godaddy Auctions",
        "APPRAISAL": fmt_money(money(appraisal)),
        "TYPE": "Godaddy auction",
    }


def process_csv(path, apply_buynow_rule, seen):
    rows, skipped = [], 0
    if not os.path.exists(path):
        print(f"Missing: {path}")
        return rows
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.DictReader(f):
            row = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
            domain = row.get("Domain Name", "")
            if not domain:
                continue
            item_id = row.get("ItemID", "")
            if item_id in seen:
                continue
            auction_type = row.get("Auction Type", "")
            price = money(row.get("Price"))
            if (apply_buynow_rule and auction_type.lower() == "buynow"
                    and price is not None and price > BUYNOW_MAX_PRICE):
                skipped += 1
                continue
            seen.add(item_id)
            link = f"https://www.godaddy.com/domain-auctions/{domain.lower().replace('.', '-')}-{item_id}"
            rows.append(build_row(
                domain, parse_time_left(row.get("Time Left")), link, row.get("ValuationPrice")))
    print(f"{os.path.basename(path)}: kept {len(rows)}, excluded {skipped} BuyNow > ${BUYNOW_MAX_PRICE}")
    return rows


def process_closeouts(path):
    rows = []
    if not os.path.exists(path):
        print(f"Missing: {path}")
        return rows
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for rec in data:
        domain = (rec.get("domainName") or "").strip()
        if not domain:
            continue
        rows.append(build_row(
            domain, parse_iso(rec.get("auctionEndTime")),
            (rec.get("link") or "").rstrip("?"), rec.get("valuation")))
    print(f"{os.path.basename(path)}: kept {len(rows)}")
    return rows


def main():
    for name in ZIP_FILES:
        if name.startswith("closeout") and not INCLUDE_CLOSEOUTS:
            continue
        download_and_extract(name)

    seen, all_rows = set(), []
    all_rows += process_csv(EXPIRING_FILE, True, seen)
    all_rows += process_csv(BIDDING_FILE, False, seen)
    if INCLUDE_CLOSEOUTS:
        all_rows += process_closeouts(CLOSEOUT_FILE)

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"Final output written to {OUTPUT_CSV} with {len(all_rows)} total rows.")


if __name__ == "__main__":
    main()