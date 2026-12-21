"""
Сервисный API-клиент для проверки статуса авторизации (`GET /api/auth/status`).

Зачем нужен:
Прячет конкретный путь ручки статуса сессии внутри сервисного слоя.
Используется в фикстуре подготовки E2E-тестов, чтобы до создания сущностей
убедиться, что переданные в `.env` куки или токен действительны.
"""

import allure
import httpx

from framework.api.base_client import BaseApiClient


class AuthApiClient(BaseApiClient):
    """Клиент для работы с эндпоинтами авторизации и текущего профиля."""

    STATUS_PATH = "api/auth/status"

    @allure.step("Запросить статус авторизации текущей сессии")
    def get_status(self) -> httpx.Response:
        """Выполняет `GET /api/auth/status` и возвращает ответ сервера."""
        return self.get(self.STATUS_PATH)
