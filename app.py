import os
from datetime import datetime, timedelta, timezone
from functools import wraps


from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

import query
from db import get_connection

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
WIB = timezone(timedelta(hours=7))


def now_wib() -> datetime:
    return datetime.now(WIB).replace(tzinfo=None)


def begin_tx(conn, cur):
    if conn.in_transaction:
        conn.rollback()
    cur.execute("START TRANSACTION")

def verify_password(stored_password: str, plain_password: str) -> bool:
    if not stored_password:
        return False
    return stored_password.strip() == plain_password


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("role") != "Admin":
            flash("Akses khusus Admin.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)

    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        identitas = request.form.get("identitas", "").strip()
        password = request.form.get("password", "")

        conn = get_connection()
        cur = conn.cursor(dictionary=True)
        try:
            user = query.find_user_by_identity(cur, identitas)
        finally:
            cur.close()
            conn.close()

        if user and verify_password(user["password"], password):
            session.clear()
            session["user_id"] = user["id_user"]
            session["nama"] = user["nama_lengkap"]
            session["role"] = user["role"]
            flash(f"Selamat datang, {user['nama_lengkap']}.", "success")
            return redirect(url_for("dashboard"))

        flash("Email/NIM atau password salah.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah logout.", "info")
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    status_filter = request.args.get("status", "").strip()

    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        aset_list = query.list_aset(cur)
        peminjaman_list = query.list_peminjaman(
            cur,
            role=session.get("role", "User"),
            user_id=session["user_id"],
            status_filter=status_filter,
        )
    finally:
        cur.close()
        conn.close()

    return render_template(
        "dashboard.html",
        aset_list=aset_list,
        peminjaman_list=peminjaman_list,
        status_filter=status_filter,
    )


@app.route("/pinjam", methods=["GET", "POST"])
@login_required
def pinjam_baru():
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        if request.method == "POST":
            keperluan = request.form.get("keperluan", "").strip()
            aset_ids = request.form.getlist("id_aset[]")
            jumlahs = request.form.getlist("jumlah[]")

            aggregated = {}
            for aid, jml in zip(aset_ids, jumlahs):
                if not aid:
                    continue
                try:
                    id_aset = int(aid)
                    qty = int(jml or 0)
                except ValueError:
                    continue
                if qty > 0:
                    aggregated[id_aset] = aggregated.get(id_aset, 0) + qty

            if not keperluan or not aggregated:
                flash(
                    "Isi keperluan dan pilih minimal satu ruang/fasilitas dengan jumlah > 0.",
                    "error",
                )
                return redirect(url_for("pinjam_baru"))

            try:
                begin_tx(conn, cur)
                query.create_peminjaman_tx(
                    cur,
                    user_id=session["user_id"],
                    keperluan=keperluan,
                    waktu_pinjam=now_wib(),
                    aggregated=aggregated,
                )
                conn.commit()
                flash("Peminjaman berhasil dicatat.", "success")
                return redirect(url_for("dashboard"))
            except Exception as exc:
                conn.rollback()
                flash(f"Gagal menyimpan peminjaman: {exc}", "error")
                return redirect(url_for("pinjam_baru"))

        aset_tersedia = query.list_aset_tersedia(cur)
    finally:
        cur.close()
        conn.close()

    return render_template("pinjam_form.html", aset_tersedia=aset_tersedia)


@app.route("/peminjaman/<int:id_peminjaman>/kembali", methods=["GET", "POST"])
@login_required
def isi_kembali(id_peminjaman):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        trx = query.get_peminjaman_by_id(cur, id_peminjaman)
        if not trx:
            flash("Data peminjaman tidak ditemukan.", "error")
            return redirect(url_for("dashboard"))

        if session.get("role") != "Admin" and trx["id_user"] != session["user_id"]:
            flash("Anda tidak berhak mengubah transaksi ini.", "error")
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            waktu_raw = request.form.get("waktu_kembali", "").strip()
            waktu_kembali = datetime.fromisoformat(waktu_raw) if waktu_raw else now_wib()

            begin_tx(conn, cur)
            query.submit_pengembalian(cur, id_peminjaman, waktu_kembali)
            conn.commit()
            flash("Jam pengembalian tersimpan. Menunggu konfirmasi Admin.", "success")
            return redirect(url_for("dashboard"))

        details = query.get_detail_peminjaman(cur, id_peminjaman)
    finally:
        cur.close()
        conn.close()

    return render_template(
        "kembali_form.html",
        trx=trx,
        details=details,
        sekarang=now_wib().strftime("%Y-%m-%dT%H:%M"),
    )


@app.route("/peminjaman/<int:id_peminjaman>/konfirmasi", methods=["GET", "POST"])
@login_required
@admin_required
def konfirmasi_admin(id_peminjaman):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        trx = query.get_peminjaman_by_id(cur, id_peminjaman)
        if not trx:
            flash("Data peminjaman tidak ditemukan.", "error")
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            kondisi = request.form.get("kondisi_kembali", "Baik")
            if kondisi not in {"Baik", "Rusak", "Hilang"}:
                flash("Kondisi kembali tidak valid.", "error")
                return redirect(url_for("konfirmasi_admin", id_peminjaman=id_peminjaman))

            waktu_raw = request.form.get("waktu_kembali", "").strip()
            waktu_kembali = (
                datetime.fromisoformat(waktu_raw)
                if waktu_raw
                else (trx["waktu_kembali"] or now_wib())
            )

            try:
                begin_tx(conn, cur)
                query.confirm_pengembalian_tx(
                    cur,
                    id_peminjaman=id_peminjaman,
                    waktu_kembali=waktu_kembali,
                    kondisi=kondisi,
                    admin_id=session["user_id"],
                )
                conn.commit()
                flash("Pengembalian berhasil dikonfirmasi.", "success")
                return redirect(url_for("dashboard"))
            except Exception as exc:
                conn.rollback()
                flash(f"Gagal konfirmasi: {exc}", "error")
                return redirect(url_for("konfirmasi_admin", id_peminjaman=id_peminjaman))

        details = query.get_detail_peminjaman(cur, id_peminjaman)
    finally:
        cur.close()
        conn.close()

    default_waktu = (
        trx["waktu_kembali"].strftime("%Y-%m-%dT%H:%M")
        if trx["waktu_kembali"]
        else now_wib().strftime("%Y-%m-%dT%H:%M")
    )
    return render_template(
        "konfirmasi_form.html",
        trx=trx,
        details=details,
        default_waktu=default_waktu,
    )


@app.route("/aset/baru", methods=["GET", "POST"])
@app.route("/aset/<int:id_aset>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def kelola_aset(id_aset=None):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        aset = None
        if id_aset is not None:
            aset = query.get_aset_by_id(cur, id_aset)
            if not aset:
                flash("Aset tidak ditemukan.", "error")
                return redirect(url_for("dashboard"))

        if request.method == "POST":
            nama_aset = request.form.get("nama_aset", "").strip()
            jenis = request.form.get("jenis", "Ruangan")
            lokasi = request.form.get("lokasi", "").strip()
            status = request.form.get("status", "Tersedia")
            try:
                stok_tersedia = int(request.form.get("stok_tersedia", "1"))
            except ValueError:
                flash("Stok harus berupa angka bulat.", "error")
                return redirect(request.url)

            if jenis not in {"Ruangan", "Fasilitas/Alat"}:
                jenis = "Ruangan"
            if status not in {"Tersedia", "Dipinjam", "Rusak/Maintenance"}:
                status = "Tersedia"

            if not nama_aset or stok_tersedia < 0:
                flash("Nama aset wajib diisi dan stok tidak boleh negatif.", "error")
                return redirect(request.url)

            try:
                begin_tx(conn, cur)
                if aset is None:
                    query.insert_aset(cur, nama_aset, jenis, lokasi, stok_tersedia, status)
                    flash("Aset baru ditambahkan.", "success")
                else:
                    query.update_aset(cur, id_aset, nama_aset, jenis, lokasi, stok_tersedia, status)
                    flash("Data aset diperbarui.", "success")
                conn.commit()
                return redirect(url_for("dashboard"))
            except Exception as exc:
                conn.rollback()
                flash(f"Gagal menyimpan aset: {exc}", "error")
                return redirect(request.url)
    finally:
        cur.close()
        conn.close()

    return render_template("aset_form.html", aset=aset)


if __name__ == "__main__":
    app.run(debug=True)
