import os
from getpass import getpass
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

host = os.getenv("TIGERDB_HOST") or input("Enter your Tiger Cloud host: ").strip()
port = int(os.getenv("TIGERDB_PORT", "31241"))
database = os.getenv("TIGERDB_NAME", "tsdb")
user = os.getenv("TIGERDB_USER", "tsdbadmin")
password = getpass("Enter your working Tiger Cloud password: ")

print("Connecting...")

conn = psycopg2.connect(
    host=host,
    port=port,
    database=database,
    user=user,
    password=password,
    sslmode="require",
)

print("Python connected successfully!")

conn.close()

print("Connection closed.")