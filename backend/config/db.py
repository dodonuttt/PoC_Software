import psycopg2

DB_CONFIG = {
    "dbname": "ai_poc",
    "user": "postgres",
    "password": "admin",
    "host": "10.21.100.31",
    "port": "5432"
}

def get_connection():
    return psycopg2.connect(**DB_CONFIG)