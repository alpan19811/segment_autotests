"""
Базовый класс Page Object (BasePage).

Зачем нужен:
Все страницы приложения наследуются от `BasePage`. Сюда выносятся общие методы работы
с браузером и повторяющиеся элементы интерфейса (навигационная цепочка, закрытие
модальных окон), чтобы не дублировать этот код в каждом классе страницы.
"""

import re

from playwright.sync_api import Locator, Page, expect


class BasePage:
    """Базовый класс для всех страниц приложения «Сегмент»."""

    def __init__(self, page: Page, base_url: str) -> None:
        self.page = page
        # `.rstrip("/")` срезает завершающий слэш, чтобы при склейке путей не появлялось `//`
        self.base_url = base_url.rstrip("/")

    def open(self, path: str = "/") -> None:
        """
        Открывает относительный путь от базового URL стенда.
        Если вызвать `open()` без аргументов, откроется корневая страница `/`.
        """
        # `.lstrip("/")` убирает ведущий слэш у `path`, гарантируя ровно один `/` между доменом и путём
        target = f"{self.base_url}/{path.lstrip('/')}"
        # `domcontentloaded` завершает ожидание после разбора HTML, не задерживаясь на тяжёлых ресурсах
        self.page.goto(target, wait_until="domcontentloaded")

    def assert_section_opened(self, section_title: str, expected_url_part: str) -> None:
        """
        Комплексно подтверждает, что открылся именно целевой раздел приложения:
        1. Проверяет, что в адресной строке браузера появился ожидаемый путь (`expected_url_part`).
        2. Проверяет, что в навигационной цепочке (хлебных крошках) отображается название раздела.
        """
        # `re.escape` экранирует спецсимволы в подстроке, а `.*` допускает любые символы до и после неё
        expect(self.page).to_have_url(re.compile(rf".*{re.escape(expected_url_part)}.*"))

        # Поиск сужен до блока `<nav aria-label="Навигационная цепочка">`;
        # `exact=True` исключает частичное совпадение (например, «Загрузка» и «Загрузка файлов»)
        breadcrumb = self.page.get_by_role("navigation", name="Навигационная цепочка").get_by_text(
            section_title, exact=True
        )
        expect(breadcrumb).to_be_visible()

    @property
    def dialog_close_button(self) -> Locator:
        """
        Общая кнопка закрытия модальных диалогов.
        Декоратор `@property` позволяет обращаться к ней без скобок (`self.dialog_close_button`),
        при этом Playwright заново вычисляет локатор под текущее состояние DOM при каждом обращении.
        """
        return self.page.get_by_role("button", name="Закрыть")


