"""Synthetic real estate datasets for demos and tests.

Everything here is invented: communities, developers, people and numbers. Emails
use example.com and phone numbers use a reserved-looking +971 50 000 xxxx range.
Same seed, same bytes: CSVs and the workbook are reproducible.

Usage: uv run python samples/real-estate/generate.py [--seed N] [--out DIR]
"""

import argparse
import csv
import random
import re
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import openpyxl

SEED = 20261129
DEFAULT_OUT = Path(__file__).resolve().parent / "data"
FIXED_TIME = datetime(2026, 11, 29)  # workbook metadata and zip timestamps

COMMUNITIES = {  # name -> base price per sqft in AED (fictional)
    "Palm Crescent": 2600,
    "Azure Bay": 2200,
    "Harbour Point": 2050,
    "Sapphire Gardens": 1750,
    "Coral Shores": 1900,
    "Cedar Heights": 1400,
    "Desert Rose": 1100,
    "Falcon Hills": 1250,
    "Oasis Ridge": 950,
    "Amber Lakes": 1000,
}
DEVELOPERS = [
    "Meridian Developments",
    "Sandstone Properties",
    "Bluewater Estates",
    "Horizon Living",
    "Crescent Builders",
    "Pearl Coast Realty",
]
PROJECT_SUFFIXES = ["Residences", "Towers", "Villas", "Gardens", "Heights", "View", "Park"]
UNIT_TYPES = {  # type -> (weight, bedroom range, price factor)
    "Apartment": (70, (0, 3), 1.0),
    "Townhouse": (18, (2, 4), 0.9),
    "Villa": (12, (3, 6), 1.15),
}
SQFT_BY_BEDROOMS = {
    0: (380, 520),
    1: (650, 900),
    2: (1000, 1400),
    3: (1450, 2100),
    4: (2300, 3200),
    5: (3300, 4500),
    6: (4600, 6500),
}
NATIONALITIES = [
    ("United Arab Emirates", 14),
    ("India", 18),
    ("United Kingdom", 10),
    ("Pakistan", 6),
    ("Russia", 7),
    ("China", 5),
    ("Egypt", 4),
    ("Saudi Arabia", 5),
    ("Germany", 3),
    ("France", 3),
    ("Canada", 3),
    ("Lebanon", 3),
    ("Italy", 2),
    ("Other", 17),
]
FIRST_NAMES = [
    "Aisha",
    "Omar",
    "Priya",
    "James",
    "Fatima",
    "Wei",
    "Elena",
    "Yusuf",
    "Sara",
    "Daniel",
    "Layla",
    "Arjun",
    "Noor",
    "Lucas",
    "Mariam",
    "Ivan",
    "Hana",
    "Ravi",
    "Chloe",
    "Khalid",
    "Mei",
    "Tariq",
    "Sofia",
    "Ahmed",
]
LAST_NAMES = [
    "Rahman",
    "Patel",
    "Smith",
    "Haddad",
    "Chen",
    "Ivanova",
    "Khan",
    "Fischer",
    "Mansour",
    "Dubois",
    "Sharma",
    "Nasser",
    "Rossi",
    "Okafor",
    "Silva",
    "Kaur",
    "Hassan",
    "Novak",
    "Lee",
    "Farouk",
]
LEAD_SOURCES = [
    ("Website", 30),
    ("Property portal", 35),
    ("Referral", 12),
    ("Walk-in", 8),
    ("Social media", 15),
]
LEAD_STAGES = [
    ("New", 25),
    ("Contacted", 25),
    ("Viewing", 18),
    ("Negotiation", 10),
    ("Won", 7),
    ("Lost", 15),
]

TXN_START, TXN_END = date(2023, 1, 1), date(2026, 10, 31)


def _weighted(rng: random.Random, options: list[tuple[str, int]]) -> str:
    return rng.choices([o for o, _ in options], weights=[w for _, w in options])[0]


def _date_between(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def _unit(rng: random.Random) -> tuple[str, int, int, float]:
    unit_type = rng.choices(list(UNIT_TYPES), weights=[v[0] for v in UNIT_TYPES.values()])[0]
    _, (lo, hi), factor = UNIT_TYPES[unit_type]
    bedrooms = rng.randint(lo, hi)
    area = rng.randint(*SQFT_BY_BEDROOMS[bedrooms])
    return unit_type, bedrooms, area, factor


def _price(rng: random.Random, community: str, area: int, factor: float, when: date) -> int:
    years = (when - TXN_START).days / 365.25
    trend = 1.08**years  # about 8% a year
    noise = rng.uniform(0.85, 1.15)
    return int(round(COMMUNITIES[community] * area * factor * trend * noise, -3))


def build(seed: int) -> dict[str, list[dict[str, Any]]]:
    rng = random.Random(seed)

    projects: list[dict[str, Any]] = []
    for i in range(1, 41):
        community = rng.choice(list(COMMUNITIES))
        launch = _date_between(rng, date(2021, 1, 1), date(2025, 12, 31))
        age = (date(2026, 11, 29) - launch).days
        status = "Completed" if age > 3 * 365 else "Under construction" if age > 180 else "Launched"
        projects.append(
            {
                "project_id": f"P{i:03d}",
                "name": f"{community} {rng.choice(PROJECT_SUFFIXES)} {i}",
                "developer": rng.choice(DEVELOPERS),
                "community": community,
                "launch_date": launch.isoformat(),
                "units_total": rng.randint(8, 120) * 10,
                "status": status,
            }
        )

    listings: list[dict[str, Any]] = []
    for i in range(1, 3001):
        project = rng.choice(projects)
        listed = _date_between(
            rng, max(date(2024, 1, 1), date.fromisoformat(project["launch_date"])), TXN_END
        )
        unit_type, bedrooms, area, factor = _unit(rng)
        listings.append(
            {
                "listing_id": f"L{i:05d}",
                "project_id": project["project_id"],
                "unit_type": unit_type,
                "bedrooms": bedrooms,
                "area_sqft": area,
                "asking_price_aed": int(
                    _price(rng, project["community"], area, factor, listed) * 1.05
                ),
                "listed_date": listed.isoformat(),
                "status": _weighted(rng, [("Active", 60), ("Under offer", 15), ("Withdrawn", 25)]),
            }
        )

    transactions: list[dict[str, Any]] = []
    for i in range(1, 20001):
        project = rng.choice(projects)
        start = max(TXN_START, date.fromisoformat(project["launch_date"]))
        when = _date_between(rng, start, TXN_END)
        unit_type, bedrooms, area, factor = _unit(rng)
        transactions.append(
            {
                "txn_id": f"T{i:06d}",
                "project_id": project["project_id"],
                "unit_type": unit_type,
                "bedrooms": bedrooms,
                "area_sqft": area,
                "price_aed": int(_price(rng, project["community"], area, factor, when)),
                "txn_date": when.isoformat(),
                "status": _weighted(rng, [("Sold", 93), ("Cancelled", 7)]),
                "buyer_nationality": _weighted(rng, NATIONALITIES),
            }
        )
    transactions.sort(key=lambda t: (t["txn_date"], t["txn_id"]))

    leads: list[dict[str, Any]] = []
    for i in range(1, 5001):
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        created = datetime.combine(
            _date_between(rng, date(2024, 1, 1), TXN_END), datetime.min.time()
        )
        created += timedelta(minutes=rng.randint(8 * 60, 21 * 60))
        leads.append(
            {
                "lead_id": f"LD{i:05d}",
                "full_name": f"{first} {last}",
                "email": f"{first.lower()}.{last.lower()}{i}@example.com",
                "phone": f"+971 50 000 {rng.randint(0, 9999):04d}",
                "source": _weighted(rng, LEAD_SOURCES),
                "project_id": rng.choice(projects)["project_id"],
                "created_at": created.isoformat(timespec="minutes"),
                "stage": _weighted(rng, LEAD_STAGES),
            }
        )

    return {
        "projects": projects,
        "listings": listings,
        "transactions": transactions,
        "leads": leads,
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _normalise_zip(path: Path) -> None:
    """Rewrite the xlsx with fixed entry timestamps so the bytes are reproducible."""
    with zipfile.ZipFile(path) as src:
        entries = [(info, src.read(info)) for info in src.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as dst:
        for info, data in entries:
            if info.filename == "docProps/core.xml":  # openpyxl stamps "modified" on save
                stamp = FIXED_TIME.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
                data = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>" + stamp, data)
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME.timetuple()[:6])
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = info.external_attr
            dst.writestr(fixed, data)


def _write_workbook(path: Path, tables: dict[str, list[dict[str, Any]]]) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.worksheets[0])  # drop the default empty sheet
    wb.properties.creator = "Storey sample generator"
    wb.properties.created = FIXED_TIME
    wb.properties.modified = FIXED_TIME
    for name, rows in tables.items():
        sheet = wb.create_sheet(name.capitalize())
        sheet.append(list(rows[0]))
        for row in rows:
            sheet.append(list(row.values()))
    wb.save(path)
    _normalise_zip(path)


def generate(seed: int = SEED, out_dir: Path = DEFAULT_OUT) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tables = build(seed)
    paths: dict[str, Path] = {}
    for name, rows in tables.items():
        paths[name] = out_dir / f"{name}.csv"
        _write_csv(paths[name], rows)
    paths["workbook"] = out_dir / "storey-sample.xlsx"
    _write_workbook(paths["workbook"], tables)
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    for name, path in generate(args.seed, args.out).items():
        print(f"{name:13} {path}")
