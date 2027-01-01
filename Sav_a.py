import csv
from datetime import datetime, timezone
import os
import re

folder = "/Users/dhayalmani/Downloads/Data/backorder"
input_csv = os.path.join(folder, "sav_active_auctions_export.csv")
output_csv = os.path.join(folder, "processed_Sav.csv")

uuid_pattern = re.compile(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.csv$',
    re.IGNORECASE
)

for filename in os.listdir(folder):
    if uuid_pattern.match(filename):
        original_path = os.path.join(folder, filename)
        if os.path.exists(input_csv):
            os.remove(input_csv)
        os.rename(original_path, input_csv)
        print(f"Renamed: {filename} -> sav_active_auctions_export.csv")
        break

if not os.path.exists(input_csv):
    raise FileNotFoundError(
        f"No UUID-named CSV found in {folder} and sav_active_auctions_export.csv does not exist."
    )

output_fields = ["DOMAIN", "TLD", "DROPDATE", "LENGTH", "LINK", "SOURCE", "APPRAISAL"]


def to_utc_str(dtstr):
    dtstr = dtstr.strip()
    # ISO format, e.g. 2026-12-29T16:00:00Z (already UTC)
    try:
        dt = datetime.strptime(dtstr, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
        return dt.strftime('%m/%d/%y %H:%M')
    except ValueError:
        pass
    # Fallback: ISO with offset or fractional seconds
    try:
        dt = datetime.fromisoformat(dtstr.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime('%m/%d/%y %H:%M')
    except ValueError:
        print(f"Error converting {dtstr}")
        return dtstr


with open(input_csv, newline='', encoding='utf-8-sig') as f_in, \
     open(output_csv, 'w', newline='', encoding='utf-8') as f_out:

    reader = csv.DictReader(f_in)
    writer = csv.DictWriter(f_out, fieldnames=output_fields)
    writer.writeheader()

    for row in reader:
        domain = row.get("domain_name", "").strip()
        if not domain:
            continue
        sld = (row.get("sld") or domain.split('.')[0]).strip()
        tld = (row.get("tld") or domain.split('.')[-1]).strip()
        end_raw = row.get("end_date", "").strip()

        writer.writerow({
            "DOMAIN": domain,
            "TLD": tld,
            "DROPDATE": to_utc_str(end_raw) if end_raw else "",
            "LENGTH": len(sld),
            "LINK": f"https://v2.sav.com/domains/buy/{domain}",
            "SOURCE": "Sav Auctions",
            "APPRAISAL": "",
        })

print(f"Processed data written to {output_csv}")