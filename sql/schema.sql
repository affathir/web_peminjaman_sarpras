CREATE DATABASE IF NOT EXISTS db_peminjaman_kampus
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE db_peminjaman_kampus;

-- 1. Tabel Pengguna (Mahasiswa/Dosen/Staf & Admin Sarpras)
CREATE TABLE IF NOT EXISTS users (
  id_user INT UNSIGNED NOT NULL AUTO_INCREMENT,
  nim VARCHAR(30) NOT NULL,
  nama_lengkap VARCHAR(120) NOT NULL,
  email VARCHAR(120) NOT NULL,
  password VARCHAR(255) NOT NULL,
  no_hp VARCHAR(25) DEFAULT NULL,
  prodi_unit VARCHAR(100) DEFAULT NULL,
  role ENUM('Admin', 'User') NOT NULL DEFAULT 'User',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id_user),
  UNIQUE KEY uq_users_nim (nim),
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Tabel Katalog Ruangan & Fasilitas/Alat
CREATE TABLE IF NOT EXISTS ruang_fasilitas (
  id_aset INT UNSIGNED NOT NULL AUTO_INCREMENT,
  nama_aset VARCHAR(120) NOT NULL,
  jenis ENUM('Ruangan', 'Fasilitas/Alat') NOT NULL DEFAULT 'Ruangan',
  lokasi VARCHAR(120) DEFAULT NULL,
  stok_tersedia INT NOT NULL DEFAULT 1,
  status ENUM('Tersedia', 'Dipinjam', 'Rusak/Maintenance') NOT NULL DEFAULT 'Tersedia',
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id_aset),
  CONSTRAINT chk_stok_non_negatif CHECK (stok_tersedia >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Tabel Header Transaksi Peminjaman
CREATE TABLE IF NOT EXISTS peminjaman (
  id_peminjaman INT UNSIGNED NOT NULL AUTO_INCREMENT,
  id_user INT UNSIGNED NOT NULL,
  keperluan VARCHAR(255) NOT NULL,
  waktu_pinjam DATETIME NOT NULL,
  waktu_kembali DATETIME DEFAULT NULL,
  status_pinjam ENUM('Sedang Dipinjam', 'Menunggu Konfirmasi Kembali', 'Selesai')
    NOT NULL DEFAULT 'Sedang Dipinjam',
  kondisi_kembali ENUM('Baik', 'Rusak', 'Hilang') DEFAULT NULL,
  dikonfirmasi_oleh INT UNSIGNED DEFAULT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id_peminjaman),
  KEY idx_peminjaman_user (id_user),
  KEY idx_peminjaman_status (status_pinjam),
  KEY idx_peminjaman_konfirmasi (dikonfirmasi_oleh),
  CONSTRAINT fk_peminjaman_user
    FOREIGN KEY (id_user) REFERENCES users (id_user)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_peminjaman_konfirmasi
    FOREIGN KEY (dikonfirmasi_oleh) REFERENCES users (id_user)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. Tabel Detail Item Peminjaman (Relasi Many-to-Many)
CREATE TABLE IF NOT EXISTS detail_peminjaman (
  id_detail INT UNSIGNED NOT NULL AUTO_INCREMENT,
  id_peminjaman INT UNSIGNED NOT NULL,
  id_aset INT UNSIGNED NOT NULL,
  jumlah INT NOT NULL DEFAULT 1,
  PRIMARY KEY (id_detail),
  UNIQUE KEY uq_detail_pinjam_aset (id_peminjaman, id_aset),
  KEY idx_detail_aset (id_aset),
  CONSTRAINT chk_detail_jumlah CHECK (jumlah > 0),
  CONSTRAINT fk_detail_peminjaman
    FOREIGN KEY (id_peminjaman) REFERENCES peminjaman (id_peminjaman)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT fk_detail_aset
    FOREIGN KEY (id_aset) REFERENCES ruang_fasilitas (id_aset)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
