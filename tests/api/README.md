# API-автотесты (`tests/api`)

Документация API-части фреймворка на базе HTTPX и Pydantic v2. Пополняется по мере добавления новых сервисных клиентов, моделей контрактов и тестов.

## Настройка и переменные API

По умолчанию API-тесты авторизуются автоматически по логину и паролю (`TEST_USER_LOGIN` и `TEST_USER_PASSWORD` из корневого `.env`), получая `Bearer`-токен на 12 часов через `POST /api/auth/login`. Ручное копирование кук из браузера не требуется.

Дополнительные переменные окружения API в локальном `.env`:

- `API_TOKEN` - сервисный токен консольной загрузки (`segment_...`) для эндпоинтов потоковой загрузки `/api/stream/upload` и проверки конфликтов имён `/api/uploads/name-conflicts/` (по умолчанию пустая строка).
- `VM_DEFAULT_OS_ID` - идентификатор образа ОС для заявки на ВМ (если поле пустое, фикстура автоматически запрашивает актуальный `default_id` с сервера).
- `API_SESSION_COOKIE` и `API_CSRF_TOKEN` - резервный вход по браузерным кукам `sessionid` и `csrftoken` (используется только если на целевом стенде отключён вход по паролю).


## Правила API-слоя

- В файлах `tests/api/` нет сырых URL-путей, ручной сборки заголовков и прямых вызовов `httpx` — тест вызывает только методы сервисных клиентов и фабрики тестовых данных.
- Схемы ответов сервера валидируются через Pydantic-модели (`framework/models/`), а бизнес-состояние (статусы, счётчики, сохранение полей) проверяется явными `assert` в тесте.
- Все создаваемые тестовые сущности получают уникальный префикс `autotest_` (`unique_name`), чтобы избежать коллизий при параллельном запуске (`pytest -n auto`).
- Разметка Allure ставится прямо над тестом по стандарту проекта: `epic`, `feature` (путь директории), `story`, `title`, `description`, `tag`, `label("test_type", "API")` и шаги `with allure.step(...)`.

## Как работает `tests/api/conftest.py`

- Одна проверка сессии на весь прогон (`verified_api_auth_context`, `scope="session"`): собирает заголовки из `.env` / GitLab CI и один раз проверяет активность сессии через `GET /api/auth/status`.
- Изолированные клиенты на сессию (`registries_api_client`, `uploads_api_client`, `moderation_api_client`, `requests_api_client`, `storage_admin_api_client`): переиспользуют общую авторизацию и гарантированно закрывают сетевые соединения после завершения прогона.
- Гарантированная очистка (`yield`-фикстуры `temporary_registry_uid` и `tracked_upload_session`): удаляют временный реестр и отменяют/удаляют сессию загрузки в блоке `teardown` даже при падении теста.
- Генератор временных файлов (`synthetic_file_factory`): создаёт синтетические файлы нужного размера во временном каталоге `tmp_path` без хранения тестовых бинарников в Git.
- Динамический подбор справочных значений (`active_catalog_item_uid`, `resolved_vm_os_id`): находят активный инструмент в каталоге и актуальный ID образа ОС напрямую с сервера без жёсткой привязки к зашитым ID.

## Текущие модули

### База, авторизация и модели (`framework/`)

- `framework/auth/session.py` (`ApiAuthContext`, `build_api_auth_context`, `mask_headers`) - сборка заголовков авторизации и маскирование чувствительных данных перед записью в Allure.
- `framework/api/base_client.py` (`BaseApiClient`) - базовый HTTP-клиент (`get`, `post`, `patch`, `delete`, `put_to_presigned_url`) с автоматической привязкой сессии и обезличенными вложениями запросов/ответов в Allure.
- `framework/models/common.py` (`ApiResponseModel`, `PaginatedResponse`) - базовые Pydantic-настройки и универсальная обёртка пагинации DRF (Django REST Framework).
- `framework/models/auth.py`, `registries.py`, `uploads.py`, `requests.py` - модели контрактов ответов для всех проверяемых эндпоинтов.
- `framework/models/payloads.py` (`unique_name`, `build_registry_*`, `build_upload_*`, `build_vm_allocation_payload`, `build_tool_request_payload`) - фабрики уникальных тел запросов.

### Сервисные клиенты (`framework/api/`)

- `auth_client.py` (`AuthApiClient`) — проверка статуса сессии (`get_status`).
- `registries_client.py` (`RegistriesApiClient`) — работа с реестрами, БД, файлами, шаблоном и документом метаданных XLSX со случайным уникальным `sample_id` на строку (`create_registry`, `get_registry`, `update_registry`, `add_database`, `add_file`, `download_metadata_template`, `fill_metadata_template_xlsx`, `upload_metadata_document`, `submit_registry`, `delete_registry`).
- `uploads_client.py` (`UploadsApiClient`) — чанковая (multipart) и потоковая (stream) загрузка файлов, включая зашифрованные (`encrypt=True`) и пустые файлы нулевого размера (`complete_empty_upload`) (`create_session`, `get_session`, `wait_until_completed`, `presign_batch`, `record_parts`, `complete_upload`, `complete_empty_upload`, `set_expected_md5`, `abort_upload`, `delete_session`, `check_name_conflicts`, `stream_upload`).
- `moderation_client.py` (`ModerationApiClient`) — операции модератора (`take_registry`, `mark_files_antivirus_ok`, `approve_registry`, `get_moderation_registry`).
- `storage_admin_client.py` (`StorageAdminApiClient`) — операции технической поддержки и администратора хранилища для перевода реестра в безопасное хранилище (`get_support_registry`, `accept_to_secure_storage`, `get_storage_admin_registry`, `get_workflow_state`).
- `requests_client.py` (`RequestsApiClient`) — справочники и подача заявок (`get_vm_allocation_modal`, `get_tool_catalog_page`, `create_vm_allocation_request`, `create_tool_request`).

### Тесты (`tests/api/e2e/`)

- `test_multipart_upload_e2e.py` (`test_multipart_upload_and_attach_to_registry_e2e`) — маркер `e2e`; проверяет создание сессии загрузки, получение `presigned URL`, передачу файла в S3, фиксацию части, завершение загрузки и прикрепление файла к реестру.
- `test_registry_moderation_e2e.py` (`test_registry_stream_upload_and_moderation_e2e`) — маркер `e2e`; проверяет заполнение анкеты, добавление БД, потоковую загрузку, установку эталонного MD5, заполнение XLSX-документа метаданных, отправку на модерацию, взятие в работу, подтверждение антивируса и утверждение модератором.
- `test_resource_requests_e2e.py` (`test_create_vm_allocation_request_e2e`, `test_create_tool_request_e2e`) — маркер `e2e`; проверяет подачу заявок на выделение виртуальной машины и программные инструменты из каталога.
- `file_lifecycle_helpers.py` и `test_registry_file_types_e2e.py` (`test_registry_file_types_full_lifecycle_e2e`) — маркер `e2e`; параметризованные сквозные тесты загрузки эталонных файлов из `tests/api/fixtures/files/` (обычный, зашифрованный, пустой `0` байт, повреждённый с неверным MD5, группа из 33 файлов разных расширений и группа из 10 зашифрованных файлов разных алгоритмов) с полным прохождением реестра до статуса «В безопасном хранилище» (`in_secure_storage`).


## Команды API-запуска

- `pytest tests/api/e2e/` — запуск всех сквозных E2E-тестов API.
- `pytest tests/api -m e2e -n auto` — параллельный прогон по всем ядрам CPU (параллельный запуск тестов в несколько потоков).
- `pytest -s tests/api/e2e/test_multipart_upload_e2e.py` — локальный запуск одного сценария с выводом в консоль.
