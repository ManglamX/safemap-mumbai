import psycopg2
from dotenv import load_dotenv
import os

load_dotenv()

def get_conn():
    return psycopg2.connect(os.getenv("NEON_DATABASE_URL"))

def test_connection():
    conn = get_conn()
    cur = conn.cursor()

    # Check PostGIS is enabled
    cur.execute("SELECT PostGIS_Version();")
    postgis_version = cur.fetchone()[0]
    print(f"PostGIS version: {postgis_version}")

    # Check all tables exist
    cur.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public'
        ORDER BY table_name;
    """)
    tables = [row[0] for row in cur.fetchall()]
    print(f"Tables found: {tables}")

    cur.close()
    conn.close()

if __name__ == "__main__":
    test_connection()