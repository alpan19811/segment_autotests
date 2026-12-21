"""
API E2E-тест жизненного цикла реестра: заполнение анкеты, добавление БД,
потоковая загрузка файла, загрузка метаданных и MD5, модерация и утверждение.

Архитектурный принцип:
Тест объединяет три доменных клиента (`RegistriesApiClient`, `UploadsApiClient`,
`ModerationApiClient`) в единую сквозную цепочку, проверяя как контракты ответов
через Pydantic, так и изменение бизнес-состояния реестра на каждом этапе.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path

import allure
import pytest

from framework.api.moderation_client import ModerationApiClient
from framework.api.registries_client import RegistriesApiClient
from framework.api.uploads_client import UploadsApiClient
from framework.models.payloads import build_registry_anketa_payload, unique_name
from framework.models.registries import ModerationRegistryResponse, RegistryResponse
from framework.models.uploads import NameConflictsResponse

# Размер синтетического текстового файла для потоковой загрузки (в байтах)
STREAM_SAMPLE_SIZE_BYTES = 24576


@allure.epic("Сегмент")
@allure.feature("tests/api/e2e")
@allure.story("Подготовка реестра, потоковая загрузка файла и утверждение модератором")
@allure.title("Полный цикл реестра: анкета, БД, stream-загрузка и утверждение модератором")
@allure.description(
    "Проверяет сквозной бизнес-сценарий работы с реестром: заполнение анкеты, "
    "добавление базы данных, проверку конфликтов имён, потоковую загрузку файла, "
    "фиксацию эталонного MD5 и документа метаданных, отправку реестра на модерацию, "
    "взятие в работу и утверждение модератором."
)
@allure.tag("e2e")
@allure.label("test_type", "API")
@pytest.mark.e2e
def test_registry_stream_upload_and_moderation_e2e(
    registries_api_client: RegistriesApiClient,
    uploads_api_client: UploadsApiClient,
    moderation_api_client: ModerationApiClient,
    temporary_registry_uid: str,
    synthetic_file_factory: Callable[[str, int], Path],
) -> None:
    """
    Проверяет:
    1. Сохранение полей анкеты реестра (`PATCH /api/registries/{uid}/`).
    2. Добавление базы данных в реестр (`POST /api/registries/{registry_uid}/databases/`).
    3. Проверку отсутствия конфликта имён, потоковую загрузку файла (`POST /api/stream/upload`),
       установку эталонной MD5 и загрузку документа метаданных файлов.
    4. Отправку реестра на модерацию (`POST /api/registries/{uid}/submit/`).
    5. Взятие реестра в работу модератором (`POST /api/moderation/registries/take/`).
    6. Утверждение реестра (`POST /api/moderation/registries/{uid}/approve/`) и сохранение
       комментария, модератора и времени утверждения в `GET /api/moderation/registries/{uid}/`.
    """
    anketa_payload = build_registry_anketa_payload()
    sample_file = synthetic_file_factory(f"{unique_name('stream')}.txt", STREAM_SAMPLE_SIZE_BYTES)
    sample_md5 = hashlib.md5(sample_file.read_bytes()).hexdigest()
    approval_comment = f"Утверждено в рамках E2E-проверки ({unique_name('approve')})"

    with allure.step("Заполнить анкету реестра и проверить сохранение значений"):
        patch_resp = registries_api_client.update_registry(
            temporary_registry_uid,
            payload=anketa_payload,
        )
        assert patch_resp.status_code == 200, f"Ожидался HTTP 200 при обновлении анкеты, получен {patch_resp.status_code}"

        get_resp = registries_api_client.get_registry(temporary_registry_uid)
        assert get_resp.status_code == 200, f"Ожидался HTTP 200 при чтении реестра, получен {get_resp.status_code}"
        registry = RegistryResponse.model_validate(get_resp.json())
        assert registry.uid == temporary_registry_uid
        assert registry.anketa is not None, "После обновления анкеты поле anketa осталось пустым"
        for field_name, expected_value in anketa_payload["anketa"].items():
            assert registry.anketa.get(field_name) == expected_value, f"Поле анкеты '{field_name}' не сохранилось в реестре"
        files_count_before = registry.files_count

    with allure.step("Добавить базу данных в реестр"):
        db_resp = registries_api_client.add_database(temporary_registry_uid)
        assert db_resp.status_code == 201, f"Ожидался HTTP 201 при добавлении БД в реестр, получен {db_resp.status_code}"

    with allure.step("Загрузить файл потоково, зафиксировать эталонный MD5 и документ метаданных"):
        conflicts_resp = uploads_api_client.check_name_conflicts(
            temporary_registry_uid,
            file_name=sample_file.name,
            file_size=sample_file.stat().st_size,
        )
        assert conflicts_resp.status_code == 200, (
            f"Ожидался HTTP 200 при проверке конфликтов имён, получен {conflicts_resp.status_code}"
        )
        conflicts_data = NameConflictsResponse.model_validate(conflicts_resp.json())
        assert conflicts_data.has_conflicts is False, "Для уникального имени файла обнаружен ложный конфликт имён"

        stream_resp = uploads_api_client.stream_upload(
            temporary_registry_uid,
            sample_file,
            content_type="text/plain",
        )
        assert stream_resp.is_success, f"Ожидался успешный HTTP 2xx при потоковой загрузке, получен {stream_resp.status_code}"
        stream_payload = stream_resp.json()
        upload_session_uid = str(stream_payload.get("session_uid") or stream_payload.get("uid") or "")
        assert upload_session_uid, "В ответе потоковой загрузки отсутствует идентификатор сессии"

        completed_session_resp = uploads_api_client.wait_until_completed(upload_session_uid)
        assert completed_session_resp.status_code == 200, (
            f"Ожидался HTTP 200 при ожидании завершения загрузки, получен {completed_session_resp.status_code}"
        )
        assert completed_session_resp.json().get("status") == "completed", (
            "Сессия потоковой загрузки не перешла в статус 'completed'"
        )

        md5_resp = uploads_api_client.set_expected_md5(upload_session_uid, sample_md5)
        assert md5_resp.status_code == 200, f"Ожидался HTTP 200 при установке эталонной MD5, получен {md5_resp.status_code}"

        template_resp = registries_api_client.download_metadata_template(temporary_registry_uid)
        assert template_resp.status_code == 200, (
            f"Ожидался HTTP 200 при скачивании шаблона метаданных, получен {template_resp.status_code}"
        )
        assert template_resp.content, "Шаблон документа метаданных вернулся пустым"

        filled_xlsx = registries_api_client.fill_metadata_template_xlsx(template_resp.content)
        metadata_doc_resp = registries_api_client.upload_metadata_document(
            temporary_registry_uid,
            filled_xlsx,
        )
        assert metadata_doc_resp.status_code == 201, (
            f"Ожидался HTTP 201 при загрузке документа метаданных, получен {metadata_doc_resp.status_code}"
        )

        after_upload_resp = registries_api_client.get_registry(temporary_registry_uid)
        assert after_upload_resp.status_code == 200
        registry_after_upload = RegistryResponse.model_validate(after_upload_resp.json())
        assert registry_after_upload.files_count == files_count_before + 1, (
            "Счётчик файлов в реестре не увеличился после потоковой загрузки"
        )

    with allure.step("Отправить реестр на модерацию"):
        submit_resp = registries_api_client.submit_registry(temporary_registry_uid)
        assert submit_resp.status_code == 200, (
            f"Ожидался HTTP 200 при отправке реестра на модерацию, получен {submit_resp.status_code}"
        )

    with allure.step("Взять реестр в работу модератором"):
        take_resp = moderation_api_client.take_registry(temporary_registry_uid)
        assert take_resp.status_code == 200, f"Ожидался HTTP 200 при взятии реестра в работу, получен {take_resp.status_code}"
        taken = ModerationRegistryResponse.model_validate(take_resp.json())
        assert taken.uid == temporary_registry_uid
        assert taken.status == "submitted", f"После взятия в работу ожидался статус 'submitted', получен '{taken.status}'"
        assert taken.workflow_state is not None
        assert taken.workflow_state.current_user_status is not None
        assert taken.workflow_state.current_user_status.code == "submitted"

    with allure.step("Утвердить реестр модератором и проверить итоговое состояние"):
        av_resp = moderation_api_client.mark_files_antivirus_ok(
            temporary_registry_uid,
            [upload_session_uid],
        )
        assert av_resp.status_code == 200, f"Ожидался HTTP 200 при подтверждении антивируса, получен {av_resp.status_code}"

        approve_resp = moderation_api_client.approve_registry(
            temporary_registry_uid,
            comment=approval_comment,
        )

        approved = ModerationRegistryResponse.model_validate(approve_resp.json())
        assert approved.uid == temporary_registry_uid
        assert approved.moderation_comment == approval_comment
        assert approved.moderator is not None and approved.moderator > 0
        assert approved.moderator_username, "В ответе утверждения не заполнено имя модератора"
        assert approved.moderated_at is not None, "В ответе утверждения отсутствует время модерации"
        assert approved.moderated_at.tzinfo is not None, "Метка времени moderated_at должна содержать информацию о часовом поясе"

        final_resp = moderation_api_client.get_moderation_registry(temporary_registry_uid)
        assert final_resp.status_code == 200, f"Ожидался HTTP 200 при чтении карточки модерации, получен {final_resp.status_code}"
        final_state = ModerationRegistryResponse.model_validate(final_resp.json())
        assert final_state.uid == temporary_registry_uid
        assert final_state.moderation_comment == approval_comment
        assert final_state.moderator == approved.moderator
        assert final_state.moderated_at == approved.moderated_at
