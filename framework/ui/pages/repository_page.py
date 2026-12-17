"""
Page Object раздела «Репозиторий».

Описывает проверки открытия раздела и работу интерактивных кнопок создания заявок.
Инкапсулирует локаторы кнопок и проверки состояния диалогов, чтобы тесты вызывали
только высокоуровневые действия без прямой работы с разметкой страницы.
"""

from playwright.sync_api import expect

from framework.ui.base_page import BasePage


# Наследование от `BasePage` даёт доступ к `self.page`, `assert_section_opened`
# и общему свойству `self.dialog_close_button`
class RepositoryPage(BasePage):
    """Страница раздела «Репозиторий»."""

    def assert_is_loaded(self) -> None:
        """
        Проверяет, что раздел «Репозиторий» открыт и основные кнопки действий доступны.
        Подстрока `/repositor` матчится через регулярное выражение в `assert_section_opened`
        (устойчиво к вариантам `/repository`, `/repositories` и query-параметрам).
        """
        self.assert_section_opened(section_title="Репозиторий", expected_url_part="/repositor")
        # `get_by_role("button", name=...)` ищет кнопку по ARIA-роли и видимому тексту;
        # `expect(...).to_be_visible()` использует автоожидание вместо жёстких пауз
        expect(
            self.page.get_by_role("button", name="Заявка на выделение вычислительных мощностей")
        ).to_be_visible()

    def open_and_close_compute_allocation_modal(self) -> None:
        """
        Открывает модальное окно заявки на вычислительные мощности и закрывает его.
        Форма не отправляется, поэтому метод безопасен для запуска на любом стенде.
        """
        self.page.get_by_role("button", name="Заявка на выделение вычислительных мощностей").click()
        # `self.dialog_close_button` — `@property` из `BasePage` (вызывается без скобок)
        expect(self.dialog_close_button).to_be_visible()

        self.dialog_close_button.click()
        # Подтверждаем полное скрытие окна, чтобы оно не перекрывало следующие клики
        expect(self.dialog_close_button).to_be_hidden()

    def open_and_close_new_tool_modal(self) -> None:
        """
        Открывает модальное окно заявки на новый инструмент и закрывает его.
        Парная проверка `to_be_visible` -> `to_be_hidden` подтверждает полный цикл диалога.
        """
        self.page.get_by_role("button", name="Заявка на новый инструмент").click()
        expect(self.dialog_close_button).to_be_visible()

        self.dialog_close_button.click()
        expect(self.dialog_close_button).to_be_hidden()

