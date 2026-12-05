import os, time, requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from pay_db import DB, init_db, hash_pwd

app = FastAPI(title="Guru33 Pay Global")
init_db()

CACHE_TASAS = {"ts": 0, "rates": {"COP": 4250.0, "CLP": 980.0, "MXN": 20.3, "PEN": 3.75, "ARS": 1150.0, "BOB": 6.91, "DOP": 60.5, "EUR": 0.92, "BRL": 5.80, "VES": 935.0}}

def obtener_tasas():
    ahora = time.time()
    if ahora - CACHE_TASAS["ts"] < 1800:
        return CACHE_TASAS["rates"]
    try:
        r = requests.get("https://er-api.com", timeout=6)
        if r.status_code == 200:
            rates = r.json().get("rates", {})
            for mon in ["COP", "CLP", "MXN", "PEN", "ARS", "BOB", "DOP", "EUR", "BRL", "VES"]:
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
    margen_pct: str = '3.0'
    metodos_pais: str = '{}'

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
        ("whatsapp", "".join(c for c in req.whatsapp if c.isdigit())),
        ("margen_pct", str(max(0.0, float(req.margen_pct or 0)))),
        ("metodos_pais", req.metodos_pais)
    ]:
        db.execute("SELECT clave FROM config WHERE clave = ?", (k,))
        if db.fetchone(): db.execute("UPDATE config SET valor = ? WHERE clave = ?", (v, k))
        else: db.execute("INSERT INTO config (clave, valor) VALUES (?, ?)", (k, v))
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

USDT_POLYGON = "0xc2132D05D31c914a87C6611C10748AEb04B58e8F"
TOPIC_TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

def revisar_blockchain_usdt(wallet: str, cobros_pendientes: list):
    w = wallet.strip().lower()
    if not w.startswith("0x") or len(w) != 42 or not cobros_pendientes:
        return []
    topic_to = "0x000000000000000000000000" + w[2:]
    verificados = []
    try:
        rpc = "https://publicnode.com"
        r_blk = requests.post(rpc, json={"jsonrpc": "2.0", "method": "eth_blockNumber", "params": [], "id": 1}, timeout=6)
        ultimo = int(r_blk.json()["result"], 16)
        desde = hex(max(0, ultimo - 2000))
        r_logs = requests.post(rpc, json={
            "jsonrpc": "2.0", "method": "eth_getLogs",
            "params": [{"fromBlock": desde, "toBlock": "latest", "address": USDT_POLYGON, "topics": [TOPIC_TRANSFER, None, topic_to]}],
            "id": 2
        }, timeout=8)
        logs = r_logs.json().get("result") or []
        montos_red = [round(int(lg["data"], 16) / 1e6, 2) for lg in logs]
        for c in cobros_pendientes:
            esperado = round(float(c["monto_usd"]), 2)
            if any(abs(m - esperado) <= 0.35 for m in montos_red):
                verificados.append(c["id"])
    except Exception:
        pass
    return verificados

@app.get("/api/pendientes")
def pendientes():
    db = DB()
    db.execute("SELECT valor FROM config WHERE clave = 'wallet_usdt_polygon'")
    row_w = db.fetchone()
    wallet = row_w["valor"] if row_w else ""
    db.execute("SELECT * FROM cobros WHERE estado = 'PENDIENTE' ORDER BY id DESC LIMIT 15")
    pends = db.fetchall()
    auto_ok = revisar_blockchain_usdt(wallet, pends)
    for cid in auto_ok:
        db.execute("UPDATE cobros SET estado = 'VERIFICADO' WHERE id = ?", (cid,))
    if auto_ok:
        db.commit()
        db.execute("SELECT * FROM cobros WHERE estado = 'PENDIENTE' ORDER BY id DESC LIMIT 15")
        pends = db.fetchall()
    db.close()
    return {"pendientes": pends, "auto_verificados": auto_ok}
