"""
Pydantic-модели для проверки ответов API в домене «Заявки и каталог инструментов».

Зачем нужен файл:
Валидирует структуру JSON-ответов при чтении справочника инструментов и подаче заявок
на выделение виртуальных машин (`POST /api/vm-allocation-requests/`) и программных
инструментов (`POST /api/tool-requests/`).
"""

from framework.models.common import ApiResponseModel, PaginatedResponse


class ToolCatalogItem(ApiResponseModel):
    """Одна позиция из справочника доступных инструментов (`GET /api/tool-catalog/`)."""

    uid: str
    name: str
    is_active: bool = True
    sort_order: int = 0


# Готовый тип страницы каталога на базе универсальной обёртки пагинации DRF
ToolCatalogPage = PaginatedResponse[ToolCatalogItem]


class ToolRequestResponse(ApiResponseModel):
    """Модель ответа при создании заявки на инструменты (`POST /api/tool-requests/`)."""

    uid: str
    title: str = ""
    description: str
    user: int
    user_username: str = ""


class VmAllocationRequestResponse(ApiResponseModel):
    """
    Модель ответа при создании заявки на выделение ВМ (`POST /api/vm-allocation-requests/`).

    Проверяет обязательный идентификатор созданной заявки и типы возвращённых параметров
    конфигурации виртуальной машины.
    """

    uid: str
    title: str = ""
    description: str = ""
    cpu: int | None = None
    ram_gb: int | None = None
    ssd_gb: int | None = None
    os_id: str | None = None
