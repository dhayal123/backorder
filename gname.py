import os
import re
import csv
import glob
from datetime import datetime

FOLDER_PATH = '/Users/dhayalmani/Downloads/Data/backorder/'   # change if the gname files live elsewhere
OUTPUT_FILE = os.path.join(FOLDER_PATH, 'processed_gname.csv')
DROP_TIME = "00:00"   # filenames have a date only, so this time is a placeholder
LINK_TEMPLATE = "https://www.gname.com/search?ym={domain}&hz="
OUTPUT_FIELDS = ["DOMAIN", "TLD", "DROPDATE", "LENGTH", "LINK", "SOURCE", "TYPE", "APPRAISAL"]
DATE_FILE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}\.csv$')   # matches 2026-12-17.csv only


def format_dropdate_from_filename(filepath):
    """'2026-12-17.csv' -> 'Dec/17/26 00:00'"""
    stem = os.path.splitext(os.path.basename(filepath))[0]
    dt = datetime.strptime(stem, "%Y-%m-%d")
    return f"{dt.strftime('%b/%d/%y')} {DROP_TIME}"


def read_domains(filepath):
    """Read a headerless one-column CSV and return a list of domains."""
    domains = []
    with open(filepath, newline='', encoding='utf-8-sig') as f:
        for row in csv.reader(f):
            if not row:
                continue
            domain = row[0].strip()
            if domain:
                domains.append(domain)
    return domains


def process_gname_files(files, outfile):
    total_in = 0
    total_out = 0

    with open(outfile, 'w', newline='', encoding='utf-8') as f_out:
        writer = csv.DictWriter(f_out, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()

        for infile in files:
            dropdate = format_dropdate_from_filename(infile)
            domains = read_domains(infile)
            total_in += len(domains)

            for domain_name in domains:
                parts = domain_name.split('.')
                main_part = parts[0]
                tld = parts[-1] if len(parts) > 1 else ""

                writer.writerow({
                    "DOMAIN": domain_name,
                    "TLD": tld,
                    "DROPDATE": dropdate,
                    "LENGTH": len(main_part),
                    "LINK": LINK_TEMPLATE.format(domain=domain_name),
                    "SOURCE": "gname",
                    "TYPE": "gname backorder",
                    "APPRAISAL": ""
                })
                total_out += 1

            print(f'Processed {os.path.basename(infile)}: {len(domains)} records')

    print(f'Total records in input files: {total_in}')
    print(f'Total records in output file: {total_out}')


all_files = glob.glob(os.path.join(FOLDER_PATH, '*.csv'))
csv_files = sorted(f for f in all_files if DATE_FILE_RE.match(os.path.basename(f)))

if not csv_files:
    print('No files matching YYYY-MM-DD.csv found.')
else:
    process_gname_files(csv_files, OUTPUT_FILE)
    print(f'Wrote {OUTPUT_FILE}')