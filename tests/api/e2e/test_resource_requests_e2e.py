"""
API E2E-тесты подачи заявок на выделение виртуальной машины и программные инструменты.

Архитектурный принцип:
Тесты используют `RequestsApiClient` и динамически полученный из каталога идентификатор
активного инструмента (`active_catalog_item_uid`), проверяя как структуру ответа через
Pydantic-модели, так и корректность сохранения переданных параметров заявки.
"""

import allure
import pytest

from framework.api.requests_client import RequestsApiClient
from framework.models.payloads import (
    build_tool_request_payload,
    build_vm_allocation_payload,
)
from framework.models.requests import (
    ToolRequestResponse,
    VmAllocationRequestResponse,
)


@allure.epic("Сегмент")
@allure.feature("tests/api/e2e")
@allure.story("Подача заявок на выделение виртуальной машины и инструменты каталога")
@allure.title("Подача заявки на выделение виртуальной машины")
@allure.description(
    "Проверяет создание заявки на выделение ВМ (`POST /api/vm-allocation-requests/`) "
    "под авторизованным пользователем с валидацией структуры ответа и параметров конфигурации."
)
@allure.tag("e2e")
@allure.label("test_type", "API")
@pytest.mark.e2e
def test_create_vm_allocation_request_e2e(
    requests_api_client: RequestsApiClient,
    resolved_vm_os_id: str,
) -> None:
    """
    Проверяет:
    1. Получение актуального ID образа ОС (`resolved_vm_os_id`).
    2. Успешное создание заявки на выделение ВМ (`POST /api/vm-allocation-requests/`, HTTP 201).
    3. Соответствие ответа контракту `VmAllocationRequestResponse` и переданным параметрам.
    """
    payload = build_vm_allocation_payload(resolved_vm_os_id)

    with allure.step("Сформировать параметры и отправить заявку на выделение ВМ"):
        response = requests_api_client.create_vm_allocation_request(
            os_id=resolved_vm_os_id,
            payload=payload,
        )
        assert response.status_code == 201, f"Ожидался HTTP 201 при создании заявки на ВМ, получен {response.status_code}"

    with allure.step("Проверить структуру ответа и сохранённые параметры конфигурации ВМ"):
        created = VmAllocationRequestResponse.model_validate(response.json())
        assert created.uid, "В ответе создания заявки на ВМ отсутствует uid"
        if created.title:
            assert payload["title"] in created.title
        if created.description:
            assert payload["description"] in created.description
        if created.cpu is not None:
            assert created.cpu == payload["cpu"]
        if created.ram_gb is not None:
            assert created.ram_gb == payload["ram_gb"]
        if created.ssd_gb is not None:
            assert created.ssd_gb == payload["ssd_gb"]


@allure.epic("Сегмент")
@allure.feature("tests/api/e2e")
@allure.story("Подача заявок на выделение виртуальной машины и инструменты каталога")
@allure.title("Подача заявки на программные инструменты из каталога")
@allure.description(
    "Проверяет выбор активного инструмента из справочника (`GET /api/tool-catalog/`) "
    "и создание заявки на установку инструментов (`POST /api/tool-requests/`)."
)
@allure.tag("e2e")
@allure.label("test_type", "API")
@pytest.mark.e2e
def test_create_tool_request_e2e(
    requests_api_client: RequestsApiClient,
    active_catalog_item_uid: str,
) -> None:
    """
    Проверяет:
    1. Динамическое получение активного инструмента из каталога (`active_catalog_item_uid`).
    2. Успешное создание заявки на инструменты (`POST /api/tool-requests/`, HTTP 201).
    3. Соответствие ответа контракту `ToolRequestResponse` и переданному описанию.
    """
    payload = build_tool_request_payload([active_catalog_item_uid])

    with allure.step("Отправить заявку на выбранный инструмент каталога и пользовательский инструмент"):
        response = requests_api_client.create_tool_request(
            catalog_item_uids=[active_catalog_item_uid],
            payload=payload,
        )
        assert response.status_code == 201, (
            f"Ожидался HTTP 201 при создании заявки на инструменты, получен {response.status_code}"
        )

    with allure.step("Проверить структуру ответа и описание созданной заявки"):
        created = ToolRequestResponse.model_validate(response.json())
        assert created.uid, "В ответе создания заявки на инструменты отсутствует uid"
        assert created.user > 0, "В ответе создания заявки не указан идентификатор автора"
        assert created.description == payload["description"]
