from datetime import datetime


def find_user_by_identity(cur, identitas: str):
    cur.execute(
        "SELECT * FROM users WHERE email = %s OR nim = %s LIMIT 1",
        (identitas, identitas),
    )
    return cur.fetchone()


def list_aset(cur):
    cur.execute("SELECT * FROM ruang_fasilitas ORDER BY jenis, nama_aset")
    return cur.fetchall()


def list_aset_tersedia(cur):
    cur.execute(
        """
        SELECT * FROM ruang_fasilitas
        WHERE stok_tersedia > 0 AND status != 'Rusak/Maintenance'
        ORDER BY jenis, nama_aset
        """
    )
    return cur.fetchall()


def get_aset_by_id(cur, id_aset: int):
    cur.execute("SELECT * FROM ruang_fasilitas WHERE id_aset = %s", (id_aset,))
    return cur.fetchone()


def insert_aset(
    cur,
    nama_aset: str,
    jenis: str,
    lokasi: str,
    stok_tersedia: int,
    status: str,
):
    cur.execute(
        """
        INSERT INTO ruang_fasilitas (nama_aset, jenis, lokasi, stok_tersedia, status)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (nama_aset, jenis, lokasi, stok_tersedia, status),
    )


def update_aset(
    cur,
    id_aset: int,
    nama_aset: str,
    jenis: str,
    lokasi: str,
    stok_tersedia: int,
    status: str,
):
    cur.execute(
        """
        UPDATE ruang_fasilitas
        SET nama_aset = %s, jenis = %s, lokasi = %s, stok_tersedia = %s, status = %s
        WHERE id_aset = %s
        """,
        (nama_aset, jenis, lokasi, stok_tersedia, status, id_aset),
    )


def list_peminjaman(cur, role: str, user_id: int, status_filter: str = ""):
    sql = """
        SELECT
            p.*,
            u.nama_lengkap AS peminjam,
            u.nim,
            a.nama_lengkap AS pengonfirmasi,
            GROUP_CONCAT(
                CONCAT(rf.nama_aset, ' (', dp.jumlah, ')')
                ORDER BY rf.nama_aset
                SEPARATOR ', '
            ) AS daftar_item
        FROM peminjaman p
        JOIN users u ON p.id_user = u.id_user
        LEFT JOIN users a ON p.dikonfirmasi_oleh = a.id_user
        LEFT JOIN detail_peminjaman dp ON p.id_peminjaman = dp.id_peminjaman
        LEFT JOIN ruang_fasilitas rf ON dp.id_aset = rf.id_aset
    """
    conditions = []
    params = []

    if role != "Admin":
        conditions.append("p.id_user = %s")
        params.append(user_id)

    if status_filter in {"Sedang Dipinjam", "Menunggu Konfirmasi Kembali", "Selesai"}:
        conditions.append("p.status_pinjam = %s")
        params.append(status_filter)

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    sql += " GROUP BY p.id_peminjaman ORDER BY p.waktu_pinjam DESC"
    cur.execute(sql, tuple(params))
    return cur.fetchall()


def get_peminjaman_by_id(cur, id_peminjaman: int):
    cur.execute(
        """
        SELECT p.*, u.nama_lengkap AS peminjam
        FROM peminjaman p
        JOIN users u ON p.id_user = u.id_user
        WHERE p.id_peminjaman = %s
        """,
        (id_peminjaman,),
    )
    return cur.fetchone()


def get_detail_peminjaman(cur, id_peminjaman: int):
    cur.execute(
        """
        SELECT dp.id_aset, dp.jumlah, rf.nama_aset, rf.jenis, rf.lokasi
        FROM detail_peminjaman dp
        JOIN ruang_fasilitas rf ON dp.id_aset = rf.id_aset
        WHERE dp.id_peminjaman = %s
        """,
        (id_peminjaman,),
    )
    return cur.fetchall()


def create_peminjaman_tx(
    cur,
    user_id: int,
    keperluan: str,
    waktu_pinjam: datetime,
    aggregated: dict,
):
    cur.execute(
        """
        INSERT INTO peminjaman (id_user, keperluan, waktu_pinjam, status_pinjam)
        VALUES (%s, %s, %s, 'Sedang Dipinjam')
        """,
        (user_id, keperluan, waktu_pinjam),
    )
    id_peminjaman = cur.lastrowid

    for id_aset, qty in aggregated.items():
        cur.execute(
            """
            SELECT nama_aset, stok_tersedia, status
            FROM ruang_fasilitas
            WHERE id_aset = %s FOR UPDATE
            """,
            (id_aset,),
        )
        aset = cur.fetchone()
        if not aset:
            raise ValueError("Aset tidak ditemukan.")
        if aset["status"] == "Rusak/Maintenance":
            raise ValueError(f"{aset['nama_aset']} sedang Rusak/Maintenance.")
        if aset["stok_tersedia"] < qty:
            raise ValueError(f"Stok {aset['nama_aset']} tidak mencukupi.")

        cur.execute(
            """
            INSERT INTO detail_peminjaman (id_peminjaman, id_aset, jumlah)
            VALUES (%s, %s, %s)
            """,
            (id_peminjaman, id_aset, qty),
        )

        sisa = aset["stok_tersedia"] - qty
        status_baru = "Dipinjam" if sisa == 0 else "Tersedia"
        cur.execute(
            """
            UPDATE ruang_fasilitas
            SET stok_tersedia = %s, status = %s
            WHERE id_aset = %s
            """,
            (sisa, status_baru, id_aset),
        )

    return id_peminjaman


def submit_pengembalian(cur, id_peminjaman: int, waktu_kembali: datetime):
    cur.execute(
        """
        UPDATE peminjaman
        SET waktu_kembali = %s, status_pinjam = 'Menunggu Konfirmasi Kembali'
        WHERE id_peminjaman = %s AND status_pinjam = 'Sedang Dipinjam'
        """,
        (waktu_kembali, id_peminjaman),
    )


def confirm_pengembalian_tx(
    cur,
    id_peminjaman: int,
    waktu_kembali: datetime,
    kondisi: str,
    admin_id: int,
):
    cur.execute(
        "SELECT * FROM peminjaman WHERE id_peminjaman = %s FOR UPDATE",
        (id_peminjaman,),
    )
    locked = cur.fetchone()
    if not locked or locked["status_pinjam"] == "Selesai":
        raise ValueError("Transaksi sudah selesai atau tidak valid.")

    cur.execute(
        """
        UPDATE peminjaman
        SET waktu_kembali = %s,
            kondisi_kembali = %s,
            status_pinjam = 'Selesai',
            dikonfirmasi_oleh = %s
        WHERE id_peminjaman = %s
        """,
        (waktu_kembali, kondisi, admin_id, id_peminjaman),
    )

    cur.execute(
        "SELECT id_aset, jumlah FROM detail_peminjaman WHERE id_peminjaman = %s",
        (id_peminjaman,),
    )
    details = cur.fetchall()

    for item in details:
        if kondisi == "Baik":
            cur.execute(
                """
                UPDATE ruang_fasilitas
                SET stok_tersedia = stok_tersedia + %s, status = 'Tersedia'
                WHERE id_aset = %s
                """,
                (item["jumlah"], item["id_aset"]),
            )
        else:
            cur.execute(
                """
                UPDATE ruang_fasilitas
                SET status = 'Rusak/Maintenance'
                WHERE id_aset = %s
                """,
                (item["id_aset"],),
            )
