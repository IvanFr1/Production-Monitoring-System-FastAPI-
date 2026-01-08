import os
from Production_monitoring.utils.permissions import require_roles
from fastapi import Request, Depends, Form, APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from Production_monitoring.database import get_db
from Production_monitoring.models.imm import IMM
from Production_monitoring.models.loader import Loader
from fastapi.templating import Jinja2Templates

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
router = APIRouter()


# -------------------------------
# Список Загрузчиков
# -------------------------------
@router.get("/loaders/")
@require_roles("shift_leader", "admin", "developer")
async def loaders_list(request: Request, db: AsyncSession = Depends(get_db)):
    query = select(Loader)

    # Фильтры
    name = request.query_params.get("name")
    type_loader = request.query_params.get("type_loader")
    additive = request.query_params.get("additive")
    color = request.query_params.get('color')
    color_percent = request.query_params.get("color_percent")
    additive_percent = request.query_params.get("additive_percent")

    if name:
        query = query.where(Loader.name.ilike(f"%{name}%"))
    if type_loader:
        query = query.where(Loader.type_loader == type_loader)
    if additive:
        query = query.where(Loader.additive == str(additive))
    if color:
        query = query.where(Loader.color == str(color))
    if additive_percent:
        query = query.where(Loader.color_percent == int(additive_percent))    
    if color_percent:
        query = query.where(Loader.color_percent == int(color_percent))

    query = query.order_by(Loader.id.asc())
    result = await db.execute(query)
    loaders = result.scalars().all()

    # Уникальные значения для фильтров
    type_result = await db.execute(select(Loader.type_loader).distinct().order_by(Loader.type_loader))
    type_options = [t[0] for t in type_result.all()]

    additive_result = await db.execute(select(Loader.additive).distinct().order_by(Loader.additive))
    additive_options = [y[0] for y in additive_result.all()]

    color_result = await db.execute(select(Loader.color).distinct().order_by(Loader.color))
    color_options = [x[0] for x in color_result.all()]

    # Статистика
    total_count = (await db.execute(select(func.count(Loader.id)))).scalar_one()
    type_stats = (await db.execute(select(Loader.type_loader, func.count(Loader.id)).group_by(Loader.type_loader))).all()
    additive_stats = (await db.execute(
        select(Loader.additive, func.count(Loader.id)).group_by(Loader.additive).order_by(Loader.additive)
    )).all()
    color_stats = (await db.execute(
        select(Loader.color, func.count(Loader.id)).group_by(Loader.color).order_by(Loader.color)
    )).all()

    return templates.TemplateResponse(
        "loader/list.html",
        {
            "request": request,
            "loaders": loaders,
            "type_options": type_options,
            "additive_options": additive_options,
            "color_options": color_options,
            "total_count": total_count,
            "type_stats": type_stats,
            "additive_stats": additive_stats,
            "color_stats": color_stats,
        },
    )


# -------------------------------
# Создание Загрузчика
# -------------------------------
@router.get("/loaders/create/")
@require_roles("admin", "developer")
async def loader_create_form(request: Request):
    return templates.TemplateResponse("loader/create.html", {"request": request})


@router.post("/loaders/create/")
@require_roles("admin", "developer")
async def imm_create(
    request: Request,
    name: str = Form(...),
    type_loader: str = Form(...),
    additive: str = Form(...),
    color: str = Form(...),
    additive_percent: int = Form(...),
    color_percent: int = Form(...),
    db: AsyncSession = Depends(get_db)
):
    new_loader = Loader(
        name=name,
        type_loader=type_loader,
        additive=additive,
        color=color,
        additive_percent=additive_percent,
        color_percent=color_percent,
    )
    db.add(new_loader)
    try:
        await db.commit()
        await db.refresh(new_loader)
        return RedirectResponse("/loaders/", status_code=303)
    except IntegrityError:
        await db.rollback()
        return templates.TemplateResponse(
            "loader/create.html",
            {
                "request": request,
                "error_message": "Загрузчик с таким номером уже существует. Укажите другой номер.",
                "name": name,
                "type_loader": type_loader,
                "additive": additive,
                "color": color,
                "additive_percent": additive_percent,
                "color_percent": color_percent,
            }
        )


# -------------------------------
# Редактирование Загрузчика
# -------------------------------
@router.get("/loaders/{id}/update/")
@require_roles("admin", "developer")
async def loader_update_form(id: int, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Loader).where(Loader.id == id))
    loader = result.scalar_one_or_none()
    if not loader:
        raise HTTPException(status_code=404, detail="Загрузчик не найден")
    return templates.TemplateResponse("loader/update.html", {"request": request, "loader": loader})


@router.post("/loaders/{id}/update/")
@require_roles("admin", "developer")
async def imm_update(
    id: int,
    request: Request,
    name: str = Form(...),
    type_loader: str = Form(...),
    additive: str = Form(...),
    color: str = Form(...),
    additive_percent: int = Form(...),
    color_percent: int = Form(...),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Loader).where(Loader.id == id))
    loader = result.scalar_one_or_none()
    if not loader:
        raise HTTPException(status_code=404, detail="Загрузчик не найден")

    loader.name = name  # type: ignore
    loader.type_loader = type_loader  # type: ignore
    loader.additive = additive  # type: ignore
    loader.color = color  # type: ignore
    loader.additive_percent = additive_percent  # type: ignore
    loader.color_percent = color_percent  # type: ignore

    try:
        await db.commit()
        return RedirectResponse("/loaders/", status_code=303)
    except IntegrityError:
        await db.rollback()
        return templates.TemplateResponse(
            "loader/update.html",
            {"request": request, "loader": loader, "error_message": "Загрузчик с таким номером уже существует. Укажите другой номер."}
        )


# -------------------------------
# Удаление Загрузчика
# -------------------------------
@router.get("/loaders/{id}/delete/")
@require_roles("admin", "developer")
async def loaders_delete_form(id: int, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Loader).where(Loader.id == id))
    loader = result.scalar_one_or_none()
    if not loader:
        raise HTTPException(status_code=404, detail="Загрузчик не найден")

    return templates.TemplateResponse("loaders/delete.html", {"request": request, "loader": loader})


@router.post("/loaders/{id}/delete/")
@require_roles("admin", "developer")
async def loader_delete(
    id: int,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Loader).where(Loader.id == id))
    loader = result.scalar_one_or_none()
    if not loader:
        raise HTTPException(status_code=404, detail="Загрузчик не найден")

    await db.delete(loader)
    await db.commit()

    return RedirectResponse("/loaders/", status_code=303)
