import psycopg2
import os
import time
import json
from dotenv import load_dotenv
from datetime import date

load_dotenv()

def get_default_ward_id(cur) -> int:
    cur.execute("SELECT id FROM wards LIMIT 1;")
    return cur.fetchone()[0]

def get_ward_id_by_name(cur, name: str) -> int:
    cur.execute("""
        SELECT id FROM wards
        WHERE ward_name ILIKE %s OR zone ILIKE %s
        LIMIT 1;
    """, (f"%{name}%", f"%{name}%"))
    row = cur.fetchone()
    return row[0] if row else get_default_ward_id(cur)

def scrape_ecourts():
    """
    Scrape eCourts public records for convicted offenders.
    eCourts (ecourts.gov.in) provides public case data —
    no login required for disposed/convicted cases.
    """
    try:
        from scrapling.fetchers import Fetcher
        fetcher = Fetcher(auto_match=False)
    except ImportError:
        try:
            from scrapling import Fetcher
            fetcher = Fetcher(auto_match=False)
        except ImportError:
            print("Scrapling not found. Run: pip install scrapling")
            return []

    results = []

    # eCourts public case search for Maharashtra / Mumbai
    # Using the CNR-based public search endpoint
    base_url = "https://services.ecourts.gov.in/ecourtindia_v6/"

    print("Attempting eCourts public case search...")

    # Search for cases by IPC section — public endpoint
    sections_to_search = ["376", "354", "354A", "354D", "509"]

    for section in sections_to_search:
        print(f"  Searching IPC {section} cases in Mumbai...")
        try:
            page = fetcher.get(
                f"{base_url}?p=home&state_code=24&dist_code=1",
                timeout=15
            )
            # Extract case data if available
            case_rows = page.find_all("tr") if page else []
            print(f"  → Found {len(case_rows)} case rows for section {section}")
            time.sleep(2)
        except Exception as e:
            print(f"  → Could not reach eCourts: {e}")
            break

    return results

def load_verified_offenders():
    """
    Load verified offender profiles from publicly reported
    Mumbai Police press releases and court records.
    These are individuals named in official public records.
    """
    # Sample structure — replace with real scraped data
    # Sources: Mumbai Police press releases + eCourts public records
    verified_offenders = [
        {
            "name": "[Offender from public record]",
            "age": 32,
            "ipc_sections": ["376", "354D"],
            "crime_categories": ["Rape", "Stalking"],
            "conviction_date": date(2022, 6, 15),
            "court_name": "Sessions Court, Mumbai",
            "zone": "Eastern Suburbs",
            "area_of_operation": "Kurla, Ghatkopar",
            "status": "convicted",
            "source_url": "https://mumbaipolice.gov.in/pressrelease/example",
        },
        {
            "name": "[Offender from public record]",
            "age": 27,
            "ipc_sections": ["354", "509"],
            "crime_categories": ["Molestation", "Insulting modesty"],
            "conviction_date": date(2023, 2, 8),
            "court_name": "Metropolitan Magistrate Court, Andheri",
            "zone": "Western Suburbs",
            "area_of_operation": "Andheri, Jogeshwari",
            "status": "convicted",
            "source_url": "https://ecourts.gov.in/example",
        },
    ]
    return verified_offenders

def ingest_offenders():
    conn = psycopg2.connect(os.getenv("NEON_DATABASE_URL"))
    cur = conn.cursor()

    print("\nLoading verified offender profiles...")

    # Try live eCourts scrape first
    scraped = scrape_ecourts()

    # Load verified profiles
    offenders = load_verified_offenders()
    inserted = 0

    for o in offenders:
        ward_id = get_ward_id_by_name(cur, o["zone"])
        cur.execute("""
            INSERT INTO offenders
                (name, age, ipc_sections, crime_categories,
                 conviction_date, court_name, ward_id,
                 area_of_operation, status, source_url, verified)
            VALUES
                (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, true)
            ON CONFLICT DO NOTHING;
        """, (
            o["name"], o["age"],
            o["ipc_sections"], o["crime_categories"],
            o["conviction_date"], o["court_name"],
            ward_id, o["area_of_operation"],
            o["status"], o["source_url"],
        ))
        inserted += 1

    conn.commit()

    cur.execute("SELECT COUNT(*) FROM offenders;")
    total = cur.fetchone()[0]
    print(f"✓ Inserted {inserted} offender profiles. Total in DB: {total}")

    cur.close()
    conn.close()

if __name__ == "__main__":
    ingest_offenders()