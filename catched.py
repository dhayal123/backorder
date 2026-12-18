import os
import re
import csv

FOLDER_PATH = '/Users/dhayalmani/Downloads/Data/backorder'
INPUT_FILE = os.path.join(FOLDER_PATH, 'public-domain-download.csv')
OUTPUT_FILE = os.path.join(FOLDER_PATH, 'processed_catched.csv')

DROPDATE = "31-Dec-2028"
LINK = "https://catched.com/domains"
SOURCE = "Catched.com"
TYPE = "backorder"
OUTPUT_FIELDS = ["DOMAIN", "TLD", "DROPDATE", "LENGTH", "LINK", "SOURCE", "TYPE", "APPRAISAL"]

ALLOWED_TLDS = {"com", "ai", "io", "si", "org", "net", "dev", "chat", "cloud", "co"}
EXCLUDE_PUNYCODE = True   # also drop xn-- (internationalized) names

# Plain ASCII label: letters, digits, hyphens; no leading/trailing hyphen
LABEL_RE = re.compile(r'^[a-z0-9]([a-z0-9-]*[a-z0-9])?$')


def looks_like_domain(value):
    return '.' in value and ' ' not in value


def is_allowed(domain):
    """Keep only plain-ASCII name.tld with an allowed tld."""
    if not domain.isascii():
        return False
    parts = domain.split('.')
    if len(parts) != 2:
        return False
    name, tld = parts
    if tld not in ALLOWED_TLDS:
        return False
    if not LABEL_RE.match(name):
        return False
    if EXCLUDE_PUNYCODE and name.startswith('xn--'):
        return False
    return True


def read_domains(filepath):
    domains = []
    with open(filepath, newline='', encoding='utf-8-sig') as f:
        rows = [r for r in csv.reader(f) if r]

    if not rows:
        return domains

    col = 0
    first_cell = rows[0][0].strip()
    if not looks_like_domain(first_cell):
        headers = [h.strip().lower() for h in rows[0]]
        if 'domain' in headers:
            col = headers.index('domain')
        rows = rows[1:]

    for row in rows:
        if col < len(row):
            domain = row[col].strip().lower()
            if domain:
                domains.append(domain)
    return domains


def process_file(infile, outfile):
    domains = read_domains(infile)
    total_out = 0

    with open(outfile, 'w', newline='', encoding='utf-8') as f_out:
        writer = csv.DictWriter(f_out, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()

        for domain_name in domains:
            if not is_allowed(domain_name):
                continue

            main_part, tld = domain_name.split('.')

            writer.writerow({
                "DOMAIN": domain_name,
                "TLD": tld,
                "DROPDATE": DROPDATE,
                "LENGTH": len(main_part),
                "LINK": LINK,
                "SOURCE": SOURCE,
                "TYPE": TYPE,
                "APPRAISAL": ""
            })
            total_out += 1

    print(f'Total records in input file: {len(domains)}')
    print(f'Total records in output file: {total_out}')
    print(f'Filtered out: {len(domains) - total_out}')


if not os.path.isfile(INPUT_FILE):
    print(f'Input file not found: {INPUT_FILE}')
else:
    process_file(INPUT_FILE, OUTPUT_FILE)
    print(f'Wrote {OUTPUT_FILE}')