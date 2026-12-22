import os, json, time, uuid, secrets, subprocess, threading, socket
from pathlib import Path
from urllib.parse import quote
from typing import Optional

import psutil
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

APP_DIR = Path("/app")
DATA_DIR = Path("/data")
SETTINGS_FILE = DATA_DIR / "settings.json"
XRAY_CONFIG = DATA_DIR / "xray.json"
STARTED_AT = time.time()
XRAY_PROC = None
XRAY_LOCK = threading.Lock()
NET_PREV = psutil.net_io_counters()
NET_PREV_AT = time.time()
NET_RATE = {"up": 0.0, "down": 0.0}

PUBLIC_HOST = (os.getenv("PUBLIC_HOST") or os.getenv("CLOADY_PRIMARY_HOST") or "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ALLOWED_TLS_HOSTS = {
    x.strip().lower()
    for x in os.getenv("ALLOWED_TLS_HOSTS", PUBLIC_HOST).split(",")
    if x.strip()
}
PUBLIC_PORT = int(os.getenv("PUBLIC_PORT", "443"))

if not ADMIN_PASSWORD:
    raise RuntimeError("Set ADMIN_PASSWORD in Cloady environment variables.")
if not PUBLIC_HOST:
    raise RuntimeError("Set PUBLIC_HOST to the public Cloady hostname or your own verified domain.")

def initial_settings():
    return {
        "uuid": os.getenv("VLESS_UUID", str(uuid.uuid4())),
        "path": os.getenv("WS_PATH", "/vless"),
        "host": PUBLIC_HOST,
        "sni": PUBLIC_HOST,
        "alpn": "http/1.1",
        "port": PUBLIC_PORT,
        "remark": "Cloady VLESS"
    }

def load_settings():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text())
        except Exception:
            pass
    s = initial_settings()
    SETTINGS_FILE.write_text(json.dumps(s, indent=2))
    return s

def validate_settings(s):
    try:
        uuid.UUID(s["uuid"])
    except Exception:
        raise ValueError("UUID غير صالح.")
    path = s["path"]
    if not isinstance(path, str) or not path.startswith("/") or any(c in path for c in " \r\n?#"):
        raise ValueError("Path لازم يبدأ بـ / ومن غير مسافات أو ? أو #.")
    for key in ("host", "sni"):
        value = str(s.get(key, "")).strip().lower()
        if not value or value not in ALLOWED_TLS_HOSTS:
            raise ValueError(f"{key.upper()} لازم يكون دومين موجود في ALLOWED_TLS_HOSTS ومصرح لك باستخدامه، وشهادة TLS تغطيه.")
    try:
        port = int(s["port"])
        if port < 1 or port > 65535:
            raise ValueError()
    except Exception:
        raise ValueError("Port غير صالح.")
    alpn = str(s.get("alpn", "http/1.1")).strip()
    if not alpn or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789,./-" for c in alpn):
        raise ValueError("قيمة ALPN غير صالحة.")
    s["port"] = port
    s["alpn"] = alpn
    return s

def make_xray_config(s):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [{
            "listen": "127.0.0.1",
            "port": 10000,
            "protocol": "vless",
            "settings": {
                "clients": [{"id": s["uuid"], "email": "dashboard-client"}],
                "decryption": "none"
            },
            "streamSettings": {
                "network": "ws",
                "security": "none",
                "wsSettings": {"path": s["path"]}
            }
        }],
        "outbounds": [{"protocol": "freedom", "tag": "direct"}]
    }

def stop_xray():
    global XRAY_PROC
    with XRAY_LOCK:
        if XRAY_PROC and XRAY_PROC.poll() is None:
            XRAY_PROC.terminate()
            try:
                XRAY_PROC.wait(timeout=5)
            except subprocess.TimeoutExpired:
                XRAY_PROC.kill()
        XRAY_PROC = None

def start_xray():
    global XRAY_PROC
    with XRAY_LOCK:
        if XRAY_PROC and XRAY_PROC.poll() is None:
            return
        XRAY_PROC = subprocess.Popen(
            ["/usr/local/bin/xray", "run", "-c", str(XRAY_CONFIG)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT
        )

def write_and_start(s):
    global XRAY_PROC
    candidate = DATA_DIR / "xray.candidate.json"
    candidate.write_text(json.dumps(make_xray_config(s), indent=2))
    check = subprocess.run(
        ["/usr/local/bin/xray", "run", "-test", "-c", str(candidate)],
        capture_output=True, text=True, timeout=15
    )
    if check.returncode != 0:
        candidate.unlink(missing_ok=True)
        raise ValueError("Xray رفض الإعدادات: " + (check.stderr or check.stdout)[-700:])
    candidate.replace(XRAY_CONFIG)
    stop_xray()
    start_xray()

security = HTTPBasic()
def require_auth(credentials: HTTPBasicCredentials = Depends(security)):
    valid_user = secrets.compare_digest(credentials.username, "admin")
    valid_pass = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (valid_user and valid_pass):
        raise HTTPException(status_code=401, detail="بيانات الدخول غير صحيحة", headers={"WWW-Authenticate": "Basic"})
    return True

app = FastAPI(title="VLESS Dashboard", docs_url=None, redoc_url=None)

@app.on_event("startup")
def startup():
    s = validate_settings(load_settings())
    SETTINGS_FILE.write_text(json.dumps(s, indent=2))
    write_and_start(s)

@app.on_event("shutdown")
def shutdown():
    stop_xray()

class Settings(BaseModel):
    uuid: str
    path: str
    host: str
    sni: str
    alpn: str = "http/1.1"
    port: int = 443
    remark: str = "Cloady VLESS"

@app.get("/admin/", response_class=HTMLResponse)
def dashboard(_=Depends(require_auth)):
    return HTMLResponse((APP_DIR / "dashboard.html").read_text())

@app.get("/api/config")
def get_config(_=Depends(require_auth)):
    s = load_settings()
    return {**s, "public_host": PUBLIC_HOST, "allowed_tls_hosts": sorted(ALLOWED_TLS_HOSTS)}

@app.post("/api/config")
def update_config(body: Settings, _=Depends(require_auth)):
    s = body.model_dump()
    try:
        s = validate_settings(s)
        write_and_start(s)
        SETTINGS_FILE.write_text(json.dumps(s, indent=2))
        return {"ok": True, "message": "تم حفظ الإعدادات وإعادة تشغيل Xray."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/api/vless")
def vless(_=Depends(require_auth)):
    s = load_settings()
    link = (
        f"vless://{s['uuid']}@{PUBLIC_HOST}:{s['port']}"
        f"?encryption=none&security=tls&type=ws"
        f"&host={quote(s['host'], safe='')}"
        f"&sni={quote(s['sni'], safe='')}"
        f"&alpn={quote(s['alpn'], safe=',')}"
        f"&path={quote(s['path'], safe='')}"
        f"#{quote(s.get('remark', 'Cloady VLESS'))}"
    )
    return {"link": link}

@app.get("/api/metrics")
def metrics(_=Depends(require_auth)):
    global NET_PREV, NET_PREV_AT, NET_RATE
    now = time.time()
    current = psutil.net_io_counters()
    elapsed = max(now - NET_PREV_AT, 0.25)
    NET_RATE = {
        "up": max(0, (current.bytes_sent - NET_PREV.bytes_sent) * 8 / elapsed / 1_000_000),
        "down": max(0, (current.bytes_recv - NET_PREV.bytes_recv) * 8 / elapsed / 1_000_000)
    }
    NET_PREV, NET_PREV_AT = current, now
    try:
        mem = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.15)
    except Exception:
        mem, cpu = None, 0
    running = bool(XRAY_PROC and XRAY_PROC.poll() is None)
    latency = None
    try:
        start = time.perf_counter()
        with socket.create_connection(("1.1.1.1", 443), timeout=2):
            latency = round((time.perf_counter() - start) * 1000, 1)
    except Exception:
        pass
    return {
        "xray": "running" if running else "stopped",
        "uptime_seconds": int(now - STARTED_AT),
        "cpu_percent": cpu,
        "memory_percent": mem.percent if mem else None,
        "memory_used_mb": round(mem.used / 1024 / 1024) if mem else None,
        "memory_total_mb": round(mem.total / 1024 / 1024) if mem else None,
        "upload_mbps": round(NET_RATE["up"], 3),
        "download_mbps": round(NET_RATE["down"], 3),
        "egress_latency_ms": latency
    }

@app.post("/api/restart")
def restart(_=Depends(require_auth)):
    stop_xray()
    start_xray()
    return {"ok": True}
