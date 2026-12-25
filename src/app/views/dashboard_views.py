import asyncio
import os
import re
import time
from contextlib import suppress

import httpx
from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.database import async_session_maker
from app.models.imm import IMM
from app.utils.permissions import require_roles

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter()

dashboard_state: dict[int | str, dict] = {}

settings = get_settings()

# ---------- ОПРОС ТПА ----------
async def poll_tpa(
    client: httpx.AsyncClient,
    ip: str,
    port: int,
) -> tuple[str, int] | None:
    try:
        response = await client.get(
            f"http://{ip}/sec/",
            params={"pt": port},
        )

        response.raise_for_status()

        match = re.search(
            rf"P{port}/(ON|OFF)/(\d+)",
            response.text,
        )

        if match is None:
            return None

        state = match.group(1)
        counter = int(match.group(2))

        return state, counter

    except httpx.HTTPError:
        return None


# ---------- ОПРОС ЗАГРУЗЧИКА ----------
async def poll_loader(
    client: httpx.AsyncClient,
    ip: str,
    port: int,
) -> str | None:
    try:
        response = await client.get(
            f"http://{ip}/sec/",
            params={"pt": port},
        )

        response.raise_for_status()

        match = re.search(
            rf"P{port}/(ON|OFF)",
            response.text,
        )

        if match is None:
            return None

        return match.group(1)

    except httpx.HTTPError:
        return None


# ---------- РАСЧЁТ ВРЕМЕНИ ЦИКЛА ----------
def calculate_cycle_time(
    previous_counter: int,
    current_counter: int,
    previous_time: float,
    current_time: float,
) -> float | None:
    counter_delta = current_counter - previous_counter
    elapsed_time = current_time - previous_time

    if counter_delta <= 0:
        return None

    if elapsed_time <= 0:
        return None

    if elapsed_time >= settings.work_timeout:
        return None

    return elapsed_time / counter_delta


# ---------- МОНИТОРИНГ ОДНОГО ТПА ----------
async def monitor_imm(
    client: httpx.AsyncClient,
    imm_id: int,
    ip: str,
    port: int,
) -> None:
    previous_counter: int | None = None
    previous_time: float | None = None
    cycle_time: float | None = None

    while True:
        result = await poll_tpa(client, ip, port)
        now = time.monotonic()

        if result is not None:
            _, current_counter = result

            if previous_counter is not None:
                if current_counter > previous_counter:

                    if previous_time is not None:
                        cycle_time = calculate_cycle_time(
                            previous_counter=previous_counter,
                            current_counter=current_counter,
                            previous_time=previous_time,
                            current_time=now,
                        )

                    previous_time = now

                elif current_counter < previous_counter:
                    previous_time = None
                    cycle_time = None

            previous_counter = current_counter

        working = (
            previous_time is not None
            and now - previous_time < settings.work_timeout
        )

        if not working:
            cycle_time = None
            previous_time = None

        if imm_id in dashboard_state:
            dashboard_state[imm_id]["working"] = working
            dashboard_state[imm_id]["cycle_time"] = cycle_time

        await asyncio.sleep(settings.tpa_poll_interval)


# ---------- ПОЛУЧЕНИЕ КОНФИГУРАЦИИ ТПА ----------
async def load_imms() -> list[IMM]:
    async with async_session_maker() as db:
        result = await db.execute(
            select(IMM).options(
                selectinload(IMM.mould)
            )
        )

        return list(result.scalars().all())
    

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


# ---------- МЕНЕДЖЕР МОНИТОРИНГА ТПА ----------
async def poll_all_imms_forever() -> None:
    tasks: dict[int, asyncio.Task[None]] = {}
    configs: dict[int, tuple[str, int]] = {}

    async with httpx.AsyncClient(
        timeout=settings.http_timeout,
    ) as client:

        try:
            while True:
                imms = await load_imms()

                active_ids = {
                    imm.id for imm in imms
                }

                # Останавливаем мониторинг удалённых ТПА
                for imm_id in set(dashboard_state) - active_ids - {"_stats"}:
                    task = tasks.pop(imm_id, None)

                    if task is not None:
                        task.cancel()

                        with suppress(asyncio.CancelledError):
                            await task

                    configs.pop(imm_id, None)
                    dashboard_state.pop(imm_id, None)

                for imm in imms:
                    imm_id = imm.id
                    ip = imm.mould_ip_address
                    port = imm.mould_port

                    # Создаём карточку нового ТПА
                    if imm_id not in dashboard_state:
                        dashboard_state[imm_id] = {
                            "id": imm_id,
                            "working": False,
                            "cycle_time": None,
                            "loaders": [],
                        }

                    # Обновляем информацию о пресс-форме
                    dashboard_state[imm_id]["mould"] = {
                        "name": imm.mould.name if imm.mould else None,
                        "number": imm.mould.number if imm.mould else None,
                    }

                    # Проверяем параметры подключения
                    new_config = (
                        (ip, port)
                        if ip and port is not None
                        else None
                    )

                    # Останавливаем задачу при изменении настроек
                    if imm_id in tasks and configs[imm_id] != new_config:
                        task = tasks.pop(imm_id)
                        task.cancel()

                        with suppress(asyncio.CancelledError):
                            await task

                        configs.pop(imm_id, None)

                        dashboard_state[imm_id]["working"] = False
                        dashboard_state[imm_id]["cycle_time"] = None

                    if new_config is None:
                        continue

                    # Запускаем мониторинг нового ТПА
                    if imm_id not in tasks:
                        tasks[imm_id] = asyncio.create_task(
                            monitor_imm(
                                client=client,
                                imm_id=imm_id,
                                ip=new_config[0],
                                port=new_config[1],
                            ),
                            name=f"monitor_imm_{imm_id}",
                        )

                        configs[imm_id] = new_config

                await asyncio.sleep(settings.config_refresh_interval)

        finally:
            for task in tasks.values():
                task.cancel()

            await asyncio.gather(
                *tasks.values(),
                return_exceptions=True,
            )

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

# ---------- WEBSOCKET DASHBOARD ----------
@router.websocket("/ws/dashboard")
async def ws_dashboard(ws: WebSocket) -> None:
    await ws.accept()

    try:
        while True:
            recalc_stats()

            payload = list(dashboard_state.values())

            await ws.send_json(payload)

            await asyncio.sleep(settings.dashboard_update_interval)

    except (WebSocketDisconnect, OSError):
        return
    