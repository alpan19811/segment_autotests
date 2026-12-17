"""
UI Smoke-тест базовой навигации и интерактивных элементов платформы «Сегмент».

Архитектурный принцип:
Тест содержит только высокоуровневые шаги пользователя. Все детали поиска элементов
(локаторы, регулярные выражения URL, ожидания) инкапсулированы внутри классов в `framework/ui/`.

"""

import allure
import pytest
from playwright.sync_api import Page

from framework.config.settings import settings
from framework.ui.base_page import BasePage
from framework.ui.components.top_nav import TopNavComponent
from framework.ui.pages.compute_page import ComputePage
from framework.ui.pages.repository_page import RepositoryPage
from framework.ui.pages.results_page import ResultsPage
from framework.ui.pages.upload_page import UploadPage


@allure.epic("Сегмент")
@allure.feature("tests/ui/smoke")
@allure.story("Навигация по основным разделам и базовым элементам интерфейса")
@allure.title("Базовая навигация по разделам и интерактивным элементам")
@allure.description(
    "Проверяет доступность основных разделов платформы, переключение внутренних вкладок "
    "и работу модальных окон заявок под авторизованным сервисным пользователем."
)
@allure.tag("smoke", "prod_safe")
@allure.label("test_type", "UI")
# `@pytest.mark.*` управляет отбором тестов в CLI (например, `pytest -m "smoke and prod_safe"`),
# маркеры зарегистрированы в pyproject.toml (`--strict-markers` защищает от опечаток в именах)
@pytest.mark.smoke
@pytest.mark.prod_safe
def test_main_sections_and_interactive_elements_smoke(auth_page: Page) -> None:
    """
    Проверяет:
    1. Переходы по всем 4 основным разделам верхнего меню.
    2. Корректность URL и навигационной цепочки в каждом разделе.
    3. Переключение вкладок («Реестры», «Файлы») в разделе «Загрузка».
    4. Открытие и закрытие модальных окон создания заявок в разделе «Репозиторий».
    """
    # `auth_page` — фикстура из `tests/ui/conftest.py`; Pytest подставляет её по имени аргумента,
    # передавая изолированную вкладку с уже активной авторизацией (`storage_state`).
    # Все Page Objects и компоненты разделяют эту одну вкладку браузера.
    base_page = BasePage(auth_page, settings.base_url)
    top_nav = TopNavComponent(auth_page)
    upload_page = UploadPage(auth_page, settings.base_url)
    repository_page = RepositoryPage(auth_page, settings.base_url)
    compute_page = ComputePage(auth_page, settings.base_url)
    results_page = ResultsPage(auth_page, settings.base_url)

    with allure.step("Открыть главную страницу приложения"):
        base_page.open("/")

    with allure.step("Перейти в раздел «Загрузка» и проверить его загрузку"):
        top_nav.go_to_upload()
        upload_page.assert_is_loaded()

    with allure.step("Переключить вкладки «Реестры» и «Файлы» в разделе «Загрузка»"):
        upload_page.open_registries_tab()
        upload_page.open_files_tab()

    # Открываем и закрываем оба модальных окна без отправки форм, поэтому тест безопасен для prod (`prod_safe`)
    with allure.step("Перейти в раздел «Репозиторий» и проверить модальные окна заявок"):
        top_nav.go_to_repository()
        repository_page.assert_is_loaded()
        repository_page.open_and_close_compute_allocation_modal()
        repository_page.open_and_close_new_tool_modal()

    with allure.step("Перейти в раздел «Вычисления» и подтвердить загрузку раздела"):
        top_nav.go_to_compute()
        compute_page.assert_is_loaded()

    with allure.step("Перейти в раздел «Выдача результата» и подтвердить загрузку раздела"):
        top_nav.go_to_results()
        results_page.assert_is_loaded()


