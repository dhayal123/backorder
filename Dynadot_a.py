import csv
import html
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

API_KEY = os.environ.get("DYNADOT_API_KEY", "848o8JV8q9A9X9U7A9Q7J6C6Zi7tB6i7B7E7Y6E9Q8Q7R")
API_URL = "https://api.dynadot.com/api3.xml"
API_URL_JSON = "https://api.dynadot.com/api3.json"

folder = "/Users/dhayalmani/Downloads/Data/backorder/"
combined_outfile = os.path.join(folder, "processed_Dynadot_a.csv")

# "regular" | "bulk" | "super_bulk"  (set to YOUR Dynadot spending level)
ACCOUNT_LEVEL = "regular"
LEVELS = {
    "regular": (1, 1.1),       # 1 thread, 60/min
    "bulk": (5, 0.11),         # 5 threads, 600/min
    "super_bulk": (35, 0.011), # 35 threads, 6000/min
}
WORKERS, REQUEST_DELAY = LEVELS[ACCOUNT_LEVEL]

MAX_RETRIES = 4
TIMEOUT = 60

FAST_MODE = True
HAS_BIDS_ONLY = False
SHOW_TIMING = False
SHOW_FIRST_ITEM = True
DEDUPE_WITHIN_RUN = True
PROBE_SAMPLE = 6

# Remove rows from this SOURCE whose CURRENTPRICE is above the limit
PRICE_FILTER_SOURCE = "Dynadot Auctions"
PRICE_FILTER_MAX = 10000.0

PAGE_SIZE = {
    "get_open_auctions": 1000,
    "get_expired_closeout_domains": 1000,
}
STOP_ON_EMPTY = {"get_expired_closeout_domains"}

if FAST_MODE:
    JOBS = [
        ("get_open_backorder_auctions", None, "Dynadot backorder", "Dyna back auctions"),
        ("get_expired_closeout_domains", None, "Dynadot Closeout", "Dynadot closeout"),
        ("get_open_auctions", None, "Dynadot Auctions", "Dynadot auction"),
    ]
else:
    JOBS = [
        ("get_open_auctions", "expired", "Dynadot Auctions", "Dynadot auction"),
        ("get_open_auctions", "user", "Dynadot user", "Dynadot user"),
        ("get_open_auctions", "registry_expired", "Dynadot Registry Expired", "Dynadot auction"),
        ("get_open_auctions", "registrar", "Dynadot Registrar", "Dynadot auction"),
        ("get_open_backorder_auctions", None, "Dynadot backorder", "Dyna back auctions"),
        ("get_expired_closeout_domains", None, "Dynadot Closeout", "Dynadot closeout"),
        ("get_open_auctions", "backorder", "Dynadot Backorder Type", "Dyna back auctions"),
        ("get_open_auctions", None, "Dynadot Other", "Dynadot auction"),
    ]

# Site exports placed in `folder`; used to check API coverage and to fill what the API misses
EXPORTS = [
    {"file": "closeout.csv", "source": "Dynadot Closeout", "type": "Dynadot closeout",
     "domain": "Domain", "end": "End Time", "ts": None, "price": "Price", "appraisal": "Dynappraisal"},
    {"file": "pre_expiry_auctions.csv", "source": "Dynadot Pre-Expiry", "type": "Dynadot pre-expiry",
     "domain": "Domain", "end": "End Time", "ts": "End Timestamp", "price": "Bid Price", "appraisal": "Appraisal"},
]

PAGED_COMMANDS = set(PAGE_SIZE)
ITEM_TAGS = ("Auction", "CloseoutItem")
output_fields = ["DOMAIN", "TLD", "DROPDATE", "LENGTH", "LINK", "SOURCE", "APPRAISAL", "TYPE", "CURRENTPRICE"]

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_BARE_AMP = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")
_ITEM = re.compile(r"<(Auction|CloseoutItem)>.*?</\1>", re.S)
_FIELD = re.compile(r"<(\w+)>([^<]*)</\1>")

_session = requests.Session()
_session.headers.update({"Accept-Encoding": "gzip, deflate"})
_session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=WORKERS + 2, pool_maxsize=WORKERS + 2))
_lock = threading.Lock()
_last_call = 0.0


def _throttle():
    global _last_call
    with _lock:
        wait = REQUEST_DELAY - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def salvage_item(block):
    m = re.match(r"<(\w+)>", block)
    item = ET.Element(m.group(1))
    for tag, value in _FIELD.findall(block):
        ET.SubElement(item, tag).text = html.unescape(value)
    return item


def parse_xml(content):
    raw = content.decode("utf-8", errors="replace")
    cleaned = _BARE_AMP.sub("&amp;", _ILLEGAL.sub("", raw))
    try:
        root = ET.fromstring(cleaned.encode("utf-8"))
        root.set("raw_count", str(sum(1 for t in ITEM_TAGS for _ in root.iter(t))))
        return root
    except ET.ParseError as e:
        print(f"  XML repair mode ({e}); rebuilding items one by one", flush=True)

    root = ET.Element("Repaired")
    blocks = [m.group(0) for m in _ITEM.finditer(cleaned)]
    repaired = 0
    for block in blocks:
        try:
            root.append(ET.fromstring(block))
        except ET.ParseError:
            root.append(salvage_item(block))
            repaired += 1
    root.set("raw_count", str(len(blocks)))
    print(f"  repaired {repaired} item(s) of {len(blocks):,}", flush=True)
    return root


def call_api(params):
    params = dict(params, key=API_KEY)
    for attempt in range(1, MAX_RETRIES + 1):
        _throttle()
        t0 = time.time()
        try:
            r = _session.get(API_URL, params=params, timeout=TIMEOUT)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            if SHOW_TIMING:
                print(f"  request took {time.time() - t0:.1f}s, {len(r.content) / 1024:.0f} KB", flush=True)
            return parse_xml(r.content)
        except requests.RequestException as e:
            print(f"  attempt {attempt}/{MAX_RETRIES} failed: {e}", flush=True)
            time.sleep(2 * attempt)
    raise RuntimeError(f"API call failed after {MAX_RETRIES} attempts: {params.get('command')}")


def call_api_json_text(params):
    params = dict(params, key=API_KEY)
    for attempt in range(1, MAX_RETRIES + 1):
        _throttle()
        try:
            r = _session.get(API_URL_JSON, params=params, timeout=TIMEOUT)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            return r.text
        except requests.RequestException as e:
            print(f"  attempt {attempt}/{MAX_RETRIES} failed: {e}", flush=True)
            time.sleep(2 * attempt)
    return ""


def check_response(root):
    code = None
    for tag in ("ResponseCode", "SuccessCode"):
        el = root.find(f".//{tag}")
        if el is not None and el.text is not None:
            code = el.text.strip()
            break
    if code == "-1":
        err = root.find(".//Error")
        status = root.find(".//Status")
        detail = err.text if err is not None else (status.text if status is not None else "unknown")
        raise RuntimeError(f"API error: {detail}")


def text(el, *tags):
    for tag in tags:
        child = el.find(tag)
        if child is not None and child.text and child.text.strip():
            return child.text.strip()
    return ""


def clean_num(value):
    s = re.sub(r"[^0-9.]", "", value or "")
    return s if s and s != "." else ""


def ts_to_utc(ts):
    ts = (ts or "").strip()
    if ts.isdigit() and int(ts) > 0:
        return datetime.fromtimestamp(int(ts) / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    return ""


def format_end(item):
    return ts_to_utc(text(item, "EndTimestamp", "EndTimeStamp")) or text(item, "EndTime")


def make_row(domain, drop, source, type_value, appraisal, price):
    return {
        "DOMAIN": domain,
        "TLD": domain.split(".")[-1] if "." in domain else "",
        "DROPDATE": drop,
        "LENGTH": len(domain.split(".")[0]) if domain else 0,
        "LINK": f"https://www.dynadot.com/market/auction/{domain}",
        "SOURCE": source,
        "APPRAISAL": appraisal,
        "TYPE": type_value,
        "CURRENTPRICE": price,
    }


def to_row(item, source, type_value):
    appraisal = text(item, "DynaAppraisal", "EstibotAppraisal")
    if appraisal.startswith("-"):
        appraisal = ""
    return make_row(
        text(item, "Domain", "DomainName"),
        format_end(item),
        source,
        type_value,
        appraisal,
        clean_num(text(item, "BidPrice", "CurrentPrice", "CurrentBid", "Price", "CloseoutPrice")),
    )


def fetch_page(command, auction_type, source, type_value, page):
    params = {"command": command, "currency": "usd"}
    if command in PAGED_COMMANDS:
        params.update({"count_per_page": PAGE_SIZE[command], "page_index": page})
    if command == "get_open_auctions":
        if auction_type:
            params["type"] = auction_type
        if HAS_BIDS_ONLY:
            params["has_bids"] = "true"
    root = call_api(params)
    check_response(root)
    items = [el for t in ITEM_TAGS for el in root.iter(t)]
    raw_count = int(root.get("raw_count", len(items)))
    if not items:
        head = ET.tostring(root, encoding="unicode")[:400]
        print(f"  {command} page {page}: 0 items | response head: {head}", flush=True)
    if SHOW_FIRST_ITEM and page == 1 and items:
        print(f"  first item fields: {[c.tag for c in items[0]]}", flush=True)
    return [to_row(el, source, type_value) for el in items], raw_count


def is_last_page(command, raw_count):
    if command in STOP_ON_EMPTY:
        return raw_count == 0
    return raw_count < PAGE_SIZE[command]


def norm_domain(domain):
    return (domain or "").strip().lower().rstrip(".")


def fetch_job(command, auction_type, source, type_value):
    label = auction_type or command.replace("get_", "")
    if command not in PAGED_COMMANDS:
        rows, _ = fetch_page(command, auction_type, source, type_value, 1)
        print(f"[{label}] {len(rows):,} items", flush=True)
        return rows

    rows, job_seen, page, done = [], set(), 1, False
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        while not done:
            pages = list(range(page, page + WORKERS))
            results = list(ex.map(
                lambda p: fetch_page(command, auction_type, source, type_value, p), pages))
            for p, (res, raw_count) in zip(pages, results):
                rows.extend(res)
                fresh = 0
                for r in res:
                    k = norm_domain(r["DOMAIN"])
                    if k not in job_seen:
                        job_seen.add(k)
                        fresh += 1
                if is_last_page(command, raw_count) or (command in STOP_ON_EMPTY and res and fresh == 0):
                    done = True
                    break
            print(f"[{label}] pages up to {pages[-1]} | total {len(rows):,}", flush=True)
            page += WORKERS
    return rows


# ---------- site export helpers ----------

def parse_end_text(s):
    parts = (s or "").split()
    if len(parts) < 3:
        return ""
    try:
        dt = datetime.strptime(f"{parts[0]} {parts[1]}", "%Y/%m/%d %H:%M").replace(tzinfo=ZoneInfo(parts[2]))
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def read_export(spec):
    path = os.path.join(folder, spec["file"])
    if not os.path.isfile(path):
        return None
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.DictReader(f):
            out.append({(k or "").strip(): (v or "").strip() for k, v in raw.items()})
    return out


def export_to_row(r, spec):
    domain = r.get(spec["domain"], "").strip()
    drop = ts_to_utc(r.get(spec["ts"], "")) if spec["ts"] else ""
    drop = drop or parse_end_text(r.get(spec["end"], ""))
    return make_row(domain, drop, spec["source"], spec["type"],
                    clean_num(r.get(spec["appraisal"], "")), clean_num(r.get(spec["price"], "")))


def merge_exports(all_rows):
    index = {norm_domain(r["DOMAIN"]): r for r in all_rows}
    api_keys = set(index)
    for spec in EXPORTS:
        rows = read_export(spec)
        if rows is None:
            print(f"\n[{spec['file']}] not found in {folder} - skipped", flush=True)
            continue
        keys = [norm_domain(r.get(spec["domain"], "")) for r in rows]
        keys = [k for k in keys if k]
        in_api = sum(1 for k in keys if k in api_keys)
        missing = [k for k in keys if k not in api_keys]
        pct = (in_api / len(keys) * 100) if keys else 0
        print(f"\n[{spec['file']}] {len(keys):,} domains | in API output: {in_api:,} ({pct:.1f}%) | "
              f"missing from API output: {len(missing):,}", flush=True)
        if missing:
            print(f"  missing examples: {', '.join(missing[:10])}", flush=True)

        added = filled = 0
        for r in rows:
            row = export_to_row(r, spec)
            k = norm_domain(row["DOMAIN"])
            if not k:
                continue
            if k in index:
                target = index[k]
                for field in ("DROPDATE", "APPRAISAL", "CURRENTPRICE"):
                    if not target.get(field) and row.get(field):
                        target[field] = row[field]
                        filled += 1
            else:
                all_rows.append(row)
                index[k] = row
                added += 1
        print(f"  added {added:,} domains the API did not return | filled {filled:,} blank fields", flush=True)


# ---------- price filter ----------

def price_value(row):
    try:
        return float(clean_num(row["CURRENTPRICE"]))
    except (TypeError, ValueError):
        return None


def apply_price_filter(rows):
    kept, removed = [], 0
    for r in rows:
        p = price_value(r)
        if r["SOURCE"] == PRICE_FILTER_SOURCE and p is not None and p > PRICE_FILTER_MAX:
            removed += 1
        else:
            kept.append(r)
    print(f"\nPrice filter: removed {removed:,} '{PRICE_FILTER_SOURCE}' rows with CURRENTPRICE above "
          f"{PRICE_FILTER_MAX:,.0f}", flush=True)
    return kept


# ---------- probe mode ----------

def sample_evenly(items, n):
    if len(items) <= n:
        return items
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def probe():
    print("PROBE MODE: querying your export domains one by one\n", flush=True)
    for spec in EXPORTS:
        rows = read_export(spec)
        if rows is None:
            print(f"[{spec['file']}] not found in {folder}", flush=True)
            continue
        domains = [r.get(spec["domain"], "").strip().lower() for r in rows if r.get(spec["domain"], "").strip()]
        print(f"[{spec['file']}] {len(domains):,} domains; checking {min(PROBE_SAMPLE, len(domains))}", flush=True)
        for d in sample_evenly(domains, PROBE_SAMPLE):
            try:
                root = call_api({"command": "get_expired_closeout_domains", "domain": d, "currency": "usd"})
                check_response(root)
                in_closeout = bool(list(root.iter("CloseoutItem")))
            except RuntimeError as e:
                in_closeout = f"error: {e}"
            body = call_api_json_text({"command": "get_auction_details", "domain": d, "currency": "usd"})
            m = re.search(r'"auction_type"\s*:\s*"([^"]*)"', body)
            auction_type = m.group(1) if m else None
            snippet = re.sub(r"\s+", " ", body)[:160]
            print(f"  {d}: closeout_query={in_closeout} | auction_details.auction_type={auction_type} | {snippet}",
                  flush=True)
        print(flush=True)


def main():
    if API_KEY == "PASTE_YOUR_KEY_HERE":
        sys.exit("Set DYNADOT_API_KEY or edit API_KEY in the script.")

    if len(sys.argv) > 1 and sys.argv[1].lower() == "probe":
        probe()
        return

    print(f"Account level: {ACCOUNT_LEVEL} | workers={WORKERS} | delay={REQUEST_DELAY}s | "
          f"fast_mode={FAST_MODE}", flush=True)
    start = time.time()
    all_rows, seen, summary = [], set(), []
    for i, (command, auction_type, source, type_value) in enumerate(JOBS, 1):
        print(f"Job {i}/{len(JOBS)}: {command} {auction_type or ''}", flush=True)
        job_start = time.time()
        try:
            rows = fetch_job(command, auction_type, source, type_value)
        except RuntimeError as e:
            print(f"  SKIPPED: {e}", flush=True)
            summary.append((source, 0, 0, 0.0))
            continue
        if not rows:
            print(f"  WARNING: {source} returned 0 items", flush=True)
        added = 0
        for row in rows:
            key = norm_domain(row["DOMAIN"])
            if DEDUPE_WITHIN_RUN:
                if not key or key in seen:
                    continue
                seen.add(key)
            all_rows.append(row)
            added += 1
        summary.append((source, len(rows), added, time.time() - job_start))

    print("\nPer-source totals (fetched / written / seconds):", flush=True)
    for source, fetched, kept, secs in summary:
        print(f"  {source}: {fetched:,} / {kept:,} / {secs:.0f}s", flush=True)

    merge_exports(all_rows)
    all_rows = apply_price_filter(all_rows)

    if not all_rows:
        sys.exit("No auctions retrieved; output file not written.")

    os.makedirs(folder, exist_ok=True)
    with open(combined_outfile, "w", newline="", encoding="utf-8") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(all_rows)

    priced = sum(1 for r in all_rows if r["CURRENTPRICE"])
    dated = sum(1 for r in all_rows if r["DROPDATE"])
    print(f"\nRows with CURRENTPRICE: {priced:,} | with DROPDATE: {dated:,} | total: {len(all_rows):,}", flush=True)

    elapsed = time.time() - start
    print(f"Final output written to {combined_outfile} in {int(elapsed // 60)}m{int(elapsed % 60):02d}s.", flush=True)


if __name__ == "__main__":
    main()