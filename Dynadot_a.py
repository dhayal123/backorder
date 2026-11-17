import os
import csv
from datetime import datetime
from pytz import timezone, UTC

folder = '/Users/dhayalmani/Downloads/Data/backorder/'
combined_outfile = os.path.join(folder, 'processed_Dynadot_a.csv')


def is_idn(domain):
    return any(ord(c) > 127 for c in domain)


def format_end_time_to_utc(end_time):
    """
    Convert 'YYYY/MM/DD HH:MM TZ' to 'YYYY-MM-DD HH:MM' UTC.
    Supports timezone names like America/New_York and abbreviations like PST.
    """
    try:
        parts = end_time.strip().split()
        if len(parts) < 3:
            return end_time

        date_part = parts[0]
        time_part = parts[1]
        tz_part = " ".join(parts[2:])

        dt_local = datetime.strptime(f"{date_part} {time_part}", "%Y/%m/%d %H:%M")

        tz_map = {
            "PST": "America/Los_Angeles",
            "PDT": "America/Los_Angeles",
            "MST": "America/Denver",
            "MDT": "America/Denver",
            "CST": "America/Chicago",
            "CDT": "America/Chicago",
            "EST": "America/New_York",
            "EDT": "America/New_York",
            "America/New_York": "America/New_York",
            "America/Los_Angeles": "America/Los_Angeles",
            "America/Chicago": "America/Chicago",
            "America/Denver": "America/Denver",
            "UTC": "UTC",
        }

        tz_name = tz_map.get(tz_part, tz_part)
        local_tz = timezone(tz_name)
        dt_localized = local_tz.localize(dt_local)
        dt_utc = dt_localized.astimezone(UTC)
        return dt_utc.strftime("%Y-%m-%d %H:%M")
    except Exception:
        print(f"Unrecognized format: '{end_time}'")
        return end_time


def normalize_row(row, source_value, type_value):
    row = {k.strip(): (v.strip() if v is not None else "") for k, v in row.items()}

    domain_name = row.get('Domain', '')
    tld = domain_name.split('.')[-1] if '.' in domain_name else ''
    length = len(domain_name.split('.')[0]) if domain_name else 0
    end_time = row.get('End Time', '')
    auction_end_time_utc = format_end_time_to_utc(end_time)
    appraisal_value = row.get('Appraisal', '')
    link = f"https://www.dynadot.com/market/auction/{domain_name}"

    return {
        "DOMAIN": domain_name,
        "TLD": tld,
        "DROPDATE": auction_end_time_utc,
        "LENGTH": length,
        "LINK": link,
        "SOURCE": source_value,
        "APPRAISAL": appraisal_value,
        "TYPE": type_value,
    }


def process_auction_file(infile, output_rows, source_value, type_value):
    with open(infile, newline='', encoding='utf-8-sig') as f_in:
        reader = csv.DictReader(f_in)
        for row in reader:
            output_rows.append(normalize_row(row, source_value, type_value))


all_rows = []

files_to_process = [
    ("auctions.csv", "Dynadot Auctions", "Dynadot auction"),
    ("lastchance_auction.csv", "Dynadot Lastchance Auction", "Dynadot auction"),
    ("backorder_auction.csv", "Dynadot backorder", "Dyna back auctions"),
    ("user_auctions.csv", "Dynadot user", "Dynadot user"),
]

for filename, source_value, type_value in files_to_process:
    infile = os.path.join(folder, filename)
    if os.path.isfile(infile):
        process_auction_file(infile, all_rows, source_value, type_value)
        print(f"Processed {infile} → merged output")

output_fields = ["DOMAIN", "TLD", "DROPDATE", "LENGTH", "LINK", "SOURCE", "APPRAISAL", "TYPE"]

with open(combined_outfile, 'w', newline='', encoding='utf-8') as f_out:
    writer = csv.DictWriter(f_out, fieldnames=output_fields)
    writer.writeheader()
    for row in all_rows:
        writer.writerow(row)

print(f"Final output written to {combined_outfile} with {len(all_rows)} total rows.")