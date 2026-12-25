"""
Параметризованный API E2E-тест загрузки различных типов файлов и прохождения
полного жизненного цикла реестра до статуса «В безопасном хранилище».

Архитектурный принцип:
Тест содержит только высокоуровневые шаги бизнес-процесса и проверки состояния.
Конфигурация сценариев и низкоуровневая механика загрузки файлов вынесены
в `tests/api/e2e/file_lifecycle_helpers.py`.
"""

import allure
import pytest

from framework.api.moderation_client import ModerationApiClient
from framework.api.registries_client import RegistriesApiClient
from framework.api.storage_admin_client import StorageAdminApiClient
from framework.api.uploads_client import UploadsApiClient
from framework.models.payloads import build_registry_anketa_payload, unique_name
from framework.models.registries import ModerationRegistryResponse, RegistryResponse
from tests.api.e2e.file_lifecycle_helpers import (
    FILE_SCENARIO_CASES,
    FIXTURES_FILES_DIR,
    FileScenarioCase,
    upload_single_fixture_file,
)


@allure.epic("Сегмент")
@allure.feature("tests/api/e2e")
@allure.story("Загрузка различных типов файлов и прохождение реестра до безопасного хранилища")
@allure.tag("e2e")
@allure.label("test_type", "API")
@pytest.mark.e2e
@pytest.mark.parametrize(
    "case",
    FILE_SCENARIO_CASES,
    ids=[item.case_id for item in FILE_SCENARIO_CASES],
)
def test_registry_file_types_full_lifecycle_e2e(
    case: FileScenarioCase,
    registries_api_client: RegistriesApiClient,
    uploads_api_client: UploadsApiClient,
    moderation_api_client: ModerationApiClient,
    storage_admin_api_client: StorageAdminApiClient,
    temporary_registry_uid: str,
) -> None:
    """
    Проверяет сквозной жизненный цикл реестра для каждого вида файлов:
    1. Заполнение анкеты и добавление базы данных в реестр.
    2. Загрузка одного или группы эталонных файлов, фиксация MD5 и XLSX-метаданных.
    3. Для повреждённого («грязного») файла — проверка блокировки отправки (`HTTP 400`).
    4. Для валидных сценариев — отправка на модерацию, утверждение модератором,
       проверка очереди техподдержки (`pending_storage`), приёмка администратором
       хранилища и проверка финального статуса «В безопасном хранилище» (`in_secure_storage`).
    """
    allure.dynamic.title(case.title)

    # --- Шаг 1: Отбор эталонных файлов для текущего сценария ---
    source_dir = FIXTURES_FILES_DIR / case.files_subdir
    if case.single_file_name is not None:
        target_files = [source_dir / case.single_file_name]
    else:
        target_files = sorted(path for path in source_dir.iterdir() if path.is_file())
    assert target_files, f"Не найдены эталонные файлы в директории {source_dir}"

    # --- Шаг 2: Заполнение анкеты реестра и добавление базы данных ---
    with allure.step("Заполнить анкету реестра и добавить базу данных"):
        patch_resp = registries_api_client.update_registry(
            temporary_registry_uid,
            payload=build_registry_anketa_payload(),
        )
        assert patch_resp.status_code == 200, f"Ожидался HTTP 200 при обновлении анкеты, получен {patch_resp.status_code}"

        db_resp = registries_api_client.add_database(temporary_registry_uid)
        assert db_resp.status_code == 201, f"Ожидался HTTP 201 при добавлении БД, получен {db_resp.status_code}"

    # --- Шаг 3: Загрузка всех файлов сценария, установка MD5 и заполнение XLSX-метаданных ---
    uploaded_session_uids: list[str] = []
    with allure.step(f"Загрузить файлы сценария ({len(target_files)} шт.) и заполнить документ метаданных"):
        for fixture_file in target_files:
            session_uid = upload_single_fixture_file(
                registry_uid=temporary_registry_uid,
                file_path=fixture_file,
                uploads_client=uploads_api_client,
                registries_client=registries_api_client,
                encrypt=case.encrypt,
                is_empty=case.is_empty,
                corrupt_md5=case.corrupt_md5,
            )
            uploaded_session_uids.append(session_uid)

        registry_resp = registries_api_client.get_registry(temporary_registry_uid)
        assert registry_resp.status_code == 200
        registry_state = RegistryResponse.model_validate(registry_resp.json())
        assert registry_state.files_count == len(target_files), (
            f"Ожидалось {len(target_files)} файлов в реестре, фактически: {registry_state.files_count}"
        )

        template_resp = registries_api_client.download_metadata_template(temporary_registry_uid)
        assert template_resp.status_code == 200, (
            f"Ожидался HTTP 200 при скачивании шаблона метаданных, получен {template_resp.status_code}"
        )
        filled_xlsx = registries_api_client.fill_metadata_template_xlsx(template_resp.content)
        metadata_resp = registries_api_client.upload_metadata_document(
            temporary_registry_uid,
            filled_xlsx,
        )
        assert metadata_resp.status_code == 201, (
            f"Ожидался HTTP 201 при загрузке документа метаданных, получен {metadata_resp.status_code}"
        )

    # --- Шаг 4: Отправка реестра на модерацию (ветвление для «грязного» и валидных файлов) ---
    with allure.step("Отправить реестр на модерацию"):
        submit_resp = registries_api_client.submit_registry(temporary_registry_uid)

        if case.corrupt_md5:
            assert submit_resp.status_code == 400, (
                f"Ожидалась блокировка HTTP 400 для повреждённого файла, получен {submit_resp.status_code}"
            )
            error_body = submit_resp.json()
            assert error_body.get("code") == "REGISTRY_SUBMIT_BLOCKED", (
                f"Ожидался код ошибки REGISTRY_SUBMIT_BLOCKED, получен: {error_body}"
            )
            assert "checksum_mismatch" in error_body.get("problems", {}), (
                f"В списке проблем должна быть зафиксирована ошибка checksum_mismatch: {error_body}"
            )
            return

        assert submit_resp.status_code == 200, (
            f"Ожидался HTTP 200 при отправке реестра на модерацию, получен {submit_resp.status_code}: {submit_resp.text}"
        )

    # --- Шаг 5: Этап модератора (взятие в работу, проверка антивируса, утверждение) ---
    with allure.step("Пройти этап модерации и утвердить реестр"):
        take_resp = moderation_api_client.take_registry(temporary_registry_uid)
        assert take_resp.status_code == 200, (
            f"Ожидался HTTP 200 при взятии реестра в работу модератором, получен {take_resp.status_code}"
        )

        av_resp = moderation_api_client.mark_files_antivirus_ok(
            temporary_registry_uid,
            uploaded_session_uids,
        )
        assert av_resp.status_code == 200, (
            f"Ожидался HTTP 200 при подтверждении антивирусной проверки, получен {av_resp.status_code}"
        )

        approve_comment = f"Утверждено модератором ({unique_name('mod_ok')})"
        approve_resp = moderation_api_client.approve_registry(
            temporary_registry_uid,
            comment=approve_comment,
        )
        assert approve_resp.status_code == 200, (
            f"Ожидался HTTP 200 при утверждении реестра модератором, получен {approve_resp.status_code}"
        )
        approved_state = ModerationRegistryResponse.model_validate(approve_resp.json())
        assert approved_state.moderation_comment == approve_comment

    # --- Шаг 6: Этап технической поддержки (проверка поступления в очередь размещения) ---
    with allure.step("Проверить поступление реестра в очередь технической поддержки"):
        support_resp = storage_admin_api_client.get_support_registry(temporary_registry_uid)
        assert support_resp.status_code == 200, (
            f"Ожидался HTTP 200 при проверке реестра в техподдержке, получен {support_resp.status_code}"
        )
        support_status = support_resp.json().get("status")
        assert support_status == "pending_storage", (
            f"На этапе техподдержки ожидался статус 'pending_storage', получен '{support_status}'"
        )

    # --- Шаг 7: Этап администратора хранилища (перевод в статус «В безопасном хранилище») ---
    with allure.step("Принять реестр администратором хранилища и проверить статус «В безопасном хранилище»"):
        accept_resp = storage_admin_api_client.accept_to_secure_storage(temporary_registry_uid)
        assert accept_resp.status_code == 200, (
            f"Ожидался HTTP 200 при переводе реестра в безопасное хранилище,"
            f" получен {accept_resp.status_code}: {accept_resp.text}"
        )

        workflow_resp = storage_admin_api_client.get_workflow_state(temporary_registry_uid)
        assert workflow_resp.status_code == 200, (
            f"Ожидался HTTP 200 при чтении workflow реестра, получен {workflow_resp.status_code}"
        )
        current_status = workflow_resp.json().get("current_user_status") or {}
        assert current_status.get("code") == "in_secure_storage", (
            f"Ожидался финальный статус 'in_secure_storage', получен: {current_status}"
        )
        assert current_status.get("is_final") is True, (
            f"Статус 'in_secure_storage' должен иметь признак is_final=True: {current_status}"
        )
