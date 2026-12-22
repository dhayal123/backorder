import csv, os, math, time, requests
from concurrent.futures import ThreadPoolExecutor, as_completed

API_KEY   = os.environ.get("CATCH_API_KEY", "VHqLdrtc0NgtwJq0TWdGyUsvTof2OAfwmAyB51qwFo4")
BASE_URL  = "https://api.catch.club/api/v1"
ENDPOINT  = "/public/domain-auction/search"
PAGE_SIZE = 10000          # try 2000/5000 too; script checks the API honors it
WORKERS   = 8            # lower if you see errors/429s
TOTAL_FALLBACK = 890068   # used only if the API response has no total field
OUT_DIR   = "/Users/dhayalmani/Downloads/Data/backorder"
OUT       = os.path.join(OUT_DIR, "catch_club_domains.csv")
DROP_COLS = {"dropDays"}

ALLOWED = {"com", "net", "org", "dev", "co", "io", "ai", "si", "chat", "cloud", "co.uk"}

def tld_ok(fqdn):
    if not fqdn or "." not in fqdn:
        return False
    return fqdn.lower().split(".", 1)[1] in ALLOWED

def flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        if k in DROP_COLS and not prefix:
            continue
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        elif isinstance(v, list):
            out[key] = "|".join(map(str, v))
        else:
            out[key] = v
    return out

def extract(data):
    if isinstance(data, list):
        return data
    for k in ("content", "items", "data", "results", "domains"):
        if isinstance(data.get(k), list):
            return data[k]
    return []

def get_total(data):
    if isinstance(data, dict):
        for k in ("totalElements", "total", "totalCount", "count", "totalItems"):
            if isinstance(data.get(k), int):
                return data[k]
        for v in data.values():
            if isinstance(v, dict):
                t = get_total(v)
                if t is not None:
                    return t
    return None

session = requests.Session()
session.headers.update({"X-API-Key": API_KEY, "Accept": "application/json"})
session.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=WORKERS + 4))

def fetch_page(page):
    params = {"page": page, "size": PAGE_SIZE}
    for attempt in range(8):
        try:
            r = session.get(BASE_URL + ENDPOINT, params=params, timeout=180)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(min(2 ** attempt, 30))
            continue
        if r.status_code in (401, 403):
            raise SystemExit(f"Auth/permission error {r.status_code}: {r.text[:200]}")
        r.raise_for_status()
        data = r.json()
        rows = extract(data)
        kept = [flatten(x) for x in rows if isinstance(x, dict) and tld_ok(x.get("fqdn"))]
        return page, len(rows), kept, get_total(data)
    raise RuntimeError(f"Page {page} failed after retries")

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    t0 = time.time()

    p0, n0, kept0, total = fetch_page(0)
    if n0 < PAGE_SIZE and (total or TOTAL_FALLBACK) > n0:
        print(f"API returned only {n0} rows for size={PAGE_SIZE}; lower PAGE_SIZE to {n0}.")
        return
    total = total or TOTAL_FALLBACK
    pages = math.ceil(total / PAGE_SIZE) + 1   # +1 safety page
    print(f"Total {total:,} rows -> {pages} pages of {PAGE_SIZE}")

    f = open(OUT, "w", newline="", encoding="utf-8")
    writer = None
    scanned, saved, failed = n0, 0, []

    def write(kept):
        nonlocal writer, saved
        if not kept:
            return
        if writer is None:
            writer = csv.DictWriter(f, fieldnames=list(kept[0].keys()), extrasaction="ignore")
            writer.writeheader()
        writer.writerows(kept)
        saved += len(kept)

    write(kept0)
    with ThreadPoolExecutor(WORKERS) as ex:
        futures = {ex.submit(fetch_page, p): p for p in range(1, pages)}
        for fut in as_completed(futures):
            try:
                _, n, kept, _ = fut.result()
            except Exception:
                failed.append(futures[fut])
                continue
            scanned += n
            write(kept)
            f.flush()
            rate = scanned / max(time.time() - t0, 1)
            print(f"\rScanned {scanned:,}/{total:,} | Saved {saved:,} | {rate:.0f} rows/s",
                  end="", flush=True)

    f.close()
    print(f"\nDone in {(time.time()-t0)/60:.1f} min: {saved:,} domains -> {OUT}")
    if failed:
        print(f"Failed pages (rerun needed): {sorted(failed)}")

if __name__ == "__main__":
    main()