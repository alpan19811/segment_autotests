"""
Модуль сборки авторизационных заголовков для API-тестов.

Зачем нужен:
Чтобы в каждом тесте не приходилось вручную приклеивать к запросу токен или куки,
этот модуль один раз при старте прогона собирает готовый набор заголовков из `.env`
(или переменных GitLab CI). Базовый HTTP-клиент автоматически добавляет их ко всем запросам.

Как авторизуются API-запросы (по приоритету сверху вниз):
1. Автоматический вход по `TEST_USER_LOGIN` и `TEST_USER_PASSWORD`
   (`GET /api/core/auth/csrf/` -> `POST /api/auth/login` -> `Authorization: Bearer ...`).
2. Через cookie-сессию (`API_SESSION_COOKIE` + `API_CSRF_TOKEN`) — резервный способ.
3. Через консольный токен (`API_TOKEN` -> `Authorization: Token ...`) — для ручек загрузки.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from framework.config.settings import Settings

# Заголовки, внутри которых лежат секреты (ключи сессии и токены).
# Маскирование — это замена реального значения на `***` перед записью в отчёт Allure,
# чтобы при просмотре отчёта никто не смог скопировать чужую сессию или токен.
SENSITIVE_HEADERS: frozenset[str] = frozenset({"authorization", "cookie", "set-cookie", "x-csrftoken"})


def normalize_origin(base_url: str) -> str:
    """
    Приводит `BASE_URL` к строгому виду `https://домен` без завершающего `/` и путей.

    Зачем нужно:
    При работе с CSRF/cookie-сессией сервер проверяет заголовок `Origin`/`Referer`.
    Если в `BASE_URL` случайно остался слэш на конце, изменяющие запросы (`POST`, `PATCH`, `DELETE`)
    будут отклоняться сервером с ошибкой проверки CSRF.
    """
    parsed = urlsplit(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("BASE_URL должен содержать схему http/https и корректный домен стенда")
    return f"{parsed.scheme}://{parsed.netloc}"


def mask_headers(headers: dict[str, str]) -> dict[str, str]:
    """
    Возвращает копию словаря заголовков, где секретные значения заменены на `***`.
    Используется перед прикреплением HTTP-запросов в отчёт Allure.
    """
    return {key: "***" if key.lower() in SENSITIVE_HEADERS else value for key, value in headers.items()}


@dataclass(frozen=True, slots=True)
class ApiAuthContext:
    """
    Неизменяемый контейнер с готовыми заголовками для HTTP-клиента.

    Параметр `frozen=True` запрещает менять поля объекта после создания. Это защищает
    общую сессию от случайных правок при параллельном запуске тестов в несколько потоков.
    """

    headers: dict[str, str]
    mode: str


def _parse_cookie_pairs(raw_cookie: str) -> dict[str, str]:
    """
    Превращает строку кук из `.env` в словарь `{имя_куки: значение}`.
    Понимает оба формата: полную строку (`sessionid=abc; csrftoken=xyz`) и голое значение `sessionid`.
    """
    cleaned = raw_cookie.strip()
    if not cleaned:
        return {}
    # Если передано только значение без `=`, считаем, что это значение основной куки `sessionid`
    if "=" not in cleaned:
        return {"sessionid": cleaned}

    pairs: dict[str, str] = {}
    for chunk in cleaned.split(";"):
        part = chunk.strip()
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        value = value.strip()
        if name and value:
            pairs[name] = value
    return pairs


def _login_by_credentials(app_settings: Settings, origin: str) -> str:
    """
    Выполняет программный вход по логину и паролю (`GET /api/core/auth/csrf/` ->
    `POST /api/auth/login`) и возвращает свежий `access_token` (живёт 12 часов).
    """
    with httpx.Client(
        base_url=origin,
        verify=app_settings.verify_tls,
        timeout=app_settings.request_timeout,
        headers={"Accept": "application/json"},
    ) as client:
        csrf_resp = client.get("/api/core/auth/csrf/")
        csrf_resp.raise_for_status()
        csrf_token = client.cookies.get("csrftoken") or str(csrf_resp.json().get("csrfToken", "")).strip()

        login_headers: dict[str, str] = {"Referer": f"{origin}/", "Origin": origin}
        if csrf_token:
            login_headers["X-CSRFToken"] = csrf_token

        login_resp = client.post(
            "/api/auth/login",
            json={
                "username": app_settings.test_user_login.strip(),
                "password": app_settings.test_user_password,
            },
            headers=login_headers,
        )
        login_resp.raise_for_status()
        body = login_resp.json()

    access_token = str(body.get("access_token", "")).strip()
    if not body.get("authenticated") or not access_token:
        raise RuntimeError(f"Не удалось получить access_token при входе по паролю: {body}")
    return access_token


def build_api_auth_context(app_settings: Settings) -> ApiAuthContext:
    """
    Главная функция сборки заголовков: читает настройки из `Settings` (`.env` или CI)
    и возвращает готовый `ApiAuthContext` для базового HTTP-клиента.
    """
    origin = normalize_origin(app_settings.base_url)
    base_headers: dict[str, str] = {"Accept": "application/json"}

    # Шаг 1. Основной режим — автоматический вход по логину и паролю (`Bearer`-токен)
    if app_settings.test_user_login.strip() and app_settings.test_user_password:
        access_token = _login_by_credentials(app_settings, origin)
        return ApiAuthContext(
            headers={
                **base_headers,
                "Authorization": f"Bearer {access_token}",
            },
            mode="bearer_login",
        )

    # Шаг 2. Резервный режим — cookie-сессия (`API_SESSION_COOKIE` + `API_CSRF_TOKEN`)
    cookie_pairs = _parse_cookie_pairs(app_settings.api_session_cookie)
    if cookie_pairs:
        csrf_token = app_settings.api_csrf_token.strip() or cookie_pairs.get("csrftoken", "")
        if csrf_token:
            cookie_pairs["csrftoken"] = csrf_token
        cookie_header = "; ".join(f"{name}={value}" for name, value in cookie_pairs.items())

        headers: dict[str, str] = {
            **base_headers,
            "Cookie": cookie_header,
            "Origin": origin,
        }
        if csrf_token:
            headers["X-CSRFToken"] = csrf_token
        return ApiAuthContext(headers=headers, mode="session_cookie")

    # Шаг 3. Резервный режим — консольный токен загрузки (`API_TOKEN`)
    if app_settings.api_token.strip():
        return ApiAuthContext(
            headers={
                **base_headers,
                "Authorization": f"Token {app_settings.api_token.strip()}",
            },
            mode="upload_token",
        )

    # Шаг 4. Если секретов нет, возвращаем пустые заголовки — фикстура сессии сообщит об ошибке
    return ApiAuthContext(headers=base_headers, mode="unauthenticated")
