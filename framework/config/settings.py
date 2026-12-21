"""
Централизованный модуль конфигурации фреймворка.

Зачем нужен:
Вместо разбросанных по коду `os.getenv(...)` собираем все настройки в одном месте.
Библиотека `pydantic-settings` автоматически читает переменные из файла `.env` (локально)
или из системных переменных окружения (в GitLab CI), проверяет их типы и падает с понятной
ошибкой ещё до старта тестов, если передан некорректный URL или отрицательный таймаут.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Матрица браузерных движков.
# `tuple[str, ...]` — неизменяемый кортеж строк произвольной длины (защищён от правки во время прогона).
ALL_BROWSERS: tuple[str, ...] = (
    "chromium",
    "firefox",
    "webkit",
)

# Матрица разрешений экрана (ширина х высота).
# `tuple[tuple[int, int], ...]` — кортеж кортежей, где каждая внутренняя пара хранит `(width, height)`.
ALL_VIEWPORTS: tuple[tuple[int, int], ...] = (
    (1536, 864),  # Широкий десктоп
    (1376, 768),  # Стандартный ноутбук (базовое разрешение по умолчанию)
    (1280, 720),  # Базовый HD-экран
    (1024, 768),  # Компактный экран / планшет в альбомной ориентации
)


class Settings(BaseSettings):
    """
    Типизированная модель настроек проекта.
    Поля объявлены в `snake_case`, а `pydantic-settings` автоматически сопоставляет их
    с переменными окружения в верхнем регистре (например, `base_url` <- `BASE_URL`).
    """

    # Приоритет чтения: 1) переменные окружения ОС (CI / CD), 2) локальный файл .env, 3) `default` поля.
    # `extra="ignore"` не даёт упасть, если в ОС или `.env` есть посторонние переменные вроде `PATH`.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    base_url: str = Field(default="https://pak-cspmz.ru")
    # Строки `true` / `false` из `.env` автоматически приводятся к типу `bool`
    verify_tls: bool = Field(default=False)
    # `gt=0` (greater than 0) запрещает нулевой или отрицательный таймаут ожидания ответа в секундах
    request_timeout: float = Field(default=30.0, gt=0)

    # repr=False скрывает пароль при печати объекта Settings в логах или отчётах об ошибках
    test_user_login: str = Field(default="")
    test_user_password: str = Field(default="", repr=False)

    # Параметры сервисной API-авторизации (зеркало `authenticated_storage_state` в UI).
    # Поддерживаются два способа входа без привязки тестов к конкретной механике:
    # 1) `API_TOKEN` — сервисный Bearer-токен (основной способ для CI и PROD Smoke);
    # 2) `API_SESSION_COOKIE` + `API_CSRF_TOKEN` — cookie-сессия для ручек, требующих SessionAuth.
    # `repr=False` защищает секреты от попадания в вывод логов и отчёты об ошибках.
    api_token: str = Field(default="", repr=False)
    api_session_cookie: str = Field(default="", repr=False)
    api_csrf_token: str = Field(default="", repr=False)

    # Идентификатор образа ОС по умолчанию для E2E-теста заявки на выделение ВМ.
    # В OpenAPI-схеме стенда нет отдельного справочника образов ОС, поэтому выносим ID сюда,
    # чтобы при обновлении образа на стенде не пришлось править код самого теста.
    vm_default_os_id: str = Field(default="")

    # Параметры одиночного локального запуска UI-тестов (когда не передан флаг `--ui-matrix`)
    ui_browser: str = Field(default="chromium")
    ui_viewport_width: int = Field(default=1376)
    ui_viewport_height: int = Field(default=768)
    ui_headless: bool = Field(default=True)


# Создаём единый экземпляр настроек (Singleton), который импортируется во всех модулях,
# чтобы файл `.env` читался и валидировался один раз при импорте
settings = Settings()
