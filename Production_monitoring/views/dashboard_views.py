import os
import asyncio
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import selectinload
import httpx

from Production_monitoring.models.imm import IMM
from Production_monitoring.database import async_session_maker
from Production_monitoring.utils.permissions import require_roles

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter()
connected_clients: list[WebSocket] = []

last_counters = {}
last_cycle_duration = {}
last_cycle_at = {}
dashboard_state: dict[int | str, dict] = {}

WORK_TIMEOUT = timedelta(minutes=1)

# ---------- ОПРОС ТПА ----------
async def poll_tpa(ip: str, port: int):
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"http://{ip}/sec/?pt={port}")
        m = re.search(rf"P{port}/(ON|OFF)/(\d+)", resp.text)
        return (m.group(1), int(m.group(2))) if m else None
    except Exception:
        return None

# ---------- ОПРОС ЗАГРУЗЧИКА ----------
async def poll_loader(ip: str, port: int):
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"http://{ip}/sec/?pt={port}")
        m = re.search(rf"P{port}/(ON|OFF)", resp.text)
        return m.group(1) if m else None
    except Exception:
        return None

# ---------- СТАТИСТИКА ----------
def recalc_stats():
    imms = [v for k, v in dashboard_state.items() if k != "_stats"]
    total = len(imms)
    working = sum(1 for i in imms if i["working"])
    dashboard_state["_stats"] = {
        "id": "_stats",
        "total": total,
        "working": working,
        "load_percent": round((working / total * 100) if total else 0, 1),
    }

async def send_dashboard_state():
    if not connected_clients:
        return
    recalc_stats()
    payload = list(dashboard_state.values())
    for ws in connected_clients[:]:
        try:
            await ws.send_json(payload)
        except Exception:
            connected_clients.remove(ws)

# ---------- ФОНОВЫЙ ОПРОС ----------
async def poll_all_imms_forever():
    await asyncio.sleep(2)

    while True:
        async with async_session_maker() as db:
            res = await db.execute(
                select(IMM).options(
                    selectinload(IMM.loaders),
                    selectinload(IMM.mould)
                )
            )
            imms = res.scalars().all()

        now = datetime.now()

        for imm in imms:
            cycle_time = last_cycle_duration.get(imm.id)
            working = False

            if imm.mould_ip_address and imm.mould_port is not None:
                res = await poll_tpa(imm.mould_ip_address, imm.mould_port)
                if res:
                    _, counter = res
                    prev = last_counters.get(imm.id)
                    if prev is not None and counter > prev:
                        if imm.id in last_cycle_at:
                            cycle_time = (now - last_cycle_at[imm.id]).total_seconds()
                            last_cycle_duration[imm.id] = cycle_time
                        last_cycle_at[imm.id] = now
                    last_counters[imm.id] = counter

            if imm.id in last_cycle_at and now - last_cycle_at[imm.id] < WORK_TIMEOUT:
                working = True

            loaders = []
            for loader in imm.loaders:
                lw = False
                if loader.loader_ip_address and loader.loader_port:
                    state = await poll_loader(loader.loader_ip_address, loader.loader_port)
                    if state == "OFF":
                        lw = True
                loaders.append({"id": loader.id, "working": lw})

            dashboard_state[imm.id] = {
                "id": imm.id,
                "working": working,
                "cycle_time": cycle_time,
                "mould": {
                    "name": imm.mould.name if imm.mould else None,
                    "number": imm.mould.number if imm.mould else None,
                },
                "loaders": loaders,
            }

        await send_dashboard_state()
        await asyncio.sleep(0.5)

@router.on_event("startup")
async def startup():
    asyncio.create_task(poll_all_imms_forever())

@router.get("/dashboard")
@require_roles("guest", "shift_leader", "admin", "developer")
async def dashboard(request: Request):
    async with async_session_maker() as db:
        res = await db.execute(
            select(IMM)
            .options(selectinload(IMM.loaders), selectinload(IMM.mould))
            .order_by(IMM.number_imm.asc())
        )
        imms = res.scalars().all()

    return templates.TemplateResponse(
        "dashboard/dashboard.html",
        {"request": request, "imms": imms},
    )

@router.websocket("/ws/dashboard")
async def ws_dashboard(ws: WebSocket):
    await ws.accept()
    connected_clients.append(ws)

    # 🔥 КЛЮЧЕВОЕ ИСПРАВЛЕНИЕ
    await send_dashboard_state()

    try:
        while True:
            await asyncio.sleep(60)
    except WebSocketDisconnect:
        connected_clients.remove(ws)
