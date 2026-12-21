"""
Сервисный API-клиент для каталога инструментов и подачи заявок.

Зачем нужен:
Инкапсулирует пути эндпоинтов и шаги отчёта Allure для работы со справочником
инструментов (`/api/tool-catalog/`) и подачи заявок на выделение виртуальных машин
(`/api/vm-allocation-requests/`) и программного обеспечения (`/api/tool-requests/`).
"""

from typing import Any

import allure
import httpx

from framework.api.base_client import BaseApiClient
from framework.models.payloads import (
    build_tool_request_payload,
    build_vm_allocation_payload,
)


class RequestsApiClient(BaseApiClient):
    """Клиент для работы с каталогом инструментов и заявками на ресурсы."""

    TOOL_CATALOG_PATH = "api/tool-catalog/"
    VM_REQUESTS_PATH = "api/vm-allocation-requests/"
    TOOL_REQUESTS_PATH = "api/tool-requests/"
    VM_MODAL_PATH = "api/site-content/staff/vm-allocation-modal/"

    @allure.step("Получить конфигурацию формы заявки на ВМ и список доступных ОС")
    def get_vm_allocation_modal(self) -> httpx.Response:
        """Возвращает параметры формы ВМ и актуальный `default_id` ОС (`GET /api/site-content/staff/vm-allocation-modal/`)."""
        return self.get(self.VM_MODAL_PATH)

    @allure.step("Запросить страницу {page} каталога инструментов")
    def get_tool_catalog_page(self, page: int = 1) -> httpx.Response:
        """Возвращает страницу списка инструментов (`GET /api/tool-catalog/?page=...`)."""
        return self.get(self.TOOL_CATALOG_PATH, params={"page": page})

    @allure.step("Подать заявку на выделение виртуальной машины")
    def create_vm_allocation_request(
        self,
        os_id: str,
        payload: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Создаёт заявку на выделение ВМ (`POST /api/vm-allocation-requests/`)."""
        body = payload if payload is not None else build_vm_allocation_payload(os_id)
        return self.post(self.VM_REQUESTS_PATH, json_body=body)

    @allure.step("Подать заявку на программные инструменты")
    def create_tool_request(
        self,
        catalog_item_uids: list[str],
        payload: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Создаёт заявку на инструменты из каталога (`POST /api/tool-requests/`)."""
        body = payload if payload is not None else build_tool_request_payload(catalog_item_uids)
        return self.post(self.TOOL_REQUESTS_PATH, json_body=body)
