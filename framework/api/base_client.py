"""
Базовый синхронный HTTP-клиент для API-тестов (аналог `BasePage` в UI-части).

Зачем нужен:
Собирает в одном месте общую механику отправки HTTP-запросов:
1. Один раз настраивает подключение (`BASE_URL`, `VERIFY_TLS`, `REQUEST_TIMEOUT`).
2. Автоматически приклеивает заголовки авторизации из `ApiAuthContext` к каждому запросу.
3. Записывает сводку каждого запроса и ответа в отчёт Allure, предварительно скрывая секреты.

Принцип расширения:
От `BaseApiClient` наследуются специализированные клиенты по разделам API
(реестры, загрузки, модерация, заявки). При добавлении нового сервиса достаточно
создать новый класс-наследник, не переписывая базовый клиент.
"""

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import allure
import httpx

from framework.auth.session import ApiAuthContext, mask_headers, normalize_origin
from framework.config.settings import Settings

# Ограничение на длину текста тела запроса/ответа во вложении Allure (в символах).
# Защищает отчёт от раздувания, если сервер вернёт длинный список объектов или HTML-страницу ошибки.
MAX_ATTACHMENT_CHARS = 4000

# Набор имён JSON-полей (в нижнем регистре), значения которых заменяются на `***` в отчёте Allure.
# `frozenset` — неизменяемое множество с мгновенным поиском по ключу.
SENSITIVE_JSON_KEYS: frozenset[str] = frozenset({"password", "token", "access_token", "refresh_token", "secret", "url"})


# --- Блок 1: Внутренние помощники для безопасного форматирования вложений Allure ---
# Одинарное подчёркивание `_` в начале имени функции по стандарту Python (PEP 8) означает,
# что функция служебная и используется только внутри этого файла.


def _sanitize_json(value: Any) -> Any:
    """
    Рекурсивно обходит разобранный JSON (словари и списки) и заменяет секретные значения на `***`.

    Зачем нужно:
    В ответах API могут приходить выпущенные токены или временные подписанные ссылки S3 (`url`).
    Функция `isinstance` проверяет тип текущего узла:
    - если это словарь (`dict`) -> проверяет каждый ключ и прячет секреты;
    - если это список (`list`) -> проверяет каждый элемент списка через генератор списка;
    - если это число, строка или булево значение -> возвращает без изменений.
    """
    if isinstance(value, dict):
        return {key: "***" if key.lower() in SENSITIVE_JSON_KEYS else _sanitize_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize_json(item) for item in value]
    return value


def _format_response_body(response: httpx.Response) -> str:
    """
    Превращает тело ответа сервера в аккуратную строку для прикрепления в отчёт Allure.
    """
    if not response.content:
        return "<пустое тело ответа>"

    # Если сервер вернул JSON — разбираем его, скрываем секреты и форматируем с отступами
    content_type = response.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            clean_data = _sanitize_json(response.json())
            text = json.dumps(clean_data, ensure_ascii=False, indent=2)
        except ValueError:
            # На случай если заголовок JSON указан, но внутри пришёл обычный текст
            text = response.text
    else:
        text = response.text

    # Обрезаем слишком длинный ответ, чтобы не перегружать отчёт Allure
    if len(text) > MAX_ATTACHMENT_CHARS:
        return f"{text[:MAX_ATTACHMENT_CHARS]}\n... <обрезано до {MAX_ATTACHMENT_CHARS} символов>"
    return text


# --- Блок 2: Базовый класс HTTP-клиента ---


class BaseApiClient:
    """
    Обёртка над `httpx.Client`, от которой наследуются все доменные API-клиенты проекта.
    """

    def __init__(
        self,
        app_settings: Settings,
        auth_context: ApiAuthContext | None = None,
    ) -> None:
        # Приводим адрес стенда к строгому виду `https://домен` без лишнего `/` на конце
        self.origin = normalize_origin(app_settings.base_url)
        self.timeout = app_settings.request_timeout
        self.verify_tls = app_settings.verify_tls

        # Копируем заголовки авторизации в отдельный словарь экземпляра клиента
        headers = dict(auth_context.headers) if auth_context is not None else {"Accept": "application/json"}

        # Создаём единый пул HTTP-соединений:
        # `follow_redirects=False` запрещает молчаливый переход на страницу логина (HTTP 302),
        # если сессия протухла — тест сразу увидит настоящий код ответа от API.
        self._client = httpx.Client(
            base_url=f"{self.origin}/",
            headers=headers,
            timeout=self.timeout,
            verify=self.verify_tls,
            follow_redirects=False,
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """
        Базовый метод отправки любого HTTP-запроса.
        Приклеивает относительный `path` к `BASE_URL`, выполняет запрос и логирует его в Allure.
        """
        response = self._client.request(
            method=method.upper(),
            # `lstrip("/")` убирает ведущий слэш, чтобы `base_url` и `path` склеились без `//`
            url=path.lstrip("/"),
            params=params,
            json=json_body,
            data=data,
            files=files,
            headers=headers,
        )
        self._attach_exchange(response, json_body=json_body)
        return response

    # Короткие методы-обёртки для стандартных HTTP-глаголов (удобно вызывать в наследниках)

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> httpx.Response:
        """Отправляет GET-запрос (чтение данных с опциональными query-параметрами `?page=1`)."""
        return self.request("GET", path, params=params)

    def post(
        self,
        path: str,
        *,
        json_body: Any | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Отправляет POST-запрос (создание сущности через JSON или отправка файла формой)."""
        return self.request(
            "POST",
            path,
            json_body=json_body,
            data=data,
            files=files,
            headers=headers,
        )

    def patch(self, path: str, *, json_body: Any | None = None) -> httpx.Response:
        """Отправляет PATCH-запрос (частичное обновление полей существующего объекта)."""
        return self.request("PATCH", path, json_body=json_body)

    def delete(self, path: str) -> httpx.Response:
        """Отправляет DELETE-запрос (удаление сущности, например при очистке после теста)."""
        return self.request("DELETE", path)

    def put_to_presigned_url(
        self,
        signed_url: str,
        file_path: Path,
        *,
        content_type: str = "application/octet-stream",
    ) -> httpx.Response:
        """
        Загружает файл напрямую в S3-хранилище по временной подписанной ссылке (`presigned URL`).

        Зачем отдельный временный `httpx.Client`:
        1. В S3 нельзя отправлять наши куки и `X-CSRFToken` (S3 отклонит такой запрос).
        2. Сама ссылка `signed_url` уже содержит одноразовую криптоподпись доступа, поэтому
           мы не записываем её в отчёт Allure.
        """
        parsed = urlsplit(signed_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Сервер вернул некорректный HTTPS presigned URL")

        with (
            httpx.Client(
                timeout=self.timeout,
                verify=self.verify_tls,
                follow_redirects=False,
            ) as storage_client,
            file_path.open("rb") as file_stream,
        ):
            response = storage_client.put(
                signed_url,
                content=file_stream,
                headers={"Content-Type": content_type},
            )

        allure.attach(
            f"PUT <presigned-url> -> HTTP {response.status_code}",
            name=f"S3 PUT [{response.status_code}]",
            attachment_type=allure.attachment_type.TEXT,
        )
        return response

    def _attach_exchange(self, response: httpx.Response, *, json_body: Any | None) -> None:
        """
        Внутренний метод: собирает обезличенную сводку по запросу и ответу
        и прикрепляет её как текстовое вложение в текущий шаг Allure.
        """
        safe_headers = mask_headers(dict(response.request.headers))
        sections = [
            f"{response.request.method} {response.request.url.path} -> HTTP {response.status_code}",
            f"Заголовки запроса: {json.dumps(safe_headers, ensure_ascii=False)}",
        ]
        if json_body is not None:
            safe_json = json.dumps(_sanitize_json(json_body), ensure_ascii=False, indent=2)
            sections.append(f"Тело запроса (JSON):\n{safe_json[:MAX_ATTACHMENT_CHARS]}")
        sections.append(f"Тело ответа:\n{_format_response_body(response)}")

        allure.attach(
            "\n\n".join(sections),
            name=f"{response.request.method} {response.request.url.path} [{response.status_code}]",
            attachment_type=allure.attachment_type.TEXT,
        )

    def close(self) -> None:
        """Закрывает сетевые соединения клиента по завершении сессии тестов."""
        self._client.close()
