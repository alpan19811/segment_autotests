# UI-автотесты (`tests/ui`)

Документация UI-части фреймворка на базе Playwright. Пополняется по мере добавления новых страниц, компонентов и тестов.

## Установка браузера и переменные UI

После шагов из корневого `README.md` установите браузер Chromium:

playwright install chromium

Переменные окружения UI:

- `UI_BROWSER` — браузер для одиночного запуска (по умолчанию `chromium`).
- `UI_VIEWPORT_WIDTH` — ширина окна браузера по умолчанию (`1376`).
- `UI_VIEWPORT_HEIGHT` — высота окна браузера по умолчанию (`768`).
- `UI_HEADLESS` — запуск без графического окна (по умолчанию `true`).

## Правила UI-слоя

- В файлах `tests/ui/` нет локаторов и прямых вызовов `page.get_by_role(...)` - тест вызывает только методы страниц и компонентов.
- Элементы ищутся по ролям и видимому тексту (`get_by_role`, `get_by_text`);
- Ожидания строятся через `expect(...)`, `expect_navigation(...)` и `wait_for_load_state("networkidle")` без жёстких пауз.
- Разметка Allure ставится прямо над тестом по стандарту проекта: `epic`, `feature` (путь директории), `story`, `title`, `description`, `tag`, `label("test_type", "UI")` и шаги `with allure.step(...)`.

## Как работает `tests/ui/conftest.py`

- Один вход на весь прогон (`authenticated_storage_state`, `scope="session"`): проверяет, что заданы логин и пароль, один раз входит через `LoginPage.login_by_credentials()` и сохраняет снимок сессии (`storage_state`) в оперативной памяти без записи секретов на диск.
- Чистый браузер на каждый тест (`auth_page`): создаёт новый `BrowserContext` с готовой сессией и нужным размером окна.
- Карточка онбординга: `page.add_locator_handler` закрывает только `.start-here-card__close` при перекрытии клика и не мешает модальным окнам заявок.
- Матрица разрешений (`--ui-matrix`): без флага тест идёт 1 раз на разрешении из `.env` (`1376x768`); с флагом `--ui-matrix` — 4 раза по `ALL_VIEWPORTS` (`1536x864`, `1376x768`, `1280x720`, `1024x768`).
- Артефакты при падении: хук `pytest_runtest_makereport` сохраняет итог фазы `call`; если тест упал, `auth_page` прикрепляет к Allure полный PNG-скриншот и архив `reports/trace_<имя_теста>.zip`.

## Текущие модули

### База и компоненты

- `framework/ui/base_page.py` (`BasePage`) — `open()`, `assert_section_opened()` (проверка URL и навигационной цепочки), свойство `dialog_close_button`.
- `framework/ui/components/top_nav.py` (`TopNavComponent`) — переходы по верхнему меню (`go_to_upload`, `go_to_repository`, `go_to_compute`, `go_to_results`).

### Страницы (`framework/ui/pages/`)

- `login_page.py` (`LoginPage`) — вход через вкладку «Вход по логину» (`login_by_credentials`).
- `upload_page.py` (`UploadPage`) — раздел «Загрузка» (`/`), вкладки «Реестры» (`/registries`) и «Файлы» (`/files`).
- `repository_page.py` (`RepositoryPage`) — раздел «Репозиторий» (`/repository`), открытие и закрытие модальных окон заявок на вычислительные мощности и новый инструмент.
- `compute_page.py` (`ComputePage`) — раздел «Вычисления» (`/compute`).
- `results_page.py` (`ResultsPage`) — раздел «Выдача результата» (`/results`).

### Тесты

- `tests/ui/smoke/test_main_navigator_smoke.py` (`test_main_sections_and_interactive_elements_smoke`) — маркеры `smoke` и `prod_safe`; проверяет переход по 4 основным разделам, 
- переключение вкладок в «Загрузке» и открытие/закрытие модальных окон в «Репозитории».

## Команды UI-запуска

- `pytest tests/ui/smoke/test_main_navigator_smoke.py --headed` — локальный запуск с видимым окном браузера (1 разрешение из `.env`).
- `pytest tests/ui/smoke/test_main_navigator_smoke.py --ui-matrix` — прогон по полной матрице разрешений (4 запуска).
- `playwright show-trace reports/trace_<имя_теста>.zip` — просмотр трассировки упавшего теста.
