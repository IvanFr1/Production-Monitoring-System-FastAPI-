import os
from Production_monitoring.utils.permissions import require_roles
from fastapi import Request, Depends, Form, APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from Production_monitoring.database import get_db
from Production_monitoring.models.mould import Mould
from fastapi.templating import Jinja2Templates

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
router = APIRouter()


# -------------------------------
# Список прессформ с фильтрами
# -------------------------------
@router.get("/mould/")
@require_roles("shift_leader", "admin", "developer")
async def mould_list(request: Request, db: AsyncSession = Depends(get_db)):
    stmt = select(Mould)

    name = request.query_params.get("name")
    owner = request.query_params.get("owner")
    moldmaker = request.query_params.get("moldmaker")
    manufacture_year = request.query_params.get("manufacture_year")

    if name:
        stmt = stmt.where(Mould.name.ilike(f"%{name}%"))
    if owner:
        stmt = stmt.where(Mould.owner == owner)
    if moldmaker:
        stmt = stmt.where(Mould.moldmaker == moldmaker)
    if manufacture_year:
        stmt = stmt.where(Mould.manufacture_year == int(manufacture_year))

    stmt = stmt.order_by(Mould.id.asc())
    result = await db.execute(stmt)
    molds = result.scalars().all()

    year_options = [
        row[0]
        for row in (
            await db.execute(
                select(Mould.manufacture_year)
                .distinct()
                .order_by(Mould.manufacture_year)
            )
        ).all()
    ]

    moldmaker_options = [
        row[0]
        for row in (
            await db.execute(
                select(Mould.moldmaker)
                .distinct()
                .order_by(Mould.moldmaker)
            )
        ).all()
    ]

    total_count = (await db.execute(select(func.count(Mould.id)))).scalar_one()
    owner_stats = (
        await db.execute(
            select(Mould.owner, func.count(Mould.id))
            .group_by(Mould.owner)
        )
    ).all()

    return templates.TemplateResponse(
        "mould/list.html",
        {
            "request": request,
            "molds": molds,
            "year_options": year_options,
            "moldmaker_options": moldmaker_options,
            "total_count": total_count,
            "owner_stats": owner_stats,
        },
    )


# -------------------------------
# Форма создания прессформы
# -------------------------------
@router.get("/mould/create/")
@require_roles("admin", "developer")
async def mould_create_form(request: Request):
    return templates.TemplateResponse("mould/create.html", {"request": request})


@router.post("/mould/create/")
@require_roles("admin", "developer")
async def mould_create(
    request: Request,
    name: str = Form(...),
    number: str = Form(...),
    owner: str = Form(...),
    moldmaker: str = Form(...),
    manufacture_year: int = Form(...),
    nominal_cavities: int = Form(...),
    nominal_cycle_time: float = Form(...),
    db: AsyncSession = Depends(get_db)
):
    # Предварительная проверка уникальности номера
    exists = await db.execute(
        select(Mould.id).where(Mould.number == number)
    )
    if exists.scalar_one_or_none():
        return templates.TemplateResponse(
            "mould/create.html",
            {
                "request": request,
                "error_message": "Прессформа с таким номером уже существует.",
                "name": name,
                "number": number,
                "owner": owner,
                "moldmaker": moldmaker,
                "manufacture_year": manufacture_year,
                "nominal_cavities": nominal_cavities,
                "nominal_cycle_time": nominal_cycle_time,
            }
        )

    new_mould = Mould(
        name=name,
        number=number,
        owner=owner,
        moldmaker=moldmaker,
        manufacture_year=manufacture_year,
        nominal_cavities=nominal_cavities,
        nominal_cycle_time=nominal_cycle_time,
    )
    db.add(new_mould)

    try:
        await db.commit()
        return RedirectResponse("/mould/", status_code=303)
    except IntegrityError:
        await db.rollback()
        return templates.TemplateResponse(
            "mould/create.html",
            {
                "request": request,
                "error_message": "Прессформа с таким номером уже существует.",
            }
        )


# -------------------------------
# Редактирование прессформы
# -------------------------------
@router.get("/mould/{mould_id}/update/")
@require_roles("admin", "developer")
async def mould_update_form(
    mould_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Mould).where(Mould.id == mould_id))
    mould = result.scalar_one_or_none()
    if not mould:
        raise HTTPException(status_code=404, detail="Прессформа не найдена")

    return templates.TemplateResponse(
        "mould/update.html",
        {"request": request, "mould": mould}
    )


@router.post("/mould/{mould_id}/update/")
@require_roles("admin", "developer")
async def mould_update(
    mould_id: int,
    request: Request,
    name: str = Form(...),
    number: str = Form(...),
    owner: str = Form(...),
    moldmaker: str = Form(...),
    manufacture_year: int = Form(...),
    nominal_cavities: int = Form(...),
    nominal_cycle_time: float = Form(...),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Mould).where(Mould.id == mould_id))
    mould = result.scalar_one_or_none()
    if not mould:
        raise HTTPException(status_code=404, detail="Прессформа не найдена")

    # Проверка уникальности номера (кроме текущей)
    exists = await db.execute(
        select(Mould.id).where(
            Mould.number == number,
            Mould.id != mould_id
        )
    )
    if exists.scalar_one_or_none():
        return templates.TemplateResponse(
            "mould/update.html",
            {
                "request": request,
                "mould": mould,
                "error_message": "Прессформа с таким номером уже существует.",
            }
        )

    mould.name = name # type: ignore
    mould.number = number # type: ignore
    mould.owner = owner # type: ignore 
    mould.moldmaker = moldmaker # type: ignore
    mould.manufacture_year = manufacture_year # type: ignore
    mould.nominal_cavities = nominal_cavities # type: ignore
    mould.nominal_cycle_time = nominal_cycle_time # type: ignore

    try:
        await db.commit()
        return RedirectResponse("/mould/", status_code=303)
    except IntegrityError:
        await db.rollback()
        return templates.TemplateResponse(
            "mould/update.html",
            {
                "request": request,
                "mould": mould,
                "error_message": "Прессформа с таким номером уже существует.",
            }
        )


# -------------------------------
# Удаление прессформы
# -------------------------------
@router.get("/mould/{mould_id}/delete/")
@require_roles("admin", "developer")
async def mould_delete_form(
    mould_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Mould).where(Mould.id == mould_id))
    mould = result.scalar_one_or_none()
    if not mould:
        raise HTTPException(status_code=404, detail="Прессформа не найдена")

    return templates.TemplateResponse(
        "mould/delete.html",
        {"request": request, "mould": mould}
    )


@router.post("/mould/{mould_id}/delete/")
@require_roles("admin", "developer")
async def mould_delete(
    mould_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Mould).where(Mould.id == mould_id))
    mould = result.scalar_one_or_none()
    if not mould:
        raise HTTPException(status_code=404, detail="Прессформа не найдена")

    await db.delete(mould)
    await db.commit()
    return RedirectResponse("/mould/", status_code=303)
