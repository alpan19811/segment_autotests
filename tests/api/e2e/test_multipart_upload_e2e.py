"""
API E2E-тест многочастной (multipart) загрузки файла в S3 и прикрепления его к реестру.

Архитектурный принцип (аналогично UI-тестам проекта):
Тест описывает только последовательность бизнес-шагов сценария. Все URL эндпоинтов,
сборка тел запросов, заголовки сессии, логирование в Allure и очистка временных
сущностей инкапсулированы внутри `framework/api/`, `framework/models/` и `tests/api/conftest.py`.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import allure
import pytest

from framework.api.registries_client import RegistriesApiClient
from framework.api.uploads_client import UploadsApiClient
from framework.models.payloads import unique_name
from framework.models.registries import RegistryAddFileResponse, RegistryResponse
from framework.models.uploads import (
    PartsRecordedResponse,
    PresignBatchResponse,
    UploadCompleteResponse,
    UploadSessionResponse,
)

# Размер синтетического тестового файла (в байтах): умещается в одну часть multipart-загрузки
MULTIPART_SAMPLE_SIZE_BYTES = 16384


@allure.epic("Сегмент")
@allure.feature("tests/api/e2e")
@allure.story("Multipart-загрузка файла в хранилище и прикрепление к реестру")
@allure.title("Полный цикл multipart-загрузки файла в S3 и добавления в реестр")
@allure.description(
    "Проверяет сквозной сценарий загрузки файла по частям: создание сессии загрузки, "
    "получение подписанной ссылки S3, прямую передачу содержимого файла, фиксацию части, "
    "завершение сессии и увеличение счётчика файлов в целевом реестре."
)
@allure.tag("e2e")
@allure.label("test_type", "API")
@pytest.mark.e2e
def test_multipart_upload_and_attach_to_registry_e2e(
    uploads_api_client: UploadsApiClient,
    registries_api_client: RegistriesApiClient,
    temporary_registry_uid: str,
    tracked_upload_session: dict[str, Any],
    synthetic_file_factory: Callable[[str, int], Path],
) -> None:
    """
    Проверяет:
    1. Создание сессии multipart-загрузки (`POST /api/uploads/`) и её начальное состояние.
    2. Получение временной подписанной ссылки (`POST /api/uploads/{uid}/presign-batch/`).
    3. Прямую загрузку бинарного содержимого в S3 по presigned URL и получение `ETag`.
    4. Фиксацию загруженной части (`POST /api/uploads/{uid}/parts-recorded/`).
    5. Завершение загрузки (`POST /api/uploads/{uid}/complete/`).
    6. Прикрепление завершённого файла к реестру (`POST /api/registries/{uid}/add-file/`)
       и фактическое увеличение `files_count` в карточке реестра.
    """
    # Создаём уникальный синтетический файл во временном каталоге текущего теста
    sample_file = synthetic_file_factory(f"{unique_name('multipart')}.bin", MULTIPART_SAMPLE_SIZE_BYTES)
    file_size = sample_file.stat().st_size

    with allure.step("Создать сессию multipart-загрузки и проверить исходное состояние реестра"):
        registry_before_resp = registries_api_client.get_registry(temporary_registry_uid)
        assert registry_before_resp.status_code == 200, (
            f"Ожидался HTTP 200 при чтении реестра, получен {registry_before_resp.status_code}"
        )
        registry_before = RegistryResponse.model_validate(registry_before_resp.json())

        create_resp = uploads_api_client.create_session(
            temporary_registry_uid,
            file_name=sample_file.name,
            file_size=file_size,
            content_type="application/octet-stream",
        )
        assert create_resp.status_code == 201, (
            f"Ожидался HTTP 201 при создании сессии загрузки, получен {create_resp.status_code}"
        )
        session = UploadSessionResponse.model_validate(create_resp.json())
        # Сразу регистрируем UID сессии в фикстуре очистки, чтобы она удалилась при любом исходе
        tracked_upload_session["uid"] = session.uid

        assert session.file_name == sample_file.name
        assert session.file_size == file_size
        assert session.status == "in_progress"
        assert session.total_parts == 1
        assert session.uploaded_parts == 0
        assert session.chunk_size >= file_size

    with allure.step("Запросить подписанную ссылку (presigned URL) для первой части"):
        presign_resp = uploads_api_client.presign_batch(session.uid, part_numbers=[1])
        assert presign_resp.status_code == 200, (
            f"Ожидался HTTP 200 при получении presigned URL, получен {presign_resp.status_code}"
        )
        presigned = PresignBatchResponse.model_validate(presign_resp.json())
        assert len(presigned.urls) == 1
        assert presigned.urls[0].part_number == 1
        signed_url = presigned.urls[0].url

    with allure.step("Загрузить содержимое файла напрямую в S3-хранилище"):
        s3_resp = uploads_api_client.put_to_presigned_url(
            signed_url,
            sample_file,
            content_type="application/octet-stream",
        )
        assert s3_resp.is_success, f"Ожидался успешный HTTP 2xx от хранилища S3, получен {s3_resp.status_code}"
        assert not s3_resp.content, "Ответ S3 на PUT-загрузку части должен иметь пустое тело"
        etag = s3_resp.headers.get("etag", "").strip()
        assert etag.strip('"'), "Хранилище S3 не вернуло заголовок ETag загруженной части"

    with allure.step("Зафиксировать загруженную часть в сессии"):
        recorded_resp = uploads_api_client.record_parts(
            session.uid,
            etag=etag,
            size=file_size,
            part_number=1,
        )
        assert recorded_resp.status_code == 200, f"Ожидался HTTP 200 при фиксации части, получен {recorded_resp.status_code}"
        recorded_session = PartsRecordedResponse.model_validate(recorded_resp.json())
        assert recorded_session.uploaded_parts == 1
        assert recorded_session.total_parts == 1

    with allure.step("Завершить многочастную загрузку"):
        complete_resp = uploads_api_client.complete_upload(
            session.uid,
            etag=etag,
            size=file_size,
            part_number=1,
        )
        assert complete_resp.status_code == 200, f"Ожидался HTTP 200 при завершении загрузки, получен {complete_resp.status_code}"
        # Отмечаем сессию завершённой, чтобы фикстура очистки не вызывала `abort()`
        tracked_upload_session["completed"] = True
        completed = UploadCompleteResponse.model_validate(complete_resp.json())
        assert completed.session_id == session.uid
        assert completed.file_size == file_size
        assert completed.s3_key == session.s3_key
        assert completed.etag, "В ответе завершения загрузки отсутствует ETag объекта"

    with allure.step("Прикрепить файл к реестру и подтвердить увеличение счётчика файлов"):
        attach_resp = registries_api_client.add_file(temporary_registry_uid, session.uid)
        assert attach_resp.status_code == 200, (
            f"Ожидался HTTP 200 при добавлении файла в реестр, получен {attach_resp.status_code}"
        )
        attach_result = RegistryAddFileResponse.model_validate(attach_resp.json())
        assert attach_result.message == "File added to registry"

        registry_after_resp = registries_api_client.get_registry(temporary_registry_uid)
        assert registry_after_resp.status_code == 200, (
            f"Ожидался HTTP 200 при повторном чтении реестра, получен {registry_after_resp.status_code}"
        )
        registry_after = RegistryResponse.model_validate(registry_after_resp.json())
        assert registry_after.uid == temporary_registry_uid
        assert registry_after.files_count == registry_before.files_count + 1, (
            "Счётчик файлов в реестре не увеличился после прикрепления загруженного файла"
        )
