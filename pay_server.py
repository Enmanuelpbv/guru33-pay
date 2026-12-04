import os, time, requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from pay_db import DB, init_db, hash_pwd

app = FastAPI(title="Guru33 Pay Global")
init_db()

CACHE_TASAS = {"ts": 0, "rates": {"COP": 4250.0, "CLP": 980.0, "MXN": 20.3, "PEN": 3.75, "ARS": 1150.0, "VES": 935.0}}

def obtener_tasas():
    ahora = time.time()
    if ahora - CACHE_TASAS["ts"] < 1800:
        return CACHE_TASAS["rates"]
    try:
        r = requests.get("https://er-api.com", timeout=6)
        if r.status_code == 200:
            rates = r.json().get("rates", {})
            for mon in ["COP", "CLP", "MXN", "PEN", "ARS", "VES"]:
                if mon in rates:
                    CACHE_TASAS["rates"][mon] = round(float(rates[mon]), 2)
            CACHE_TASAS["ts"] = ahora
    except Exception:
        pass
    return CACHE_TASAS["rates"]

class PagoReq(BaseModel):
    cliente: str
    pais: str
    concepto: str
    monto_usd: float
    monto_local: str
    metodo: str
    referencia: str

class AdminLoginReq(BaseModel):
    password: str

class ConfigReq(BaseModel):
    password: str
    binance_pay_id: str
    wallet_usdt_polygon: str
    enlace_rampa: str
    whatsapp: str

class EstadoReq(BaseModel):
    password: str
    cobro_id: int
    estado: str

@app.get("/", response_class=HTMLResponse)
def home():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pay.html")
    return open(p, encoding="utf-8").read()

@app.api_route("/api/info", methods=["GET", "HEAD"])
def info():
    db = DB()
    db.execute("SELECT clave, valor FROM config WHERE clave != 'admin_pass'")
    cfg = {r["clave"]: r["valor"] for r in db.fetchall()}
    db.close()
    return {"config": cfg, "tasas": obtener_tasas()}

@app.post("/api/reportar")
def reportar_pago(req: PagoReq):
    if req.monto_usd < 1 or not req.cliente.strip():
        raise HTTPException(400, "Completa tu nombre y un monto válido")
    db = DB()
    db.execute(
        "INSERT INTO cobros (cliente, pais, concepto, monto_usd, monto_local, metodo, referencia) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (req.cliente.strip(), req.pais, req.concepto.strip(), req.monto_usd, req.monto_local, req.metodo, req.referencia.strip())
    )
    db.commit()
    db.execute("SELECT MAX(id) AS id FROM cobros")
    cid = db.fetchone()["id"]
    db.close()
    return {"ok": True, "id": cid}

@app.post("/api/admin/datos")
def admin_datos(req: AdminLoginReq):
    db = DB()
    db.execute("SELECT valor FROM config WHERE clave = 'admin_pass'")
    if db.fetchone()["valor"] != hash_pwd(req.password.strip()):
        db.close()
        raise HTTPException(401, "Clave incorrecta")
    db.execute("SELECT * FROM cobros ORDER BY id DESC LIMIT 40")
    cobros = db.fetchall()
    db.execute("SELECT COALESCE(SUM(monto_usd), 0) AS total FROM cobros WHERE estado = 'VERIFICADO'")
    total = float(db.fetchone()["total"] or 0)
    db.close()
    return {"cobros": cobros, "total_usd": total}

@app.post("/api/admin/config")
def admin_config(req: ConfigReq):
    db = DB()
    db.execute("SELECT valor FROM config WHERE clave = 'admin_pass'")
    if db.fetchone()["valor"] != hash_pwd(req.password.strip()):
        db.close()
        raise HTTPException(401, "Clave incorrecta")
    for k, v in [
        ("binance_pay_id", req.binance_pay_id.strip()),
        ("wallet_usdt_polygon", req.wallet_usdt_polygon.strip()),
        ("enlace_rampa", req.enlace_rampa.strip()),
        ("whatsapp", "".join(c for c in req.whatsapp if c.isdigit()))
    ]:
        db.execute("UPDATE config SET valor = ? WHERE clave = ?", (v, k))
    db.commit()
    db.close()
    return {"ok": True}

@app.post("/api/admin/estado")
def cambiar_estado(req: EstadoReq):
    db = DB()
    db.execute("SELECT valor FROM config WHERE clave = 'admin_pass'")
    if db.fetchone()["valor"] != hash_pwd(req.password.strip()):
        db.close()
        raise HTTPException(401, "Clave incorrecta")
    db.execute("UPDATE cobros SET estado = ? WHERE id = ?", (req.estado, req.cobro_id))
    db.commit()
    db.close()
    return {"ok": True}
