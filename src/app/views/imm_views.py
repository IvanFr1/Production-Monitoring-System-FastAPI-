import ipaddress
import os
from datetime import datetime

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.dependencies import DBSession
from app.models.imm import IMM
from app.models.loader import Loader
from app.models.mould import Mould
from app.utils.permissions import require_roles

CURRENT_YEAR = datetime.now().year

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
router = APIRouter()


def validate_ip_address(ip_str: str) -> bool:
    """Проверяет корректность IP-адреса"""
    try:
        ipaddress.ip_address(ip_str)
        return True
    except ValueError:
        return False


def parse_port(port_str: str | None) -> int | None:
    """Конвертирует строку в int, если есть, иначе возвращает None"""
    if port_str and port_str.strip() != "":
        return int(port_str)
    return None


# -------------------------------
# Список ТПА
# -------------------------------
@router.get("/imm/")
@require_roles("shift_leader", "admin", "developer")
async def imm_list(request: Request, db: DBSession):
    query = select(IMM)

    # Фильтры
    name = request.query_params.get("name")
    type_imm = request.query_params.get("type_imm")
    tonnage_imm = request.query_params.get("tonnage_imm")
    manufacture_year_imm = request.query_params.get("manufacture_year_imm")

    if name:
        query = query.where(IMM.name.ilike(f"%{name}%"))
    if type_imm:
        query = query.where(IMM.type_imm == type_imm)
    if tonnage_imm:
        query = query.where(IMM.tonnage_imm == int(tonnage_imm))
    if manufacture_year_imm:
        query = query.where(IMM.manufacture_year_imm == int(manufacture_year_imm))

    query = query.order_by(IMM.number_imm.asc())
    result = await db.execute(query)
    imms = result.scalars().all()

    # Уникальные значения для фильтров
    tonnage_result = await db.execute(
        select(IMM.tonnage_imm).distinct().order_by(IMM.tonnage_imm)
    )
    tonnage_options = [t[0] for t in tonnage_result.all()]

    year_result = await db.execute(
        select(IMM.manufacture_year_imm).distinct().order_by(IMM.manufacture_year_imm)
    )
    year_options = [y[0] for y in year_result.all()]

    # Статистика
    total_count = (await db.execute(select(func.count(IMM.id)))).scalar_one()
    type_stats = (
        await db.execute(
            select(IMM.type_imm, func.count(IMM.id)).group_by(IMM.type_imm)
        )
    ).all()
    tonnage_stats = (
        await db.execute(
            select(IMM.tonnage_imm, func.count(IMM.id))
            .group_by(IMM.tonnage_imm)
            .order_by(IMM.tonnage_imm)
        )
    ).all()

    return templates.TemplateResponse(
        "imm/list.html",
        {
            "request": request,
            "imms": imms,
            "tonnage_options": tonnage_options,
            "year_options": year_options,
            "total_count": total_count,
            "type_stats": type_stats,
            "tonnage_stats": tonnage_stats,
        },
    )


# -------------------------------
# Создание ТПА
# -------------------------------
@router.get("/imm/create/")
@require_roles("admin", "developer")
async def imm_create_form(request: Request):
    return templates.TemplateResponse("imm/create.html", {"request": request})


@router.post("/imm/create/")
@require_roles("admin", "developer")
async def imm_create(
    request: Request,
    number_imm: int = Form(...),
    name: str = Form(...),
    type_imm: str = Form(...),
    tonnage_imm: int = Form(...),
    manufacture_year_imm: int = Form(...),
    *,
    db: DBSession,
):
    # Валидация полей
    errors = []
    if number_imm < 1:
        errors.append("Номер ТПА должен быть больше 0.")
    if tonnage_imm <= 0:
        errors.append("Тоннаж ТПА должен быть больше 0.")
    if manufacture_year_imm < 1950 or manufacture_year_imm > CURRENT_YEAR:
        errors.append(f"Год производства должен быть между 1950 и {CURRENT_YEAR}.")

    if errors:
        return templates.TemplateResponse(
            "imm/create.html",
            {
                "request": request,
                "error_message": " ".join(errors),
                "number_imm": number_imm,
                "name": name,
                "type_imm": type_imm,
                "tonnage_imm": tonnage_imm,
                "manufacture_year_imm": manufacture_year_imm,
            },
        )

    new_imm = IMM(
        number_imm=number_imm,
        name=name,
        type_imm=type_imm,
        tonnage_imm=tonnage_imm,
        manufacture_year_imm=manufacture_year_imm,
    )
    db.add(new_imm)
    try:
        await db.commit()
        await db.refresh(new_imm)
        return RedirectResponse("/imm/", status_code=303)
    except IntegrityError:
        await db.rollback()
        return templates.TemplateResponse(
            "imm/create.html",
            {
                "request": request,
                "error_message": "ТПА с таким номером уже существует. Укажите другой номер.",
                "number_imm": number_imm,
                "name": name,
                "type_imm": type_imm,
                "tonnage_imm": tonnage_imm,
                "manufacture_year_imm": manufacture_year_imm,
            },
        )


# -------------------------------
# Редактирование ТПА
# -------------------------------
@router.get("/imm/{imm_id}/update/")
@require_roles("admin", "developer")
async def imm_update_form(imm_id: int, request: Request, db: DBSession):
    result = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")
    return templates.TemplateResponse(
        "imm/update.html", {"request": request, "imm": imm}
    )


@router.post("/imm/{imm_id}/update/")
@require_roles("admin", "developer")
async def imm_update(
    imm_id: int,
    request: Request,
    number_imm: int = Form(...),
    name: str = Form(...),
    type_imm: str = Form(...),
    tonnage_imm: int = Form(...),
    manufacture_year_imm: int = Form(...),
    *,
    db: DBSession,
):
    result = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    # Валидация полей
    errors = []
    if number_imm < 1:
        errors.append("Номер ТПА должен быть больше 0.")
    if tonnage_imm <= 0:
        errors.append("Тоннаж ТПА должен быть больше 0.")
    if manufacture_year_imm < 1950 or manufacture_year_imm > CURRENT_YEAR:
        errors.append(f"Год производства должен быть между 1950 и {CURRENT_YEAR}.")

    if errors:
        return templates.TemplateResponse(
            "imm/update.html",
            {
                "request": request,
                "imm": imm,
                "error_message": " ".join(errors),
            },
        )

    imm.number_imm = number_imm  # type: ignore
    imm.name = name  # type: ignore
    imm.type_imm = type_imm  # type: ignore
    imm.tonnage_imm = tonnage_imm  # type: ignore
    imm.manufacture_year_imm = manufacture_year_imm  # type: ignore

    try:
        await db.commit()
        return RedirectResponse("/imm/", status_code=303)
    except IntegrityError:
        await db.rollback()
        return templates.TemplateResponse(
            "imm/update.html",
            {
                "request": request,
                "imm": imm,
                "error_message": "ТПА с таким номером уже существует. Укажите другой номер.",
            },
        )


# -------------------------------
# Установка и снятие прессформ
# -------------------------------
@router.get("/imm/install_molds")
@require_roles("shift_leader", "admin", "developer")
async def install_molds_list(request: Request, db: DBSession):
    result = await db.execute(
        select(IMM).options(selectinload(IMM.mould)).order_by(IMM.number_imm.asc())
    )
    imms = result.scalars().all()
    result_moulds = await db.execute(select(Mould).order_by(Mould.name.asc()))
    moulds = result_moulds.scalars().all()
    return templates.TemplateResponse(
        "imm/install_molds.html",
        {
            "request": request,
            "imms": imms,
            "moulds": moulds,
            "message": None,
            "error_message": None,
        },
    )


@router.post("/imm/{imm_id}/install_mould")
@require_roles("shift_leader", "admin", "developer")
async def set_mould(
    request: Request,
    imm_id: int,
    mould_id: int = Form(...),
    *,
    db: DBSession,
):
    result_imm = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result_imm.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    result_mould = await db.execute(select(Mould).where(Mould.id == mould_id))
    mould = result_mould.scalar_one_or_none()
    if not mould:
        raise HTTPException(status_code=404, detail="Прессформа не найдена")

    # Проверка: прессформа уже установлена на другом ТПА
    result_check = await db.execute(select(IMM).where(IMM.mould_id == mould_id))
    existing_imm = result_check.scalar_one_or_none()
    if existing_imm and existing_imm.id != imm.id:  # type: ignore
        # Получаем все ТПА и прессформы для повторного рендера страницы
        result_all_imms = await db.execute(
            select(IMM).options(selectinload(IMM.mould)).order_by(IMM.number_imm.asc())
        )
        imms = result_all_imms.scalars().all()
        result_moulds = await db.execute(select(Mould).order_by(Mould.name.asc()))
        moulds = result_moulds.scalars().all()

        # Всплывающее предупреждение об ошибке
        return templates.TemplateResponse(
            "imm/install_molds.html",
            {
                "request": request,
                "imms": imms,
                "moulds": moulds,
                "message": None,
                "error_message": f"⚠️ Прессформа '{mould.name} {mould.number}' уже установлена на ТПА №'{existing_imm.number_imm} {existing_imm.name}' и не может быть установлена на другой ТПА.",
            },
        )

    # Если прессформа свободна, устанавливаем её
    imm.mould_id = mould.id
    await db.commit()

    # Всплывающее уведомление об успешной установке
    result_all_imms = await db.execute(
        select(IMM).options(selectinload(IMM.mould)).order_by(IMM.number_imm.asc())
    )
    imms = result_all_imms.scalars().all()
    result_moulds = await db.execute(select(Mould).order_by(Mould.name.asc()))
    moulds = result_moulds.scalars().all()

    return templates.TemplateResponse(
        "imm/install_molds.html",
        {
            "request": request,
            "imms": imms,
            "moulds": moulds,
            "message": f"✅ Прессформа '{mould.name} {mould.number}' успешно установлена на ТПА № {imm.number_imm} {imm.name}.",
            "error_message": None,
        },
    )


@router.post("/imm/{imm_id}/remove_mould")
@require_roles("shift_leader", "admin", "developer")
async def remove_mould(request: Request, imm_id: int, db: DBSession):
    result_imm = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result_imm.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    if imm.mould_id is None:
        message = "ℹ️ На этом ТПА нет установленной прессформы."
    else:
        result_mould = await db.execute(select(Mould).where(Mould.id == imm.mould_id))
        mould = result_mould.scalar_one_or_none()
        imm.mould_id = None  # type: ignore
        await db.commit()
        message = f"🟡 Прессформа '{mould.name}' успешно снята с ТПА '{imm.name}'."  # type: ignore

    result_all_imms = await db.execute(
        select(IMM).options(selectinload(IMM.mould)).order_by(IMM.number_imm.asc())
    )
    imms = result_all_imms.scalars().all()
    result_moulds = await db.execute(select(Mould).order_by(Mould.name.asc()))
    moulds = result_moulds.scalars().all()

    return templates.TemplateResponse(
        "imm/install_molds.html",
        {
            "request": request,
            "imms": imms,
            "moulds": moulds,
            "message": message,
            "error_message": None,
        },
    )


# -------------------------------
# Страница установки загрузчиков
# -------------------------------
@router.get("/imm/install_loaders")
@require_roles("shift_leader", "admin", "developer")
async def install_loaders_list(request: Request, db: DBSession):
    result = await db.execute(
        select(IMM).options(selectinload(IMM.loaders)).order_by(IMM.number_imm.asc())
    )
    imms = result.scalars().all()

    result_loaders = await db.execute(select(Loader).order_by(Loader.name.asc()))
    loaders = result_loaders.scalars().all()

    return templates.TemplateResponse(
        "imm/install_loaders.html",
        {"request": request, "imms": imms, "loaders": loaders},
    )


# -------------------------------
# Установка загрузчика
# -------------------------------
@router.post("/imm/{imm_id}/install_loaders")
@require_roles("shift_leader", "admin", "developer")
async def install_loader(
    request: Request,
    imm_id: int,
    loader_id: int = Form(...),
    *,
    db: DBSession,
):
    result_imm = await db.execute(
        select(IMM).options(selectinload(IMM.loaders)).where(IMM.id == imm_id)
    )
    imm = result_imm.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    # Проверка количества загрузчиков
    if len(imm.loaders) >= 3:
        raise HTTPException(
            status_code=400, detail="На этом ТПА уже установлено 3 загрузчика!"
        )

    result_loader = await db.execute(select(Loader).where(Loader.id == loader_id))
    loader = result_loader.scalar_one_or_none()
    if not loader:
        raise HTTPException(status_code=404, detail="Загрузчик не найден")

    # Проверка, что загрузчик не прикреплён к другому ТПА
    if loader.imm_id is not None and loader.imm_id != imm.id:  # type: ignore
        raise HTTPException(
            status_code=400,
            detail=f"Загрузчик '{loader.name}' уже установлен на другом ТПА.",
        )

    # Устанавливаем загрузчик
    loader.imm_id = imm.id
    await db.commit()

    # Редирект на страницу установки загрузчиков
    return RedirectResponse(url="/imm/install_loaders", status_code=303)


# -------------------------------
# Снятие загрузчика
# -------------------------------
@router.post("/imm/{imm_id}/remove_loaders")
@require_roles("shift_leader", "admin", "developer")
async def remove_loader(
    request: Request,
    imm_id: int,
    loader_id: int = Form(...),
    *,
    db: DBSession,
):
    result_loader = await db.execute(select(Loader).where(Loader.id == loader_id))
    loader = result_loader.scalar_one_or_none()
    if not loader:
        raise HTTPException(status_code=404, detail="Загрузчик не найден")

    loader.imm_id = None  # type: ignore
    await db.commit()

    # Редирект на страницу установки загрузчиков
    return RedirectResponse(url="/imm/install_loaders", status_code=303)


# -------------------------------
# Установка адреса и порта для прессформы
# -------------------------------
@router.get("/imm/install_address_port")
@require_roles("admin", "developer")
async def install_address_port_list(request: Request, db: DBSession):
    result = await db.execute(select(IMM).order_by(IMM.number_imm.asc()))
    imms = result.scalars().all()
    return templates.TemplateResponse(
        "imm/install_address_port.html", {"request": request, "imms": imms}
    )


@router.post("/imm/{imm_id}/set_address_port/")
@require_roles("admin", "developer")
async def set_address_port(
    request: Request,
    imm_id: int,
    mould_ip_address: str = Form(...),
    mould_port: int = Form(...),
    *,
    db: DBSession,
):
    # Получаем все ТПА заранее
    result = await db.execute(select(IMM).order_by(IMM.number_imm.asc()))
    imms = result.scalars().all()

    # Проверка IP перед сохранением
    if not validate_ip_address(mould_ip_address):
        return templates.TemplateResponse(
            "imm/install_address_port.html",
            {
                "request": request,
                "imms": imms,
                "error_message": f"Некорректный IP-адрес: {mould_ip_address}",
            },
        )

    # Текущий ТПА
    result = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    # Сохраняем данные
    imm.mould_ip_address = mould_ip_address  # type: ignore
    imm.mould_port = mould_port  # type: ignore
    await db.commit()

    return RedirectResponse("/imm/install_address_port", status_code=303)


# -------------------------------
# Установка адреса и порта для загрузчика
# -------------------------------
@router.get("/imm/install_address_port_loader")
@require_roles("admin", "developer")
async def install_address_port_loader(request: Request, db: DBSession):
    result = await db.execute(
        select(IMM).options(selectinload(IMM.loaders)).order_by(IMM.number_imm.asc())
    )
    imms = result.scalars().all()
    return templates.TemplateResponse(
        "imm/install_address_port_loader.html", {"request": request, "imms": imms}
    )


@router.post("/imm/{imm_id}/install_address_port_loader/")
@require_roles("admin", "developer")
async def set_address_port_loader(
    request: Request,
    imm_id: int,
    loader_ip_0: str = Form(None),
    loader_port_0: str = Form(None),
    loader_ip_1: str = Form(None),
    loader_port_1: str = Form(None),
    loader_ip_2: str = Form(None),
    loader_port_2: str = Form(None),
    *,
    db: DBSession,
):
    # Получаем IMM с загрузчиками
    result = await db.execute(
        select(IMM).options(selectinload(IMM.loaders)).where(IMM.id == imm_id)
    )
    imm = result.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    # Собираем данные
    loaders_data = [
        (loader_ip_0.strip() if loader_ip_0 else None, parse_port(loader_port_0)),
        (loader_ip_1.strip() if loader_ip_1 else None, parse_port(loader_port_1)),
        (loader_ip_2.strip() if loader_ip_2 else None, parse_port(loader_port_2)),
    ]

    # Обновляем / создаем / удаляем загрузчики
    for i, (ip, port) in enumerate(loaders_data):
        loader = imm.loaders[i] if len(imm.loaders) > i else None

        # Если IP или порт заданы
        if ip or port:
            if ip and not validate_ip_address(ip):
                return templates.TemplateResponse(
                    "imm/install_address_port_loader.html",
                    {
                        "request": request,
                        "imms": [imm],
                        "error_message": f"Некорректный IP: {ip}",
                    },
                )
            if loader:
                # Обновляем существующего загрузчика
                loader.loader_ip_address = ip
                loader.loader_port = port
            else:
                # Создаем нового загрузчика
                new_loader = Loader(
                    imm_id=imm.id,
                    loader_ip_address=ip,
                    loader_port=port,
                    name=f"Loader {i + 1}",  # можно задать дефолтное имя
                    type_loader="Гравиметрический",  # дефолтное значение, можно изменить
                    additive="Default",
                    color="Default",
                )
                db.add(new_loader)
        else:
            # Если IP и порт пустые, удаляем существующего загрузчика
            if loader:
                await db.delete(loader)

    await db.commit()
    return RedirectResponse("/imm/install_address_port_loader", status_code=303)


# -------------------------------
# Удаление ТПА
# -------------------------------
@router.get("/imm/{imm_id}/delete/")
@require_roles("admin", "developer")
async def imm_delete_form(imm_id: int, request: Request, db: DBSession):
    result = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    return templates.TemplateResponse(
        "imm/delete.html", {"request": request, "imm": imm}
    )


@router.post("/imm/{imm_id}/delete/")
async def imm_delete(imm_id: int, request: Request, db: DBSession):
    result = await db.execute(select(IMM).where(IMM.id == imm_id))
    imm = result.scalar_one_or_none()
    if not imm:
        raise HTTPException(status_code=404, detail="ТПА не найден")

    await db.delete(imm)
    await db.commit()

    return RedirectResponse("/imm/", status_code=303)
