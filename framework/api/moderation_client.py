"""
Сервисный API-клиент для раздела модерации реестров (`/api/moderation/registries/`).

Зачем нужен:
Инкапсулирует действия модератора (взятие реестра в работу, подтверждение
антивирусной проверки файлов, утверждение и чтение итоговой карточки модерации).
"""

import allure
import httpx

from framework.api.base_client import BaseApiClient


class ModerationApiClient(BaseApiClient):
    """Клиент для проверки и утверждения реестров модератором."""

    BASE_PATH = "api/moderation/registries/"

    @allure.step("Взять реестр {registry_uid} в работу модератором")
    def take_registry(self, registry_uid: str) -> httpx.Response:
        """Назначает реестр текущему модератору (`POST /api/moderation/registries/take/`)."""
        return self.post(f"{self.BASE_PATH}take/", json_body={"registry_id": registry_uid})

    @allure.step("Подтвердить прохождение антивирусной проверки файлов реестра {registry_uid}")
    def mark_files_antivirus_ok(
        self,
        registry_uid: str,
        file_uids: list[str],
    ) -> httpx.Response:
        """
        Устанавливает статус антивирусной проверки `ok` по переданным файлам реестра
        (`POST /api/moderation/registries/{uid}/update-file-checks/`).
        """
        file_checks = {file_uid: {"antivirus": "ok"} for file_uid in file_uids}
        return self.post(
            f"{self.BASE_PATH}{registry_uid}/update-file-checks/",
            json_body={"file_checks": file_checks},
        )

    @allure.step("Утвердить реестр {registry_uid} модератором")
    def approve_registry(
        self,
        registry_uid: str,
        *,
        comment: str = "Утверждено автотестом",
    ) -> httpx.Response:
        """Подтверждает прохождение модерации (`POST /api/moderation/registries/{uid}/approve/`)."""
        return self.post(
            f"{self.BASE_PATH}{registry_uid}/approve/",
            json_body={"comment": comment},
        )

    @allure.step("Получить данные модерации по реестру {registry_uid}")
    def get_moderation_registry(self, registry_uid: str) -> httpx.Response:
        """Читает карточку реестра в разделе модерации (`GET /api/moderation/registries/{uid}/`)."""
        return self.get(f"{self.BASE_PATH}{registry_uid}/")
