import requests
import psycopg2
from dotenv import load_dotenv
import os
import time

load_dotenv()

# Mumbai's 24 administrative wards (official BMC ward list)
# Each ward has name, ward code, and zone
MUMBAI_WARDS = [
    ("A Ward", "A", "South Mumbai"),
    ("B Ward", "B", "South Mumbai"),
    ("C Ward", "C", "South Mumbai"),
    ("D Ward", "D", "South Mumbai"),
    ("E Ward", "E", "South Mumbai"),
    ("F/N Ward", "FN", "South Mumbai"),
    ("F/S Ward", "FS", "South Mumbai"),
    ("G/N Ward", "GN", "Western Suburbs"),
    ("G/S Ward", "GS", "Western Suburbs"),
    ("H/E Ward", "HE", "Western Suburbs"),
    ("H/W Ward", "HW", "Western Suburbs"),
    ("K/E Ward", "KE", "Western Suburbs"),
    ("K/W Ward", "KW", "Western Suburbs"),
    ("P/N Ward", "PN", "Western Suburbs"),
    ("P/S Ward", "PS", "Western Suburbs"),
    ("R/C Ward", "RC", "Western Suburbs"),
    ("R/N Ward", "RN", "Western Suburbs"),
    ("R/S Ward", "RS", "Western Suburbs"),
    ("L Ward", "L", "Eastern Suburbs"),
    ("M/E Ward", "ME", "Eastern Suburbs"),
    ("M/W Ward", "MW", "Eastern Suburbs"),
    ("N Ward", "N", "Eastern Suburbs"),
    ("S Ward", "S", "Eastern Suburbs"),
    ("T Ward", "T", "Eastern Suburbs"),
]

def try_overpass_query():
    """Try multiple Overpass query strategies for Mumbai wards."""
    overpass_url = "https://overpass-api.de/api/interpreter"

    # Strategy 1: admin_level 8 inside Mumbai area level 6
    queries = [
        """
        [out:json][timeout:60];
        area["name"="Mumbai"]["admin_level"="6"]->.mumbai;
        relation["admin_level"="8"](area.mumbai);
        out tags;
        """,
        # Strategy 2: search by name directly
        """
        [out:json][timeout:60];
        relation["name"~"Ward"]["admin_level"="8"]["is_in:city"="Mumbai"];
        out tags;
        """,
    ]

    for i, query in enumerate(queries):
        print(f"Trying Overpass query strategy {i+1}...")
        try:
            response = requests.post(overpass_url, data=query, timeout=60)
            data = response.json()
            elements = data.get("elements", [])
            print(f"  → Found {len(elements)} elements")
            if elements:
                return elements
        except Exception as e:
            print(f"  → Failed: {e}")
        time.sleep(2)

    return []

def load_ward_boundaries():
    conn = psycopg2.connect(os.getenv("NEON_DATABASE_URL"))
    cur = conn.cursor()

    # Try live OSM data first
    elements = try_overpass_query()

    if elements:
        print(f"Loading {len(elements)} wards from OpenStreetMap...")
        inserted = 0
        for element in elements:
            tags = element.get("tags", {})
            ward_name = tags.get("name", "Unknown Ward")
            ward_number = tags.get("ref", tags.get("local_ref", None))
            zone = tags.get("zone", None)

            cur.execute("""
                INSERT INTO wards (ward_name, ward_number, zone)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING;
            """, (ward_name, ward_number, zone))
            inserted += 1

        conn.commit()
        print(f"✓ Inserted {inserted} wards from OSM.")

    else:
        # Fallback: use the official BMC 24-ward list
        print("OSM query returned no results. Using official BMC ward list as fallback...")
        inserted = 0
        for ward_name, ward_code, zone in MUMBAI_WARDS:
            cur.execute("""
                INSERT INTO wards (ward_name, ward_number, zone)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING;
            """, (ward_name, ward_code, zone))
            inserted += 1

        conn.commit()
        print(f"✓ Inserted {inserted} wards from BMC fallback list.")

    # Verify
    cur.execute("SELECT COUNT(*) FROM wards;")
    count = cur.fetchone()[0]
    print(f"✓ Total wards in database: {count}")

    cur.execute("SELECT ward_name, ward_number, zone FROM wards LIMIT 5;")
    print("\nSample wards:")
    for row in cur.fetchall():
        print(f"  {row[0]} ({row[1]}) — {row[2]}")

    cur.close()
    conn.close()

if __name__ == "__main__":
    load_ward_boundaries()