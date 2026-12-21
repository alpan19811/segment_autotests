"""
Pydantic-модели для проверки ответа эндпоинта статуса авторизации (`GET /api/auth/status`).

Зачем нужен файл:
Перед выполнением E2E-сценариев мы проверяем, что сессия тестового пользователя активна.
Модели ниже валидируют структуру JSON-ответа (контракт), а конкретные бизнес-условия
(например, `status.authenticated is True` и наличие прав модератора) проверяются
отдельными `assert` в фикстуре или тесте.
"""

from framework.models.common import ApiResponseModel


class AuthUserResponse(ApiResponseModel):
    """
    Вложенный объект `user` в ответе `/api/auth/status`.
    Содержит идентификационные поля профиля и флаги ролей пользователя на платформе.
    """

    id: int
    username: str
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    is_staff: bool = False
    is_superuser: bool = False
    is_org_admin: bool = False
    is_moderator: bool = False
    is_support: bool = False
    is_ceph_admin: bool = False
    has_system_access: bool = False
    has_organization: bool = False
    has_supplier_access: bool = False


class AuthStatusResponse(ApiResponseModel):
    """
    Корневая модель ответа `GET /api/auth/status`.

    Поле `user` допускает `None`, так как при неактивной сессии сервер возвращает
    `{"authenticated": false, "user": null}`.
    """

    authenticated: bool
    user: AuthUserResponse | None = None
    auth_mode: str = ""
    access_zone: str = ""
    has_system_access: bool = False
    has_product_access: bool = False
