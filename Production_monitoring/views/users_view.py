import os
from Production_monitoring.utils.permissions import require_roles
from fastapi import APIRouter, Request, Form, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete
from Production_monitoring.database import get_db
from Production_monitoring.models.users import User
from fastapi.templating import Jinja2Templates
from passlib.hash import bcrypt

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

router = APIRouter(prefix="/users", tags=["Users"])

DEVELOPER_USERNAME = os.getenv("DEVELOPER_USERNAME")
DEVELOPER_PASSWORD = os.getenv("DEVELOPER_PASSWORD")

print(DEVELOPER_USERNAME, DEVELOPER_PASSWORD)

# ---------------------------
# Хеширование пароля
# ---------------------------
def hash_password(password: str) -> str:
    return bcrypt.hash(password)



# ---------------------------
# Форма входа
# ---------------------------
@router.get("/login/")
async def login_form(request: Request):
    return templates.TemplateResponse(
        "users/login.html",
        {"request": request}
    )

@router.post("/login/")
async def login_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    username = username.strip()
    password = password.strip()

    # 1️⃣ Проверяем разработчика из .env
    if username == DEVELOPER_USERNAME and password == DEVELOPER_PASSWORD:
        request.session["user"] = {"username": username, "role": "developer"}
        return RedirectResponse("/users/list/", status_code=303)

    # 2️⃣ Проверяем обычных пользователей
    stmt = select(User).where(User.username == username)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user or not user.verify_password(password):
        return templates.TemplateResponse("users/login.html", {
            "request": request,
            "error_message": "Неверный логин или пароль"
        })

    request.session["user"] = {"username": user.username, "role": user.role}
    return RedirectResponse("/", status_code=303)

# ---------------------------
# Выход
# ---------------------------
@router.get("/logout/")
async def logout(request: Request):
    request.session.pop("user", None)
    return RedirectResponse("/users/login/", status_code=303)

# ---------------------------
# Список пользователей (только разработчик)
# ---------------------------
@router.get("/list/")
@require_roles("developer")
async def list_users(request: Request, db: AsyncSession = Depends(get_db)):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")
    
    result = await db.execute(select(User))
    users = result.scalars().all()
    return templates.TemplateResponse("users/list.html", {
        "request": request,
        "users": users
    })

# ---------------------------
# Создание пользователя
# ---------------------------
@router.get("/create/")
@require_roles("developer")
async def create_user_form(request: Request):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")
    return templates.TemplateResponse("users/create.html", {"request": request})

@router.post("/create/")
@require_roles("developer")
async def create_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")
    
    hashed = hash_password(password)
    new_user = User(username=username, password_hash=hashed, role=role)
    db.add(new_user)
    try:
        await db.commit()
        await db.refresh(new_user)
        return RedirectResponse("/users/list/", status_code=303)
    except Exception as e:
        await db.rollback()
        return templates.TemplateResponse("users/create.html", {
            "request": request,
            "error_message": f"Ошибка: {str(e)}",
            "username": username,
            "role": role
        })

# ---------------------------
# Обновление роли пользователя
# ---------------------------
@router.get("/update_role/{user_id}/")
@require_roles("developer")
async def update_user_form(
    user_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    return templates.TemplateResponse(
        "users/update_role.html",
        {"request": request, "user": user}
    )

@router.post("/update_role/{user_id}/")
@require_roles("developer")
async def update_user(
    request: Request,
    user_id: int,
    username: str = Form(...),
    role: str = Form(...),
    password: str = Form(""),
    db: AsyncSession = Depends(get_db)
):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    user.username = username.strip() # type: ignore
    user.role = role # type: ignore

    # 🔐 Пароль меняем ТОЛЬКО если он введён
    if password.strip():
        user.password_hash = hash_password(password.strip()) # type: ignore

    await db.commit()
    return RedirectResponse("/users/list/", status_code=303)

# ---------------------------
# Удаление пользователя
# ---------------------------
@router.get("/delete/{user_id}/")
@require_roles("developer")
async def delete_user_form(user_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")
    
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    return templates.TemplateResponse("users/delete.html", {"request": request, "user": user})

@router.post("/delete/{user_id}/")
@require_roles("developer")
async def delete_user(
    request: Request,
    user_id: int,
    db: AsyncSession = Depends(get_db)
):
    if request.state.role != "developer":
        raise HTTPException(status_code=403, detail="Нет прав")
    
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    await db.delete(user)
    await db.commit()
    return RedirectResponse("/users/list/", status_code=303)
