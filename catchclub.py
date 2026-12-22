import os
import csv
from datetime import datetime, timezone

folder = "/Users/dhayalmani/Downloads/Data/backorder"
input_csv = os.path.join(folder, "catch_club_domains.csv")
output_csv = os.path.join(folder, "processed_catchclub.csv")

output_fields = [
    "DOMAIN", "TLD", "DROPDATE", "LENGTH",
    "LINK", "SOURCE", "APPRAISAL", "TYPE"
]

LINK = "https://catch.club/account/place/"

INPUT_FORMATS = [
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%y %H:%M",
]

bad_dates = []


def parse_cutoff_utc(dt_str):
    dt_str = (dt_str or "").strip()
    if not dt_str:
        return ""
    for fmt in INPUT_FORMATS:
        try:
            dt = datetime.strptime(dt_str, fmt)
        except ValueError:
            continue
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    bad_dates.append(dt_str)
    return dt_str


def iter_rows(f):
    f.seek(0)
    reader = csv.DictReader(f, dialect="excel-tab")
    if reader.fieldnames and "fqdn" in reader.fieldnames:
        return reader
    f.seek(0)
    return csv.DictReader(f, delimiter=",")


input_count = 0
output_count = 0
skipped_blank = 0
skipped_no_domain = 0

with open(input_csv, newline="", encoding="utf-8-sig") as f_in, \
     open(output_csv, "w", newline="", encoding="utf-8") as f_out:

    reader = iter_rows(f_in)
    writer = csv.DictWriter(f_out, fieldnames=output_fields)
    writer.writeheader()

    for row in reader:
        if not row or all((v is None or str(v).strip() == "") for v in row.values()):
            skipped_blank += 1
            continue

        input_count += 1

        domain = (row.get("fqdn") or "").strip()
        if not domain:
            skipped_no_domain += 1
            continue

        tld = (row.get("tld") or "").strip()
        if not tld and "." in domain:
            tld = domain.split(".", 1)[1]

        try:
            length = int((row.get("characterLength") or "").strip())
        except ValueError:
            length = len(domain.split(".")[0])

        writer.writerow({
            "DOMAIN": domain,
            "TLD": tld,
            "DROPDATE": parse_cutoff_utc(row.get("cutOffTime")),
            "LENGTH": length,
            "LINK": LINK,
            "SOURCE": "Catch.club",
            "APPRAISAL": "",
            "TYPE": "backorder",
        })
        output_count += 1

# Re-read the output file to confirm what was actually written
with open(output_csv, newline="", encoding="utf-8") as f_check:
    output_file_count = sum(1 for _ in csv.DictReader(f_check))

print(f"Processed data written to {output_csv}")
print("-" * 40)
print(f"Input records (non-blank)  : {input_count}")
print(f"Output records written     : {output_count}")
print(f"Output records (re-read)   : {output_file_count}")
print(f"Skipped - blank rows       : {skipped_blank}")
print(f"Skipped - missing domain   : {skipped_no_domain}")
if bad_dates:
    print(f"WARNING: {len(bad_dates)} unparsed dates, e.g. {bad_dates[:5]}")