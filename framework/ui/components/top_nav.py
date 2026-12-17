"""
Компонент верхней панели навигации (Component Object).

Зачем вынесен отдельно от страниц:
Верхнее меню (шапка сайта) — это сквозной блок, который присутствует на каждой странице.
Выделение таких блоков в `framework/ui/components/` избавляет нас от необходимости
прописывать кнопки меню в каждом классе страницы: при изменении шапки правится один файл.
"""

from playwright.sync_api import Page


# Класс не наследуется от `BasePage`, так как шапка не открывает URL напрямую через `open()`,
# а только кликает по ссылкам в уже загруженной вкладке браузера
class TopNavComponent:
    """Верхняя панель переключения между основными разделами платформы."""

    def __init__(self, page: Page) -> None:
        # Сохраняем переданную вкладку браузера (`base_url` здесь не требуется)
        self.page = page

    # Доступное имя каждой ссылки (`upload_file`, `database`, `analytics`, `assignment_turned_in`)
    # формируется из текстового идентификатора иконки Material Icons внутри тега `<a>`
    def go_to_upload(self) -> None:
        """Переход в раздел «Загрузка» (иконка upload_file)."""
        self.page.get_by_role("link", name="upload_file").click()

    def go_to_repository(self) -> None:
        """Переход в раздел «Репозиторий» (иконка database)."""
        self.page.get_by_role("link", name="database").click()

    def go_to_compute(self) -> None:
        """Переход в раздел «Вычисления» (иконка analytics)."""
        self.page.get_by_role("link", name="analytics").click()

    def go_to_results(self) -> None:
        """Переход в раздел «Выдача результата» (иконка assignment_turned_in)."""
        self.page.get_by_role("link", name="assignment_turned_in").click()



