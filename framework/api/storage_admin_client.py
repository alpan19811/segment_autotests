"""
Сервисный API-клиент для этапов технической поддержки и администратора хранилища
(`/api/support/registries/` и `/api/storage-admin/registries/`).

Зачем нужен:
Инкапсулирует завершающие шаги жизненного цикла реестра после утверждения модератором:
1. Проверку поступления реестра в очередь технической поддержки (`pending_storage`).
2. Приёмку и размещение файлов администратором хранилища (`accept/`).
3. Проверку перевода реестра в финальный статус «В безопасном хранилище» (`in_secure_storage`).
"""

import allure
import httpx

from framework.api.base_client import BaseApiClient


class StorageAdminApiClient(BaseApiClient):
    """Клиент для согласования реестра на этапах техподдержки и администратора хранилища."""

    SUPPORT_REGISTRIES_PATH = "api/support/registries/"
    STORAGE_ADMIN_REGISTRIES_PATH = "api/storage-admin/registries/"
    REGISTRIES_PATH = "api/registries/"

    # --- Блок 1: Этап технической поддержки (`/api/support/registries/`) ---

    @allure.step("Получить карточку реестра {registry_uid} на этапе техподдержки")
    def get_support_registry(self, registry_uid: str) -> httpx.Response:
        """
        Запрашивает карточку реестра в контуре технической поддержки (`GET /api/support/registries/{uid}/`).
        Используется для подтверждения, что после `approve` модератором реестр перешёл
        на этап ожидания размещения (`status == "pending_storage"`).
        """
        return self.get(f"{self.SUPPORT_REGISTRIES_PATH}{registry_uid}/")

    # --- Блок 2: Этап администратора хранилища (`/api/storage-admin/registries/`) ---

    @allure.step("Принять реестр {registry_uid} в безопасное хранилище")
    def accept_to_secure_storage(self, registry_uid: str) -> httpx.Response:
        """
        Выполняет размещение файлов от лица администратора хранилища
        (`POST /api/storage-admin/registries/{uid}/accept/`) и переводит реестр
        в финальный статус «В безопасном хранилище» (`in_secure_storage`).
        """
        return self.post(f"{self.STORAGE_ADMIN_REGISTRIES_PATH}{registry_uid}/accept/", json_body={})

    @allure.step("Получить карточку реестра {registry_uid} в разделе администратора хранилища")
    def get_storage_admin_registry(self, registry_uid: str) -> httpx.Response:
        """
        Возвращает актуальное состояние реестра в разделе администратора хранилища
        (`GET /api/storage-admin/registries/{uid}/`).
        """
        return self.get(f"{self.STORAGE_ADMIN_REGISTRIES_PATH}{registry_uid}/")

    # --- Блок 3: Контроль маршрута согласования (`workflow`) ---

    @allure.step("Получить текущее состояние маршрута согласования (workflow) реестра {registry_uid}")
    def get_workflow_state(self, registry_uid: str) -> httpx.Response:
        """
        Читает текущее состояние маршрута согласования (`GET /api/registries/{uid}/workflow/`),
        включая объект `current_user_status` (код статуса, название и признак финального этапа `is_final`).
        """
        return self.get(f"{self.REGISTRIES_PATH}{registry_uid}/workflow/")
