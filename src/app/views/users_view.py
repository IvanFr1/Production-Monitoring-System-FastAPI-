from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.dependencies import DBSession
from app.models.users import User
from app.services.auth_service import authenticate_user
from app.utils.permissions import require_roles

BASE_DIR = Path(__file__).resolve().parent.parent

templates = Jinja2Templates(directory=BASE_DIR / "templates")

router = APIRouter(prefix="/users", tags=["Users"])

ALLOWED_ROLES = {"guest", "shift_leader", "admin"}


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------

async def get_user_or_404(
    user_id: int,
    db: DBSession,
) -> User:
    """Возвращает пользователя по ID или вызывает ошибку 404."""

    user = await db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Пользователь не найден",
        )

    return user


def validate_user_data(username: str, role: str) -> str | None:
    """Проверяет корректность имени пользователя и роли."""

    if not username:
        return "Имя пользователя не может быть пустым"

    if len(username) > 50:
        return "Имя пользователя не должно превышать 50 символов"

    if role not in ALLOWED_ROLES:
        return "Недопустимая роль пользователя"

    return None


# ---------- АВТОРИЗАЦИЯ ----------

@router.get("/login/")
async def login_form(request: Request):
    """Отображает форму авторизации."""

    return templates.TemplateResponse(
        request=request,
        name="users/login.html",
    )


@router.post("/login/")
async def login_user(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: DBSession,
):
    """Аутентифицирует пользователя и создаёт сессию."""

    user = await authenticate_user(
        username=username.strip(),
        password=password,
        db=db,
    )

    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="users/login.html",
            context={
                "error_message": "Неверный логин или пароль",
            },
            status_code=401,
        )

    request.session.clear()
    request.session["user"] = user

    redirect_url = (
        "/users/list/"
        if user["role"] == "developer"
        else "/"
    )

    return RedirectResponse(
        url=redirect_url,
        status_code=303,
    )


# ---------- ВЫХОД ИЗ СИСТЕМЫ ----------

@router.get("/logout/")
async def logout(request: Request):
    """Завершает пользовательскую сессию."""

    request.session.clear()

    return RedirectResponse(
        url="/users/login/",
        status_code=303,
    )


# ---------- СПИСОК ПОЛЬЗОВАТЕЛЕЙ ----------

@router.get("/list/")
@require_roles("developer")
async def list_users(
    request: Request,
    db: DBSession,
):
    """Отображает список пользователей."""

    stmt = select(User).order_by(User.username)
    result = await db.execute(stmt)
    users = result.scalars().all()

    return templates.TemplateResponse(
        request=request,
        name="users/list.html",
        context={
            "users": users,
        },
    )


# ---------- СОЗДАНИЕ ПОЛЬЗОВАТЕЛЯ ----------

@router.get("/create/")
@require_roles("developer")
async def create_user_form(request: Request):
    """Отображает форму создания пользователя."""

    return templates.TemplateResponse(
        request=request,
        name="users/create.html",
    )


@router.post("/create/")
@require_roles("developer")
async def create_user(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    role: Annotated[str, Form()],
    db: DBSession,
):
    """Создаёт нового пользователя."""

    username = username.strip()

    error_message = validate_user_data(username, role)

    if not error_message and not password.strip():
        error_message = "Пароль не может быть пустым"

    if error_message:
        return templates.TemplateResponse(
            request=request,
            name="users/create.html",
            context={
                "error_message": error_message,
                "username": username,
                "role": role,
            },
            status_code=422,
        )

    new_user = User(
        username=username,
        password_hash=User.hash_password(password),
        role=role,
    )

    db.add(new_user)

    try:
        await db.commit()

    except IntegrityError:
        await db.rollback()

        return templates.TemplateResponse(
            request=request,
            name="users/create.html",
            context={
                "error_message": "Не удалось создать пользователя. "
                                 "Проверьте уникальность логина.",
                "username": username,
                "role": role,
            },
            status_code=409,
        )

    return RedirectResponse(
        url="/users/list/",
        status_code=303,
    )


# ---------- РЕДАКТИРОВАНИЕ ПОЛЬЗОВАТЕЛЯ ----------

@router.get("/update_role/{user_id}/")
@require_roles("developer")
async def update_user_form(
    request: Request,
    user_id: int,
    db: DBSession,
):
    """Отображает форму редактирования пользователя."""

    user = await get_user_or_404(user_id, db)

    return templates.TemplateResponse(
        request=request,
        name="users/update_role.html",
        context={
            "user": user,
        },
    )


@router.post("/update_role/{user_id}/")
@require_roles("developer")
async def update_user(
    request: Request,
    user_id: int,
    username: Annotated[str, Form()],
    role: Annotated[str, Form()],
    db: DBSession,
    password: Annotated[str, Form()] = "",
):
    """Обновляет данные пользователя."""

    user = await get_user_or_404(user_id, db)

    username = username.strip()

    error_message = validate_user_data(username, role)

    if not error_message and password and not password.strip():
        error_message = "Пароль не может состоять только из пробелов"

    form_data = {
        "id": user_id,
        "username": username,
        "role": role,
    }

    if error_message:
        return templates.TemplateResponse(
            request=request,
            name="users/update_role.html",
            context={
                "user": form_data,
                "error_message": error_message,
            },
            status_code=422,
        )

    user.username = username
    user.role = role

    if password:
        user.password_hash = User.hash_password(password)

    try:
        await db.commit()

    except IntegrityError:
        await db.rollback()

        return templates.TemplateResponse(
            request=request,
            name="users/update_role.html",
            context={
                "user": form_data,
                "error_message": "Не удалось обновить пользователя. "
                                 "Проверьте уникальность логина.",
            },
            status_code=409,
        )

    return RedirectResponse(
        url="/users/list/",
        status_code=303,
    )


# ---------- УДАЛЕНИЕ ПОЛЬЗОВАТЕЛЯ ----------

@router.get("/delete/{user_id}/")
@require_roles("developer")
async def delete_user_form(
    request: Request,
    user_id: int,
    db: DBSession,
):
    """Отображает форму подтверждения удаления пользователя."""

    user = await get_user_or_404(user_id, db)

    return templates.TemplateResponse(
        request=request,
        name="users/delete.html",
        context={
            "user": user,
        },
    )


@router.post("/delete/{user_id}/")
@require_roles("developer")
async def delete_user(
    request: Request,
    user_id: int,
    db: DBSession,
):
    """Удаляет пользователя."""

    user = await get_user_or_404(user_id, db)

    try:
        await db.delete(user)
        await db.commit()

    except IntegrityError as exc:
        await db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Невозможно удалить пользователя из-за связанных данных",
        ) from exc

    return RedirectResponse(
        url="/users/list/",
        status_code=303,
    )
