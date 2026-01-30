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

# ============================================================
# ===== ШАБЛОНЫ =====
# ============================================================
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter()
connected_clients: list[WebSocket] = []

# ============================================================
# ===== СОСТОЯНИЕ =====
# ============================================================
last_counters: dict[int, int] = {}
last_cycle_duration: dict[int, float] = {}
last_cycle_at: dict[int, datetime] = {}   # ← КЛЮЧЕВОЕ

dashboard_state: dict[int, dict] = {}

WORK_TIMEOUT = timedelta(minutes=1)

# ============================================================
# ===== ОПРОС ТПА =====
# ============================================================
async def poll_tpa(ip: str, port: int):
    url = f"http://{ip}/sec/?pt={port}"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(url)

        match = re.search(rf"P{port}/(ON|OFF)/(\d+)", resp.text)
        if not match:
            return None

        state = match.group(1)
        counter = int(match.group(2))
        return state, counter

    except Exception:
        return None

# ============================================================
# ===== ОПРОС ЗАГРУЗЧИКА =====
# ============================================================
async def poll_loader(ip: str, port: int):
    url = f"http://{ip}/sec/?pt={port}"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(url)

        match = re.search(rf"P{port}/(ON|OFF)", resp.text)
        if not match:
            return None

        return match.group(1)

    except Exception:
        return None

# ============================================================
# ===== ФОНОВЫЙ ОПРОС =====
# ============================================================
async def poll_all_imms_forever():
    await asyncio.sleep(2)

    while True:
        async with async_session_maker() as db:
            result = await db.execute(
                select(IMM).options(
                    selectinload(IMM.loaders),
                    selectinload(IMM.mould)
                )
            )
            imms = result.scalars().all()

        now = datetime.now()

        for imm in imms:
            cycle_time = last_cycle_duration.get(imm.id)
            working = False

            # ------------------------------------------------
            # ТПА
            # ------------------------------------------------
            if imm.mould_ip_address and imm.mould_port is not None:
                res = await poll_tpa(imm.mould_ip_address, imm.mould_port)

                if res:
                    _, counter = res
                    prev_counter = last_counters.get(imm.id)

                    # новый цикл
                    if prev_counter is not None and counter > prev_counter:
                        prev_cycle_at = last_cycle_at.get(imm.id)
                        if prev_cycle_at:
                            cycle_time = (now - prev_cycle_at).total_seconds()
                            last_cycle_duration[imm.id] = cycle_time

                        last_cycle_at[imm.id] = now

                    last_counters[imm.id] = counter

            # ------------------------------------------------
            # СОСТОЯНИЕ РАБОТЫ ТПА
            # ------------------------------------------------
            last_cycle = last_cycle_at.get(imm.id)
            if last_cycle and (now - last_cycle) < WORK_TIMEOUT:
                working = True

            # ------------------------------------------------
            # ЗАГРУЗЧИКИ
            # ------------------------------------------------
            loaders_state = []

            for loader in imm.loaders:
                loader_working = False

                if loader.loader_ip_address and loader.loader_port is not None:
                    state = await poll_loader(
                        loader.loader_ip_address,
                        loader.loader_port
                    )
                    # OFF = работает (по твоей логике)
                    if state == "OFF":
                        loader_working = True

                loaders_state.append({
                    "id": loader.id,
                    "working": loader_working
                })

            # ------------------------------------------------
            # WS STATE
            # ------------------------------------------------
            dashboard_state[imm.id] = {
                "id": imm.id,
                "working": working,
                "cycle_time": cycle_time,
                "mould": {
                    "name": imm.mould.name if imm.mould else None,
                    "number": imm.mould.number if imm.mould else None
                },
                "loaders": loaders_state
            }

        await send_dashboard_state()
        await asyncio.sleep(0.2)

# ============================================================
# ===== WS SEND =====
# ============================================================
async def send_dashboard_state():
    if not connected_clients:
        return

    payload = list(dashboard_state.values())
    for ws in connected_clients[:]:
        try:
            await ws.send_json(payload)
        except Exception:
            connected_clients.remove(ws)

# ============================================================
# ===== STARTUP =====
# ============================================================
@router.on_event("startup")
async def startup():
    asyncio.create_task(poll_all_imms_forever())

# ============================================================
# ===== DASHBOARD =====
# ============================================================
@router.get("/dashboard")
@require_roles("guest", "shift_leader", "admin", "developer")
async def dashboard(request: Request):
    async with async_session_maker() as db:
        result = await db.execute(
            select(IMM)
            .options(
                selectinload(IMM.loaders),
                selectinload(IMM.mould)
            )
            .order_by(IMM.number_imm.asc())
        )
        imms = result.scalars().all()

    # ---------------------------
    # ЗАГРУЗКА ПРОИЗВОДСТВА
    # ---------------------------
    total = len(imms)
    working = 0
    now = datetime.now()

    for imm in imms:
        last_cycle = last_cycle_at.get(imm.id)
        if last_cycle and (now - last_cycle) < WORK_TIMEOUT:
            working += 1

    load_percent = round((working / total * 100) if total else 0.0, 1)

    stats = {
        "total": total,
        "working": working,
        "load_percent": load_percent
    }

    return templates.TemplateResponse(
        "dashboard/dashboard.html",
        {
            "request": request,
            "imms": imms,
            "stats": stats
        },
    )

# ============================================================
# ===== WEBSOCKET =====
# ============================================================
@router.websocket("/ws/dashboard")
async def ws_dashboard(ws: WebSocket):
    await ws.accept()
    connected_clients.append(ws)
    try:
        while True:
            await asyncio.sleep(60)
    except WebSocketDisconnect:
        connected_clients.remove(ws)
