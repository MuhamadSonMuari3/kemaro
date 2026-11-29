import sqlite3
import os
import shutil
import tempfile
from turso_client import TursoConnection

# Turso Cloud Database Credentials (bisa dari ENV atau default yang telah diset)
TURSO_URL = os.environ.get('TURSO_DATABASE_URL', 'libsql://kemaro-db-muhamadsonmuari3.aws-ap-southeast-1.turso.io')
TURSO_AUTH_TOKEN = os.environ.get('TURSO_AUTH_TOKEN', 'eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoicnciLCJpYXQiOjE3OTU5NTI3NDUsImlkIjoiMDFhMjI3MWYtNWEwMS03MzQ3LWExNWMtN2Q5MTM3ZjUzODkyIiwia2lkIjoiYm81T3lGRHBLaHdCRjBXblVOdXlDZ2pKbXlBTlZNSW1YYXkyMVNBa3FXNCIsInJpZCI6IjdjY2RkMjA0LTYyNzItNGY5Ni1iNWRkLTM1ZmNlZDRmN2VlMiJ9.WgM0qUW6Wdp2ws6tc26blHEL_ja8WXPRFtb69Ep0SNDvVBLYDyJAcUMztuRRekiodnsEm-NkfK04uao7yxlnAw')

BASE_DIR = os.path.dirname(__file__)
SRC_DB = os.path.join(BASE_DIR, 'sim_aset.db')

if os.environ.get('VERCEL') and not TURSO_URL:
    DATABASE_PATH = os.path.join(tempfile.gettempdir(), 'sim_aset.db')
    if not os.path.exists(DATABASE_PATH) and os.path.exists(SRC_DB):
        try:
            shutil.copy2(SRC_DB, DATABASE_PATH)
        except Exception as e:
            print(f"Warning copying DB to tempdir: {e}")
else:
    DATABASE_PATH = SRC_DB

def get_db():
    if TURSO_URL and TURSO_AUTH_TOKEN:
        try:
            return TursoConnection(TURSO_URL, TURSO_AUTH_TOKEN)
        except Exception as e:
            print(f"Turso connection error, fallback to local sqlite: {e}")
            
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    # 1. Tabel Master Gedung
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS buildings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        description TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 2. Tabel Master Lantai
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS floors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        building_id INTEGER,
        floor_name TEXT NOT NULL,
        floor_level INTEGER DEFAULT 1,
        FOREIGN KEY (building_id) REFERENCES buildings(id) ON DELETE CASCADE
    )
    ''')

    # 3. Tabel Master Pengguna Ruangan / Pegawai (PIC)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS room_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nip TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        department TEXT,
        position TEXT,
        email TEXT,
        phone TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 4. Tabel Ruangan (Lokasi DBR)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        building TEXT,
        floor TEXT,
        building_id INTEGER,
        floor_id INTEGER,
        pic_id INTEGER,
        pic_name TEXT,
        pic_nip TEXT,
        description TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (building_id) REFERENCES buildings(id) ON DELETE SET NULL,
        FOREIGN KEY (floor_id) REFERENCES floors(id) ON DELETE SET NULL,
        FOREIGN KEY (pic_id) REFERENCES room_users(id) ON DELETE SET NULL
    )
    ''')

    # 5. Tabel Kategori & Klasifikasi Barang
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        description TEXT
    )
    ''')

    # 6. Tabel Aset / Barang (Katalog Aset & Nonaset)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS assets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_code TEXT UNIQUE NOT NULL,
        sap_no TEXT,                         -- Referensi nomor SAP BMN
        is_asset INTEGER DEFAULT 1,          -- 1: Aset (Kapitalisasi/SAP), 0: Nonaset (Habis Pakai/ATK)
        nup INTEGER DEFAULT 1,               -- Nomor Urut Pendaftaran
        name TEXT NOT NULL,
        category_id INTEGER,
        room_id INTEGER,
        cost_center TEXT,
        brand TEXT,
        model TEXT,
        serial_number TEXT,
        acquisition_year INTEGER,
        acquisition_cost REAL DEFAULT 0,
        quantity INTEGER DEFAULT 1,
        unit TEXT DEFAULT 'SA',
        condition TEXT DEFAULT 'Baik',       -- Baik, Rusak Ringan, Rusak Berat
        status TEXT DEFAULT 'Digunakan',     -- Digunakan, Disimpan, Perbaikan, Dihapuskan
        penguasaan TEXT DEFAULT 'KOPG',
        notes TEXT,
        photo_filename TEXT,
        qr_code_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL,
        FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE SET NULL
    )
    ''')

    # 7. Tabel Galeri Foto Barang (Multiple Photos per Asset)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS asset_photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        caption TEXT,
        is_primary INTEGER DEFAULT 0,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (asset_id) REFERENCES assets(id) ON DELETE CASCADE
    )
    ''')

    # 8. Tabel Riwayat Mutasi & Perubahan (Audit Trail)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS asset_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        from_room_id INTEGER,
        to_room_id INTEGER,
        previous_condition TEXT,
        new_condition TEXT,
        action_type TEXT NOT NULL, -- Mutasi Lokasi, Audit/Opname, Perawatan, Pendaftaran, Perubahan Spek
        notes TEXT,
        recorded_by TEXT DEFAULT 'Petugas Inventaris',
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (asset_id) REFERENCES assets(id) ON DELETE CASCADE
    )
    ''')

    # 9. Tabel Pengguna Sistem & Hak Akses (Peran)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        fullname TEXT NOT NULL,
        nip TEXT,
        role TEXT NOT NULL DEFAULT 'pic_ruangan', -- super_admin, pic_ruangan, auditor, pimpinan
        is_active INTEGER DEFAULT 1,
        last_login TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Seed data user adminlog@kopg.go.id (Super Admin Utama)
    import hashlib
    adminlog_pwd = hashlib.sha256('logistik123'.encode('utf-8')).hexdigest()
    cursor.execute("SELECT COUNT(*) FROM users WHERE username = 'adminlog@kopg.go.id'")
    if cursor.fetchone()[0] == 0:
        cursor.execute('''
        INSERT INTO users (username, password_hash, fullname, nip, role, is_active)
        VALUES (?, ?, ?, ?, ?, ?)
        ''', ('adminlog@kopg.go.id', adminlog_pwd, 'Admin Logistik KOPG', '199501012022011001', 'super_admin', 1))
    else:
        cursor.execute("UPDATE users SET password_hash = ?, is_active = 1, role = 'super_admin' WHERE username = 'adminlog@kopg.go.id'", (adminlog_pwd,))

    # Seed data user atul (cadangan/opsional)
    cursor.execute("SELECT COUNT(*) FROM users WHERE username = 'atul'")
    if cursor.fetchone()[0] == 0:
        pwd_hash = hashlib.sha256('atul123'.encode('utf-8')).hexdigest()
        cursor.execute('''
        INSERT INTO users (username, password_hash, fullname, nip, role, is_active)
        VALUES (?, ?, ?, ?, ?, ?)
        ''', ('atul', pwd_hash, 'Administrator KEMARO', '199501012022011001', 'super_admin', 1))
    else:
        pwd_hash = hashlib.sha256('atul123'.encode('utf-8')).hexdigest()
        cursor.execute("UPDATE users SET password_hash = ? WHERE username = 'atul'", (pwd_hash,))

    conn.commit()
    conn.close()

if __name__ == '__main__':
    init_db()
    print("Database sim_aset.db initialized successfully.")
