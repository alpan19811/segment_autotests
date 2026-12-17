"""
Page Object раздела «Загрузка».

Описывает переключение внутренних вкладок раздела («Добавить файлы», «Реестры», «Файлы»)
и подтверждение загрузки их контента. Инкапсулирует локаторы, проверки URL и ожидания
рендера, чтобы тесты вызывали только понятные пользовательские действия.
"""

import re

from playwright.sync_api import expect

from framework.ui.base_page import BasePage


# Наследование от `BasePage` даёт доступ к `self.page`, `self.base_url` и `assert_section_opened`
class UploadPage(BasePage):
    """Страница раздела «Загрузка» (открывается на корневом пути `/`)."""

    def assert_is_loaded(self) -> None:
        """
        Проверяет, что раздел «Загрузка» успешно открыт.
        Комбинирует точную проверку корневого URL, навигационной цепочки («хлебных крошек»)
        и видимости заголовка рабочей области.
        """
        expect(self.page).to_have_url(f"{self.base_url}/")
        self.assert_section_opened(section_title="Загрузка", expected_url_part="/")
        expect(self.page.get_by_role("heading", name="Загрузка файлов")).to_be_visible()

    def open_registries_tab(self) -> None:
        """
        Переключается на вкладку «Реестры» и дожидается полной загрузки страницы.
        Поиск сужен до контейнера `tablist`, чтобы не зацепить одноимённые ссылки вне вкладок.
        """
        self.page.get_by_role("tablist").get_by_role("link", name="Реестры").click()

        # `.*` в регулярном выражении допускает любые символы до и после `/registries` (включая query-параметры)
        expect(self.page).to_have_url(re.compile(r".*/registries.*"))
        expect(self.page.get_by_role("heading", name="Мои реестры")).to_be_visible()
        # Ждём затишья фоновых сетевых запросов (500 мс без активности), чтобы JS-роутер был готов к следующему клику
        self.page.wait_for_load_state("networkidle")

    def open_files_tab(self) -> None:
        """
        Переключается на вкладку «Файлы» и проверяет URL + уникальный заголовок.
        `exact=True` обязателен: без него подстрока «Файлы» совпадёт также с соседней вкладкой «Добавить файлы».
        """
        files_tab = self.page.get_by_role("tablist").get_by_role("link", name="Файлы", exact=True)
        # Менеджер контекста `with` ставит ожидание перехода до клика и гарантированно ждёт его завершения после клика
        with self.page.expect_navigation(url=re.compile(r".*/files.*")):
            files_tab.click()

        expect(self.page.get_by_role("heading", name="Мои файлы")).to_be_visible()













