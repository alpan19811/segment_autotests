"""
Page Object страницы авторизации.

Зачем нужен:
Инкапсулирует логику входа по логину и паролю. Используется один раз в начале тестовой
сессии внутри фикстуры `authenticated_storage_state` (`tests/ui/conftest.py`), чтобы
сохранить снимок авторизованной сессии (`storage_state`) для всех последующих тестов
и не тратить время на повторный вход перед каждым сценарием.
"""

from playwright.sync_api import expect

from framework.ui.base_page import BasePage


# Наследование от `BasePage` даёт доступ к `self.page`, `self.base_url` и методу `self.open`
class LoginPage(BasePage):
    """Страница входа в систему «Сегмент»."""

    def login_by_credentials(self, login: str, password: str) -> None:
        """
        Выполняет вход через вкладку «Вход по логину» и дожидается перехода в систему.
        Учётные данные передаются параметрами из настроек `.env` / CI и не хранятся в коде.
        """
        self.open("/login?next=/")
        # Переключаем форму на вход по логину и паролю вместо альтернативного способа входа
        self.page.get_by_role("tab", name="Вход по логину").click()

        # `.fill(...)` очищает поле ввода и сразу вставляет значение целиком (быстрее и надёжнее посимвольного ввода)
        self.page.get_by_role("textbox", name="Логин").fill(login)
        self.page.get_by_role("textbox", name="Пароль").fill(password)
        self.page.get_by_role("button", name="Войти").click()

        # Инвертированная Web-First Assertion: ждём, пока браузер покинет страницу логина
        expect(self.page).not_to_have_url(f"{self.base_url}/login?next=/")


