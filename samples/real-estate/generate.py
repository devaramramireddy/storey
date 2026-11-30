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


AGENTS = [
    "Noor Haddad",
    "Ravi Sharma",
    "Chloe Dubois",
    "Omar Nasser",
    "Mei Chen",
    "Lucas Silva",
    "Aisha Rahman",
    "Ivan Novak",
]


def _put_row(sheet: Any, row: int, values: list[Any]) -> None:
    for column, value in enumerate(values, start=1):
        sheet.cell(row=row, column=column, value=value)


def _write_edge_workbook(path: Path, seed: int) -> None:
    """Excel shapes real users send (ING-4): titles, merged two-row headers, two tables
    on one sheet, totals rows, serial dates without a date format, mixed-type columns,
    and empty rows and columns."""
    rng = random.Random(seed + 4)
    wb = openpyxl.Workbook()
    wb.remove(wb.worksheets[0])

    sales = wb.create_sheet("Sales report")
    sales["A1"] = "Storey Realty - Quarterly sales report"
    sales["A3"], sales["B3"], sales["D3"] = "Community", "Q1", "Q2"
    sales.merge_cells("A3:A4")
    sales.merge_cells("B3:C3")
    sales.merge_cells("D3:E3")
    sales["B4"], sales["C4"], sales["D4"], sales["E4"] = (
        "Units",
        "Revenue (AED)",
        "Units",
        "Revenue (AED)",
    )
    totals = [0, 0, 0, 0]
    for r, community in enumerate(COMMUNITIES, start=5):
        values = [rng.randint(5, 60), rng.randint(5, 60)]
        numbers = [
            values[0],
            values[0] * rng.randint(900, 2600) * 1000,
            values[1],
            values[1] * rng.randint(900, 2600) * 1000,
        ]
        sales.cell(row=r, column=1, value=community)
        for c, v in enumerate(numbers, start=2):
            sales.cell(row=r, column=c, value=v)
        for i in range(4):
            totals[i] += numbers[i]
    total_row = 5 + len(COMMUNITIES)
    sales.cell(row=total_row, column=1, value="Total")
    for i, v in enumerate(totals, start=2):
        sales.cell(row=total_row, column=i, value=v)
    start = total_row + 2
    for c, h in enumerate(["Agent", "Deals", "Commission (AED)"], start=1):
        sales.cell(row=start, column=c, value=h)
    deals_total = commission_total = 0
    for r, agent in enumerate(AGENTS, start=start + 1):
        deals, commission = rng.randint(3, 40), rng.randint(50, 900) * 1000
        deals_total += deals
        commission_total += commission
        _put_row(sales, r, [agent, deals, commission])
    _put_row(sales, start + 1 + len(AGENTS), ["Grand total", deals_total, commission_total])

    dates = wb.create_sheet("Dates as numbers")
    dates.append(["Deal ID", "Deal date", "Price (AED)"])
    for i in range(1, 31):
        dates.append([f"D-{i:03d}", rng.randint(44927, 46326), rng.randint(600, 9000) * 1000])

    mixed = wb.create_sheet("Mixed")
    # Starts at B2; column C stays empty; row 12 is blank inside the table.
    for c, h in zip((2, 4, 5), ("Unit", "Size", "Notes"), strict=True):
        mixed.cell(row=2, column=c, value=h)
    for i in range(1, 21):
        r = 2 + i + (1 if i > 9 else 0)
        size: int | str = rng.randint(400, 3000)
        if i in (3, 7, 15):
            size = rng.choice(["approx 900", "1,200 sqft", "TBC"])
        mixed.cell(row=r, column=2, value=f"U-{i:02d}")
        mixed.cell(row=r, column=4, value=size)
        mixed.cell(
            row=r, column=5, value=rng.choice(["corner", "sea view", "", "upgraded"]) or None
        )

    wb.properties.creator = "Storey sample generator"
    wb.properties.created = FIXED_TIME
    wb.properties.modified = FIXED_TIME
    wb.save(path)
    _normalise_zip(path)


SHOWCASE_COMMUNITIES = {  # community -> (emirate, tier, base AED/sqft, lat, lon), fictional
    "Palm Crescent": ("Dubai", "Luxury", 2600, 25.112, 55.139),
    "Azure Bay": ("Dubai", "Luxury", 2200, 25.080, 55.140),
    "Harbour Point": ("Dubai", "Upper mid", 2050, 25.200, 55.350),
    "Cedar Heights": ("Dubai", "Mid", 1400, 25.050, 55.250),
    "Desert Rose": ("Dubai", "Affordable", 1100, 25.000, 55.300),
    "Saadiyat Shores": ("Abu Dhabi", "Luxury", 2100, 24.540, 54.430),
    "Reem Waterfront": ("Abu Dhabi", "Upper mid", 1500, 24.495, 54.405),
    "Yas Meadows": ("Abu Dhabi", "Mid", 1300, 24.470, 54.600),
    "Al Noor Gardens": ("Sharjah", "Affordable", 750, 25.330, 55.420),
    "Marina Quay": ("Ras Al Khaimah", "Mid", 1000, 25.680, 55.780),
    "Corniche Vista": ("Ajman", "Affordable", 650, 25.410, 55.440),
}
SHOWCASE_TYPES = {  # type -> (segment, weight, bedrooms, sqft range, has plot)
    "Studio": ("Residential", 14, (0, 0), (350, 550), False),
    "Apartment": ("Residential", 40, (1, 4), (650, 2400), False),
    "Penthouse": ("Residential", 3, (3, 5), (3000, 7000), False),
    "Townhouse": ("Residential", 14, (2, 4), (1600, 3200), True),
    "Villa": ("Residential", 12, (3, 7), (2800, 9000), True),
    "Office": ("Commercial", 9, (0, 0), (500, 6000), False),
    "Retail": ("Commercial", 5, (0, 0), (300, 4000), False),
    "Warehouse": ("Commercial", 3, (0, 0), (5000, 40000), True),
}
AGENCIES = ["Keystone Realty", "Dune & Co", "Harbourline Homes", "Atlas Property", "Nakheel Lane"]
VIEWS = [("Sea", 15), ("Park", 18), ("City", 30), ("Golf", 7), ("Canal", 10), ("None", 20)]
AGE_BANDS = [("18-24", 3), ("25-34", 28), ("35-44", 34), ("45-54", 22), ("55-64", 10), ("65+", 3)]
SHOWCASE_NATIONALITIES = [*NATIONALITIES, ("Iceland", 0.05), ("Bhutan", 0.04), ("Fiji", 0.03)]
NOTES = [
    "",
    "",
    "",
    "Buyer asked for early handover",
    "Repeat client",
    "Price agreed after second viewing",
    "Corner unit, extra balcony",
    "عرض خاص لنهاية العام",  # "year-end special offer"
    "تم الدفع نقداً",  # "paid in cash"
    "Café-ready ground floor ✓",
]


def build_showcase(seed: int) -> dict[str, list[dict[str, Any]]]:
    """One wide table with every column type and dimension kind, plus two lookups."""
    rng = random.Random(seed + 7)
    developers = {c: rng.choice(DEVELOPERS) for c in SHOWCASE_COMMUNITIES}
    communities = [
        {
            "community": name,
            "emirate": emirate,
            "tier": tier,
            "developer": developers[name],
            "base_price_per_sqft": base,
            "latitude": lat,
            "longitude": lon,
            "established_year": rng.randint(2002, 2022),
            "has_metro": rng.random() < 0.4,
        }
        for name, (emirate, tier, base, lat, lon) in SHOWCASE_COMMUNITIES.items()
    ]
    agents = []
    for i in range(1, 61):
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        agents.append(
            {
                "agent_id": f"A{i:03d}",
                "agent_name": f"{first} {last}",
                "agency": rng.choice(AGENCIES),
                "licence_year": rng.randint(2008, 2025),
                "languages": ", ".join(
                    sorted(rng.sample(["Arabic", "English", "Hindi", "Russian", "Urdu"], 2))
                ),
            }
        )
    start, end = date(2022, 1, 1), date(2026, 10, 31)
    deals: list[dict[str, Any]] = []
    types = list(SHOWCASE_TYPES)
    for i in range(1, 6001):
        community = rng.choice(list(SHOWCASE_COMMUNITIES))
        emirate, tier, base, lat, lon = SHOWCASE_COMMUNITIES[community]
        ptype = rng.choices(types, weights=[v[1] for v in SHOWCASE_TYPES.values()])[0]
        segment, _, (blo, bhi), (alo, ahi), has_plot = SHOWCASE_TYPES[ptype]
        bedrooms = rng.randint(blo, bhi)
        area = rng.randint(alo, ahi)
        when = _date_between(rng, start, end)
        years = (when - start).days / 365.25
        factor = {"Commercial": 0.85}.get(segment, 1.0) * (0.55 if ptype == "Warehouse" else 1)
        listing = int(round(base * area * factor * 1.07**years * rng.uniform(0.85, 1.2), -3))
        discount = round(rng.choice([0, 0, 0.01, 0.02, 0.03, 0.05, 0.08]), 2)
        price = int(round(listing * (1 - discount), -3))
        cash = rng.random() < 0.45
        status = _weighted(rng, [("Closed", 85), ("Pending", 9), ("Cancelled", 6)])
        agent = rng.choice(agents)
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        apartment_like = ptype in {"Studio", "Apartment", "Penthouse", "Office"}
        deals.append(
            {
                "deal_id": f"D{i:05d}",
                "deal_date": when.isoformat(),
                "closed_at": (
                    datetime.combine(when, datetime.min.time())
                    + timedelta(minutes=rng.randint(9 * 60, 20 * 60))
                ).isoformat(timespec="minutes")
                if status == "Closed"
                else "",
                "emirate": emirate,
                "community": community,
                "building": " ".join(
                    [community.split()[0], rng.choice(PROJECT_SUFFIXES), str(rng.randint(1, 12))]
                ),
                "latitude": round(lat + rng.uniform(-0.02, 0.02), 5),
                "longitude": round(lon + rng.uniform(-0.02, 0.02), 5),
                "segment": segment,
                "property_type": ptype,
                "tier": tier,
                "bedrooms": bedrooms,
                "bathrooms": max(1, bedrooms + rng.choice([0, 1]))
                if segment == "Residential"
                else 1,
                "area_sqft": area,
                "plot_sqft": int(area * rng.uniform(1.2, 2.5)) if has_plot else "",
                "floor": rng.randint(1, 60) if apartment_like else "",
                "view": _weighted(rng, VIEWS),
                "furnished": "true" if rng.random() < 0.35 else "false",
                "has_parking": "true" if rng.random() < 0.8 else "false",
                "off_plan": "true" if rng.random() < 0.3 else "false",
                "completion_year": rng.randint(2010, 2029),
                "listing_price_aed": listing,
                "price_aed": price,
                "price_per_sqft": round(price / area, 2),
                "discount_pct": discount,
                "service_charge_aed": round(area * rng.uniform(8, 28), 2),
                "commission_pct": rng.choice([0.01, 0.015, 0.02, 0.02, 0.025]),
                "payment_method": "Cash" if cash else "Mortgage",
                "mortgage_ltv": "" if cash else round(rng.uniform(0.5, 0.8), 2),
                "buyer_type": "Company" if rng.random() < 0.12 else "Individual",
                "buyer_nationality": _weighted(rng, SHOWCASE_NATIONALITIES),  # type: ignore[arg-type]
                "buyer_age_band": _weighted(rng, AGE_BANDS),
                "buyer_email": f"{first.lower()}.{last.lower()}.{i}@example.com",
                "buyer_phone": f"+971 50 000 {rng.randint(0, 9999):04d}",
                "agent_id": agent["agent_id"],
                "agent_name": agent["agent_name"],
                "agency": agent["agency"],
                "channel": _weighted(rng, LEAD_SOURCES),
                "days_on_market": rng.randint(1, 240),
                "rating": rng.choices([1, 2, 3, 4, 5], weights=[3, 5, 15, 40, 37])[0],
                "satisfaction": round(rng.uniform(5.5, 10), 1),
                "status": status,
                "notes": rng.choice(NOTES),
            }
        )
    deals.sort(key=lambda d: (d["deal_date"], d["deal_id"]))
    return {"deals": deals, "communities": communities, "agents": agents}


def _excel_typed(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Real Excel cells: blanks, TRUE/FALSE, dates and date-times instead of text."""

    def cell(key: str, value: Any) -> Any:
        if value == "":
            return None
        if value in ("true", "false"):
            return value == "true"
        if key.endswith("_date"):
            return date.fromisoformat(value)
        if key.endswith("_at"):
            return datetime.fromisoformat(value)
        return value

    return [{k: cell(k, v) for k, v in row.items()} for row in rows]


def generate(seed: int = SEED, out_dir: Path = DEFAULT_OUT) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tables = build(seed)
    paths: dict[str, Path] = {}
    for name, rows in tables.items():
        paths[name] = out_dir / f"{name}.csv"
        _write_csv(paths[name], rows)
    paths["workbook"] = out_dir / "storey-sample.xlsx"
    _write_workbook(paths["workbook"], tables)
    paths["edge_workbook"] = out_dir / "storey-edge-cases.xlsx"
    _write_edge_workbook(paths["edge_workbook"], seed)
    showcase = build_showcase(seed)
    paths["showcase"] = out_dir / "showcase-deals.csv"
    _write_csv(paths["showcase"], showcase["deals"])
    paths["showcase_communities"] = out_dir / "showcase-communities.csv"
    _write_csv(paths["showcase_communities"], showcase["communities"])
    paths["showcase_agents"] = out_dir / "showcase-agents.csv"
    _write_csv(paths["showcase_agents"], showcase["agents"])
    paths["showcase_workbook"] = out_dir / "storey-showcase.xlsx"
    _write_workbook(
        paths["showcase_workbook"],
        {
            "Deals": _excel_typed(showcase["deals"]),
            "Communities": showcase["communities"],
            "Agents": showcase["agents"],
        },
    )
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    for name, path in generate(args.seed, args.out).items():
        print(f"{name:13} {path}")
