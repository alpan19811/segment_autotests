"""
Конфигурация Pytest для UI-тестов (tests/ui/conftest.py).

Зачем нужен файл:
Pytest автоматически подхватывает `conftest.py` без ручного импорта во всех тестах
текущей и вложенных директорий.

Что здесь настроено:
1. Параметризация разрешений экрана: по умолчанию берётся одно разрешение из .env,
   а при передаче флага `--ui-matrix` тесты автоматически прогоняются по всем 4 разрешениям
   из Стратегии тестирования.
2. Кэширование авторизации (`storage_state`): логин через UI выполняется ОДИН раз за весь
   прогон (`scope="session"`). Каждый тест получает чистый браузер с уже подставленными
   куками сессии — это ускоряет тесты в 5-10 раз и изолирует их друг от друга.
3. Фоновый обработчик онбординга (`add_locator_handler`): закрывает только карточку
   «С чего начать?» (`.start-here-card__close`), не трогая модальные окна заявок.
4. Диагностика падений: при провале любого теста в Allure автоматически прикрепляются
   полноразмерный скриншот и Playwright Trace.

"""

from collections.abc import Generator
from pathlib import Path
from typing import Any

import allure
import pytest
from playwright.sync_api import Browser, BrowserContext, Page

from framework.config.settings import ALL_VIEWPORTS, settings
from framework.ui.pages.login_page import LoginPage


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    Системный хук Pytest для регистрации своих CLI-флагов (видны в `pytest --help`).
    Без регистрации передача `--ui-matrix` завершится ошибкой `unrecognized arguments`.
    """
    # action="store_true" -> флаг без значения: не указан = False, указан = True
    parser.addoption(
        "--ui-matrix",
        action="store_true",
        default=False,
        help="Запустить UI-тесты по полной матрице разрешений экрана из Стратегии",
    )


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """
    Динамически размножает тесты по матрице разрешений на этапе сбора (collection).
    - Без флага `--ui-matrix`: 1 запуск на разрешении из .env (быстро для MR/разработки).
    - С флагом `--ui-matrix`: 4 запуска на всех разрешениях из Стратегии (для ночного CI).
    """
    # Затрагиваем только тесты, которым нужна фикстура `viewport_size` (напрямую или через auth_page)
    if "viewport_size" in metafunc.fixturenames:
        use_matrix = bool(metafunc.config.getoption("--ui-matrix"))
        # Запятая в `((w, h),)` обязательна: она делает кортеж из одного элемента
        viewports = (
            ALL_VIEWPORTS
            if use_matrix
            else ((settings.ui_viewport_width, settings.ui_viewport_height),)
        )
        # ids задают читаемые суффиксы в имени запуска (например, `[1376x768-chromium]`)
        metafunc.parametrize(
            "viewport_size",
            viewports,
            ids=[f"{width}x{height}" for width, height in viewports],
        )


@pytest.fixture(scope="session")
def base_context_options() -> dict[str, Any]:
    """
    Базовые параметры контекста браузера, общие для авторизации и тестов.
    Шпаргалка по `scope`: `"session"` — 1 раз на весь прогон, `"function"` (по умолчанию) — на каждый тест.
    """
    return {
        "base_url": settings.base_url,
        # Когда verify_tls=False (самоподписанный сертификат стенда), игнорируем ошибки TLS
        "ignore_https_errors": not settings.verify_tls,
        # Блокируем Service Workers, чтобы фоновый кэш браузера не искажал повторные проверки
        "service_workers": "block",
    }


@pytest.fixture(scope="session")
def authenticated_storage_state(
    browser: Browser,
    base_context_options: dict[str, Any],
) -> dict[str, Any]:
    """
    Выполняет авторизацию 1 раз на всю сессию и возвращает снимок кук/localStorage в памяти.
    Секреты не записываются на диск, что безопасно для общих CI-раннеров.
    """
    # Падаем сразу с понятным сообщением, если не заданы учётные данные
    if not settings.test_user_login or not settings.test_user_password:
        pytest.fail(
            "Не заданы TEST_USER_LOGIN и TEST_USER_PASSWORD. "
            "Заполните их в файле .env или в переменных окружения CI."
        )

    # `**dict` распаковывает словарь в именованные аргументы вызова
    context = browser.new_context(**base_context_options)
    try:
        page = context.new_page()
        # Следим строго за крестиком карточки онбординга «С чего начать?»,
        # чтобы не закрывать обычные модальные окна приложения
        onboarding_close_btn = page.locator(".start-here-card__close")
        page.add_locator_handler(onboarding_close_btn, lambda: onboarding_close_btn.click())

        login_page = LoginPage(page, settings.base_url)
        login_page.login_by_credentials(settings.test_user_login, settings.test_user_password)
        return context.storage_state()
    finally:
        # Гарантированно закрываем временный контекст входа даже при ошибке авторизации
        context.close()


@pytest.fixture
def auth_page(
    browser: Browser,
    base_context_options: dict[str, Any],
    authenticated_storage_state: dict[str, Any],
    viewport_size: tuple[int, int],
    request: pytest.FixtureRequest,
) -> Generator[Page, None, None]:
    """
    Создаёт изолированную вкладку браузера для конкретного теста.
    Шпаргалка по `yield`: код ДО `yield` работает как setup, код ПОСЛЕ `yield` — как teardown
    (выполняется всегда, даже если сам тест упал на assert).
    """
    width, height = viewport_size
    context: BrowserContext = browser.new_context(
        **base_context_options,
        storage_state=authenticated_storage_state,
        viewport={"width": width, "height": height},
    )
    # Пишем кадры экрана, DOM-снимки и исходники шагов на случай падения теста
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    page = context.new_page()

    # Фоновый обработчик карточки онбординга «С чего начать?» (срабатывает только при перекрытии клика)
    onboarding_close_btn = page.locator(".start-here-card__close")
    page.add_locator_handler(onboarding_close_btn, lambda: onboarding_close_btn.click())

    yield page

    # Безопасно читаем отчёт фазы `call`, сохранённый хуком pytest_runtest_makereport
    rep_call = getattr(request.node, "rep_call", None)
    if rep_call and rep_call.failed:
        screenshot = page.screenshot(full_page=True)
        allure.attach(
            screenshot,
            name=f"failure_screenshot_{width}x{height}",
            attachment_type=allure.attachment_type.PNG,
        )
        # Заменяем квадратные скобки параметризации на `_` для безопасного имени файла в любой ОС
        safe_name = request.node.name.replace("[", "_").replace("]", "")
        trace_path = Path("reports") / f"trace_{safe_name}.zip"
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        context.tracing.stop(path=str(trace_path))
        allure.attach.file(
            str(trace_path),
            name="playwright_trace",
            attachment_type=allure.attachment_type.ZIP,
        )
    else:
        # При успешном проходе сбрасываем запись без сохранения ZIP-архива на диск
        context.tracing.stop()

    context.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item,
    call: pytest.CallInfo[Any],
) -> Generator[None, Any, None]:
    """
    Системный хук Pytest: вызывается для фаз `setup`, `call` и `teardown`.
    Шпаргалка: `hookwrapper=True` оборачивает штатную сборку отчёта Pytest — на `outcome = yield`
    Pytest формирует результат, а `setattr` сохраняет его в `item.rep_call` для фикстуры `auth_page`.
    """
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)


