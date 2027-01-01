import io
import os
import zipfile
import requests

CLIENT_ID = "StockProsper:stockprosper"
CLIENT_SECRET = "8t?reu=w=F8@?5P"
BASE = "https://api.dropcatch.com"
OUT_DIR = "/Users/dhayalmani/Downloads/Data/backorder"

BACKORDER_CANDIDATES = [
    "AllDays", "All", "AllBackorders", "Dropping", "DroppingAll",
    "Dropping0", "Dropping1", "Dropping2", "Dropping3", "Dropping4",
    "Today", "Tomorrow",
]

os.makedirs(OUT_DIR, exist_ok=True)


def get_token():
    r = requests.post(
        f"{BASE}/authorize",
        json={"clientId": CLIENT_ID, "clientSecret": CLIENT_SECRET},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["token"]


def save_download(resp, prefix):
    data = resp.content
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                path = os.path.join(OUT_DIR, os.path.basename(name))
                with open(path, "wb") as f:
                    f.write(z.read(name))
                print("Extracted:", path)
    else:
        path = os.path.join(OUT_DIR, f"{prefix}.csv")
        with open(path, "wb") as f:
            f.write(data)
        print("Saved:", path)


def main():
    headers = {"Authorization": f"Bearer {get_token()}"}

    r = requests.get(f"{BASE}/v2/downloads/auctions/AllAuctions", headers=headers, timeout=300)
    print("AllAuctions ->", r.status_code, r.headers.get("Content-Type"))
    if r.ok:
        save_download(r, "all_auctions")

    for t in BACKORDER_CANDIDATES:
        r = requests.get(f"{BASE}/v2/downloads/dropping/{t}", headers=headers, timeout=300)
        print(f"dropping/{t} ->", r.status_code, r.headers.get("Content-Type"), len(r.content))
        if r.ok:
            save_download(r, f"backorders_{t}")
            break
        print("   ", r.text[:200])


if __name__ == "__main__":
    main()