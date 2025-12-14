import os
from fastapi import Request, Depends, Form, APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from Production_monitoring.utils.permissions import require_roles
from Production_monitoring.database import get_db
from Production_monitoring.models.imm import IMM
from Production_monitoring.models.mould import Mould
from Production_monitoring.models.loader import Loader
from fastapi.templating import Jinja2Templates

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
router = APIRouter()


@router.get("/dashboard")
@require_roles("guest", "shift_leader", "admin", "developer")
async def production_dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    # Загружаем ТПА с прессформами и загрузчиками
    result = await db.execute(
        select(IMM)
        .options(
            selectinload(IMM.mould),
            selectinload(IMM.loaders)
        )
        .order_by(IMM.number_imm.asc())
    )

    imms = result.scalars().all()

    return templates.TemplateResponse("dashboard/dashboard.html", {
        "request": request,
        "imms": imms,
    })


# API endpoint для динамического статуса оборудования
@router.get("/api/equipment/status")
@require_roles("guest", "shift_leader", "admin", "developer")
async def equipment_status(db: AsyncSession = Depends(get_db)):
    
    # Получаем ТПА
    result_imms = await db.execute(select(IMM))
    imms = result_imms.scalars().all()

    # Получаем загрузчики
    result_loaders = await db.execute(select(Loader))
    loaders = result_loaders.scalars().all()

    return {
        "imms": [
            {"id": imm.id, "status": imm.status_signal}  # ТЫ уже хранишь статус в модели
            for imm in imms
        ],
        "loaders": [
            {"id": loader.id, "status": loader.status_signal}
            for loader in loaders
        ]
    }
