import os, sqlite3, hashlib

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SQLITE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pay.db")

def hash_pwd(pwd: str) -> str:
    return hashlib.sha256(("GURU33_PAY_" + pwd).encode()).hexdigest()

class DB:
    def __init__(self):
        self.is_pg = bool(DATABASE_URL)
        if self.is_pg:
            import psycopg2
            from psycopg2.extras import RealDictCursor
            self.conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        else:
            self.conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
        self.cur = self.conn.cursor()

    def execute(self, sql, params=()):
        if self.is_pg:
            sql = sql.replace("?", "%s")
        self.cur.execute(sql, params)
        return self.cur

    def fetchone(self):
        r = self.cur.fetchone()
        return dict(r) if r else None

    def fetchall(self):
        return [dict(r) for r in self.cur.fetchall()]

    def commit(self):
        self.conn.commit()

    def close(self):
        self.cur.close()
        self.conn.close()

def init_db():
    db = DB()
    pk = "SERIAL PRIMARY KEY" if db.is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    db.execute(f"""CREATE TABLE IF NOT EXISTS cobros (
        id {pk},
        cliente TEXT,
        pais TEXT,
        concepto TEXT,
        monto_usd REAL,
        monto_local TEXT,
        metodo TEXT,
        referencia TEXT,
        estado TEXT DEFAULT 'PENDIENTE',
        fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS config (
        clave TEXT PRIMARY KEY,
        valor TEXT
    )""")
    for k, v in [
        ("admin_pass", hash_pwd("Guru33*$..")),
        ("binance_pay_id", "Configura tu Binance Pay ID"),
        ("wallet_usdt_polygon", "Configura tu Wallet 0x... (Polygon/BEP20)"),
        ("enlace_rampa", "https://global.transak.com/"),
        ("whatsapp", "584227779666"),
        ("margen_pct", "3.0")
    ]:
        db.execute("SELECT clave FROM config WHERE clave = ?", (k,))
        if not db.fetchone():
            db.execute("INSERT INTO config (clave, valor) VALUES (?, ?)", (k, v))
    db.commit()
    db.close()

if __name__ == "__main__":
    init_db()
    print("Base de datos Guru33 Pay lista.")
