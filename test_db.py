from db import get_connection


def main():
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SHOW TABLES")
        tables = [row[0] for row in cur.fetchall()]
        print("Koneksi berhasil. Tabel:", tables)
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
