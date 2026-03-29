import psycopg2
import os
import math
from datetime import date, datetime
from dotenv import load_dotenv

load_dotenv()

# --- Configuration ---

# How much each crime type hurts the score
SEVERITY_WEIGHTS = {
    "Rape":                10.0,
    "Kidnapping of women":  9.0,
    "Dowry death":          9.0,
    "Molestation":          8.0,
    "Sexual harassment":    8.0,
    "Assault to disrobe":   8.0,
    "Stalking":             7.0,
    "Cruelty by husband":   7.0,
    "Voyeurism":            6.0,
    "Robbery":              5.0,
    "Insulting modesty":    5.0,
    "Assault":              4.0,
    "Theft/snatching":      3.0,
    "Other":                1.0,
}

# Time-of-day multipliers — night is most dangerous
TIME_MULTIPLIERS = {
    "morning":   1.0,   # 6am–12pm
    "afternoon": 1.1,   # 12pm–6pm
    "evening":   1.4,   # 6pm–10pm
    "night":     1.8,   # 10pm–6am
}

# How fast older crimes lose impact
# crimes from 1 year ago = ~37% weight, 2 years ago = ~14%
DECAY_RATE = 1.0

def recency_decay(incident_date: date) -> float:
    """Exponential decay based on how old the crime is."""
    today = date.today()
    days_old = (today - incident_date).days
    years_old = days_old / 365.0
    return math.exp(-DECAY_RATE * years_old)

def calculate_raw_score(crimes: list) -> float:
    """
    Calculate raw crime index for a ward.
    Higher = more dangerous (before converting to 0-100 scale).
    """
    total = 0.0
    for crime in crimes:
        crime_type = crime["crime_type"]
        incident_date = crime["incident_date"]

        severity = SEVERITY_WEIGHTS.get(crime_type, 1.0)
        decay = recency_decay(incident_date)
        total += severity * decay

    return total

def normalize_score(raw: float, max_raw: float) -> int:
    """
    Convert raw crime index to a 0-100 safety score.
    Higher score = SAFER. 100 = perfectly safe, 0 = most dangerous.
    """
    if max_raw == 0:
        return 100
    normalized = raw / max_raw
    safety = 100 - int(normalized * 100)
    return max(0, min(100, safety))

def get_score_band(score: int) -> str:
    if score >= 80:
        return "Safe"
    elif score >= 55:
        return "Moderate"
    elif score >= 30:
        return "Caution"
    else:
        return "High Risk"

def calculate_all_ward_scores():
    conn = psycopg2.connect(os.getenv("NEON_DATABASE_URL"))
    cur = conn.cursor()

    # Get all wards
    cur.execute("SELECT id, ward_name, zone FROM wards ORDER BY id;")
    wards = cur.fetchall()

    print(f"Calculating safety scores for {len(wards)} wards...\n")

    ward_raw_scores = {}

    for ward_id, ward_name, zone in wards:
        # Get all crimes for this ward
        cur.execute("""
            SELECT crime_type, incident_date
            FROM crimes
            WHERE ward_id = %s
            AND incident_date IS NOT NULL;
        """, (ward_id,))
        rows = cur.fetchall()

        crimes = [
            {"crime_type": row[0], "incident_date": row[1]}
            for row in rows
        ]

        ward_raw_scores[ward_id] = {
            "ward_name": ward_name,
            "zone": zone,
            "raw": calculate_raw_score(crimes),
            "crime_count": len(crimes),
        }

    # Find max raw score across all wards for normalization
    max_raw = max(
        (v["raw"] for v in ward_raw_scores.values()),
        default=1.0
    )

    print(f"{'Ward':<20} {'Zone':<20} {'Morning':>8} {'Afternoon':>10} "
          f"{'Evening':>8} {'Night':>6} {'Band':<12}")
    print("-" * 90)

    for ward_id, data in ward_raw_scores.items():
        raw = data["raw"]

        # Apply time-of-day multiplier then normalize
        scores = {}
        for time_slot, multiplier in TIME_MULTIPLIERS.items():
            adjusted_raw = raw * multiplier
            # Re-normalize against adjusted max
            adjusted_max = max_raw * multiplier
            scores[time_slot] = normalize_score(adjusted_raw, adjusted_max)

        band = get_score_band(scores["night"])  # band based on worst case

        print(
            f"{data['ward_name']:<20} {data['zone']:<20} "
            f"{scores['morning']:>8} {scores['afternoon']:>10} "
            f"{scores['evening']:>8} {scores['night']:>6} "
            f"{band:<12}"
        )

        # Write scores back to DB
        cur.execute("""
            UPDATE wards SET
                safety_score_morning   = %s,
                safety_score_afternoon = %s,
                safety_score_evening   = %s,
                safety_score_night     = %s,
                score_updated_at       = NOW()
            WHERE id = %s;
        """, (
            scores["morning"],
            scores["afternoon"],
            scores["evening"],
            scores["night"],
            ward_id,
        ))

    conn.commit()

    # Summary stats
    print("\n--- Summary ---")
    cur.execute("""
        SELECT
            zone,
            ROUND(AVG(safety_score_night)) as avg_night_score,
            MIN(safety_score_night) as worst,
            MAX(safety_score_night) as best
        FROM wards
        GROUP BY zone
        ORDER BY avg_night_score;
    """)
    print(f"\n{'Zone':<25} {'Avg night score':>16} {'Worst':>6} {'Best':>5}")
    print("-" * 56)
    for row in cur.fetchall():
        zone, avg, worst, best = row
        band = get_score_band(int(avg))
        print(f"{zone:<25} {int(avg):>16} {worst:>6} {best:>5}  [{band}]")

    cur.execute("""
        SELECT ward_name, zone, safety_score_night
        FROM wards
        ORDER BY safety_score_night ASC
        LIMIT 5;
    """)
    print("\nTop 5 most unsafe wards (night score):")
    for i, row in enumerate(cur.fetchall(), 1):
        print(f"  {i}. {row[0]} ({row[1]}) — score: {row[2]}")

    cur.execute("""
        SELECT ward_name, zone, safety_score_night
        FROM wards
        ORDER BY safety_score_night DESC
        LIMIT 5;
    """)
    print("\nTop 5 safest wards (night score):")
    for i, row in enumerate(cur.fetchall(), 1):
        print(f"  {i}. {row[0]} ({row[1]}) — score: {row[2]}")

    cur.close()
    conn.close()
    print("\n✓ All ward scores updated in database.")

if __name__ == "__main__":
    calculate_all_ward_scores()