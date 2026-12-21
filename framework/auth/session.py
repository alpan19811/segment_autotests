"""
Модуль сборки авторизационных заголовков для API-тестов.

Зачем нужен:
Чтобы в каждом тесте не приходилось вручную приклеивать к запросу куки или токен,
этот модуль один раз при старте прогона собирает готовый набор заголовков из `.env`
(или переменных GitLab CI). Базовый HTTP-клиент автоматически добавляет их ко всем запросам.

Как авторизуются API-запросы (по приоритету сверху вниз):
1. Через cookie-сессию (`API_SESSION_COOKIE` + `API_CSRF_TOKEN`) — основной способ.
2. Через токен (`API_TOKEN` -> `Authorization: Token ...`) — для ручек консольной загрузки.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit

from framework.config.settings import Settings

# Заголовки, внутри которых лежат секреты (ключи сессии и токены).
# Маскирование — это замена реального значения на `***` перед записью в отчёт Allure,
# чтобы при просмотре отчёта никто не смог скопировать чужую сессию или токен.
SENSITIVE_HEADERS: frozenset[str] = frozenset({"authorization", "cookie", "set-cookie", "x-csrftoken"})


def normalize_origin(base_url: str) -> str:
    """
    Приводит `BASE_URL` к строгому виду `https://домен` без завершающего `/` и путей.

    Зачем нужно:
    При работе с cookie-сессией сервер проверяет заголовок `Origin`. Если в `BASE_URL`
    случайно остался слэш на конце, изменяющие запросы (`POST`, `PATCH`, `DELETE`)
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


def build_api_auth_context(app_settings: Settings) -> ApiAuthContext:
    """
    Главная функция сборки заголовков: читает настройки из `Settings` (`.env` или CI)
    и возвращает готовый `ApiAuthContext` для базового HTTP-клиента.
    """
    origin = normalize_origin(app_settings.base_url)
    base_headers: dict[str, str] = {"Accept": "application/json"}

    # Шаг 1. Основной режим — cookie-сессия (`API_SESSION_COOKIE` + `API_CSRF_TOKEN`)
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

    # Шаг 2. Если куки не заданы, проверяем токен для эндпоинтов консольной загрузки
    if app_settings.api_token.strip():
        return ApiAuthContext(
            headers={
                **base_headers,
                "Authorization": f"Token {app_settings.api_token.strip()}",
            },
            mode="upload_token",
        )

    # Шаг 3. Если секретов нет, возвращаем пустые заголовки — фикстура сессии сообщит об ошибке
    return ApiAuthContext(headers=base_headers, mode="unauthenticated")
