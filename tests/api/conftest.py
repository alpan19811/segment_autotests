"""
Конфигурация Pytest для API-тестов (`tests/api/conftest.py`).

Зачем нужен файл:
Pytest автоматически подхватывает `conftest.py` во всех тестах текущей и вложенных директорий
без ручного импорта.

Что здесь настроено (по единой архитектуре с `tests/ui/conftest.py`):
1. Сессионная авторизация (`scope="session"`): заголовки входа собираются и проверяются через
   `GET /api/auth/status` ОДИН раз за весь прогон. Все тесты переиспользуют готовую сессию.
2. Клиенты сервисов по принципу конструктора: каждый доменный клиент (`registries_api_client`,
   `uploads_api_client`, `moderation_api_client`, `requests_api_client`) оформлен как отдельная
   фикстура и корректно закрывает пул соединений после завершения прогона.
3. Изоляция данных и гарантированная очистка (`yield`-фикстуры): временные реестры и сессии
   загрузки создаются с уникальными префиксами `autotest_` и удаляются в блоке `teardown`
   даже при падении теста.
"""

from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import allure
import pytest

from framework.api.auth_client import AuthApiClient
from framework.api.moderation_client import ModerationApiClient
from framework.api.registries_client import RegistriesApiClient
from framework.api.requests_client import RequestsApiClient
from framework.api.storage_admin_client import StorageAdminApiClient
from framework.api.uploads_client import UploadsApiClient
from framework.auth.session import ApiAuthContext, build_api_auth_context
from framework.config.settings import settings
from framework.models.auth import AuthStatusResponse
from framework.models.registries import RegistryResponse
from framework.models.requests import ToolCatalogPage

# --- Блок 1: Сессионная авторизация ---


@pytest.fixture(scope="session")
def verified_api_auth_context() -> ApiAuthContext:
    """
    Собирает заголовки авторизации из `.env` / GitLab CI и один раз за запуск
    подтверждает активность сессии через `GET /api/auth/status`.
    """
    auth_context = build_api_auth_context(settings)
    if auth_context.mode == "unauthenticated":
        pytest.fail(
            "Не заданы параметры API-авторизации. Заполните API_SESSION_COOKIE и API_CSRF_TOKEN "
            "(или API_TOKEN) в файле .env либо в переменных окружения CI.",
            pytrace=False,
        )

    client = AuthApiClient(settings, auth_context)
    try:
        response = client.get_status()
        assert response.status_code == 200, (
            f"Проверка /api/auth/status вернула HTTP {response.status_code}. "
            "Возможно, сессионная кука протухла — обновите API_SESSION_COOKIE и API_CSRF_TOKEN в .env."
        )
        status = AuthStatusResponse.model_validate(response.json())
        assert status.authenticated is True, "Сервер вернул authenticated=false. Проверьте актуальность кук сессии в .env."
    finally:
        client.close()

    return auth_context


# --- Блок 2: Фикстуры сервисных API-клиентов ---


@pytest.fixture(scope="session")
def registries_api_client(
    verified_api_auth_context: ApiAuthContext,
) -> Generator[RegistriesApiClient, None, None]:
    """Клиент для работы с реестрами и их базами данных."""
    client = RegistriesApiClient(settings, verified_api_auth_context)
    yield client
    client.close()


@pytest.fixture(scope="session")
def uploads_api_client(
    verified_api_auth_context: ApiAuthContext,
) -> Generator[UploadsApiClient, None, None]:
    """Клиент для многочастной (multipart) и потоковой (stream) загрузки файлов."""
    client = UploadsApiClient(settings, verified_api_auth_context)
    yield client
    client.close()


@pytest.fixture(scope="session")
def moderation_api_client(
    verified_api_auth_context: ApiAuthContext,
) -> Generator[ModerationApiClient, None, None]:
    """Клиент для операций модерации реестров."""
    client = ModerationApiClient(settings, verified_api_auth_context)
    yield client
    client.close()


@pytest.fixture(scope="session")
def requests_api_client(
    verified_api_auth_context: ApiAuthContext,
) -> Generator[RequestsApiClient, None, None]:
    """Клиент для справочника инструментов и подачи заявок на ресурсы."""
    client = RequestsApiClient(settings, verified_api_auth_context)
    yield client
    client.close()


@pytest.fixture(scope="session")
def storage_admin_api_client(
    verified_api_auth_context: ApiAuthContext,
) -> Generator[StorageAdminApiClient, None, None]:
    """
    Создаёт сервисный клиент этапов техподдержки и администратора хранилища
    для согласования реестра и перевода его в статус «В безопасном хранилище».
    """
    client = StorageAdminApiClient(settings, verified_api_auth_context)
    try:
        yield client
    finally:
        client.close()


# --- Блок 3: Подготовка изолированных данных и гарантированная очистка ---


@pytest.fixture
def temporary_registry_uid(
    registries_api_client: RegistriesApiClient,
) -> Generator[str, None, None]:
    """
    Создаёт уникальный реестр перед тестом и гарантированно удаляет его после теста.

    Код до `yield` выполняется как подготовка (setup), код после `yield` — как очистка
    (teardown), которая срабатывает даже если тест упал на проверке `assert`.
    """
    with allure.step("Подготовка: создать временный реестр для теста"):
        create_response = registries_api_client.create_registry()
        assert create_response.status_code == 201, (
            f"Ожидался HTTP 201 при создании реестра, получен {create_response.status_code}"
        )
        created_registry = RegistryResponse.model_validate(create_response.json())

    yield created_registry.uid

    with allure.step("Очистка: удалить временный реестр и вложенные файлы"):
        delete_response = registries_api_client.delete_registry(created_registry.uid)
        assert delete_response.status_code in {204, 404}, (
            f"Не удалось удалить временный реестр {created_registry.uid} (HTTP {delete_response.status_code})"
        )


@pytest.fixture
def tracked_upload_session(
    uploads_api_client: UploadsApiClient,
) -> Generator[dict[str, Any], None, None]:
    """
    Контейнер состояния multipart-сессии с автоматической отменой и удалением после теста.

    Тест записывает `uid` созданной сессии и флаг `completed = True` после вызова `complete()`.
    Если тест упадёт до завершения загрузки, фикстура сначала вызовет `abort`, чтобы
    освободить незавершённую загрузку в S3, а затем удалит запись сессии.
    """
    session_state: dict[str, Any] = {"uid": None, "completed": False}

    yield session_state

    upload_uid = session_state.get("uid")
    if not isinstance(upload_uid, str) or not upload_uid:
        return

    with allure.step("Очистка: закрыть и удалить временную сессию загрузки"):
        if not session_state.get("completed"):
            abort_response = uploads_api_client.abort_upload(upload_uid)
            assert abort_response.status_code in {200, 404}, (
                f"Не удалось отменить незавершённую загрузку {upload_uid} (HTTP {abort_response.status_code})"
            )
        delete_response = uploads_api_client.delete_session(upload_uid)
        assert delete_response.status_code in {204, 404}, (
            f"Не удалось удалить сессию загрузки {upload_uid} (HTTP {delete_response.status_code})"
        )


@pytest.fixture
def synthetic_file_factory(tmp_path: Path) -> Callable[[str, int], Path]:
    """
    Фабрика синтетических файлов во временном каталоге `tmp_path` текущего теста.
    Позволяет не хранить тестовые файлы в репозитории и не пересекаться между потоками.
    """

    def _create_file(file_name: str, size_bytes: int) -> Path:
        target = tmp_path / file_name
        # Заполняем повторяющимся байтовым шаблоном без случайного мусора и секретов
        pattern = b"segment-autotest-payload-"
        repeats = (size_bytes // len(pattern)) + 1
        target.write_bytes((pattern * repeats)[:size_bytes])
        return target

    return _create_file


@pytest.fixture(scope="session")
def active_catalog_item_uid(requests_api_client: RequestsApiClient) -> str:
    """
    Динамически находит UID первого активного инструмента из справочника `/api/tool-catalog/`,
    перебирая страницы пагинации без жёсткой привязки к конкретному идентификатору.
    """
    page = 1
    with allure.step("Подготовка: найти активный инструмент в каталоге"):
        while True:
            response = requests_api_client.get_tool_catalog_page(page=page)
            assert response.status_code == 200, (
                f"Ожидался HTTP 200 при чтении каталога инструментов, получен {response.status_code}"
            )
            catalog_page = ToolCatalogPage.model_validate(response.json())
            for item in catalog_page.results:
                if item.is_active:
                    return item.uid
            if not catalog_page.results or not catalog_page.next:
                pytest.fail("В каталоге инструментов не найдено ни одной активной позиции", pytrace=False)
            page += 1


@pytest.fixture(scope="session")
def resolved_vm_os_id(requests_api_client: RequestsApiClient) -> str:
    """
    Возвращает ID образа ОС для заявки на ВМ:
    1. Если в `.env` / CI задан `VM_DEFAULT_OS_ID` — использует его.
    2. Если `VM_DEFAULT_OS_ID` пустой — автоматически забирает актуальный `default_id`
       из `GET /api/site-content/staff/vm-allocation-modal/`.
    """
    configured_os_id = settings.vm_default_os_id.strip()
    if configured_os_id:
        return configured_os_id

    with allure.step("Подготовка: получить актуальный ID образа ОС с сервера"):
        response = requests_api_client.get_vm_allocation_modal()
        assert response.status_code == 200, (
            f"Не удалось получить список доступных ОС (HTTP {response.status_code}). "
            "Задайте VM_DEFAULT_OS_ID вручную в .env или CI."
        )
        payload = response.json()
        public_os = payload.get("public", {}).get("os", {})
        default_id = str(public_os.get("default_id", "")).strip()
        if default_id:
            return default_id

        items = public_os.get("items", [])
        if isinstance(items, list) and items:
            first_id = str(items[0].get("id", "")).strip()
            if first_id:
                return first_id

    pytest.fail("На сервере не найдено ни одного доступного образа ОС для заявки на ВМ", pytrace=False)
