"""
Вспомогательный модуль для E2E-тестов загрузки различных типов файлов.

Зачем нужен:
Выносит за пределы тестового файла конфигурацию параметризации (`FileScenarioCase`,
`FILE_SCENARIO_CASES`) и переиспользуемую функцию загрузки одного эталонного файла
в реестр (`upload_single_fixture_file`), чтобы сами тесты оставались короткими
и читались как чистый бизнес-сценарий.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from framework.api.registries_client import RegistriesApiClient
from framework.api.uploads_client import UploadsApiClient
from framework.models.payloads import unique_name
from framework.models.uploads import PresignBatchResponse

# Базовая директория с эталонными файлами проекта
FIXTURES_FILES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "files"


# --- Блок 1: Описание параметров и перечень тестовых сценариев ---


@dataclass(frozen=True, slots=True)
class FileScenarioCase:
    """Конфигурация одного параметризованного сценария загрузки файлов в реестр."""

    case_id: str
    title: str
    files_subdir: str
    single_file_name: str | None = None
    encrypt: bool = False
    is_empty: bool = False
    corrupt_md5: bool = False


FILE_SCENARIO_CASES: tuple[FileScenarioCase, ...] = (
    FileScenarioCase(
        case_id="normal_file",
        title="Обычный файл (data.csv) -> В безопасном хранилище",
        files_subdir="normal",
        single_file_name="data.csv",
    ),
    FileScenarioCase(
        case_id="encrypted_file",
        title="Одиночный зашифрованный файл (01_magma_text.txt.enc) -> В безопасном хранилище",
        files_subdir="encrypted",
        single_file_name="01_magma_text.txt.enc",
        encrypt=True,
    ),
    FileScenarioCase(
        case_id="empty_file",
        title="Пустой файл (0 байт, empty.txt) -> В безопасном хранилище",
        files_subdir="empty",
        single_file_name="empty.txt",
        is_empty=True,
    ),
    FileScenarioCase(
        case_id="dirty_file",
        title="Повреждённый («грязный») файл (dirty.csv) -> Блокировка отправки на модерацию",
        files_subdir="dirty",
        single_file_name="dirty.csv",
        corrupt_md5=True,
    ),
    FileScenarioCase(
        case_id="batch_normal_all_formats",
        title="Группа обычных файлов разных расширений (все файлы из normal/) -> В безопасном хранилище",
        files_subdir="normal",
        single_file_name=None,
    ),
    FileScenarioCase(
        case_id="batch_encrypted_all_ciphers",
        title="Группа зашифрованных файлов всех алгоритмов (все 10 файлов из encrypted/) -> В безопасном хранилище",
        files_subdir="encrypted",
        single_file_name=None,
        encrypt=True,
    ),
)


# --- Блок 2: Переиспользуемая функция загрузки одного эталонного файла ---


def upload_single_fixture_file(
    *,
    registry_uid: str,
    file_path: Path,
    uploads_client: UploadsApiClient,
    registries_client: RegistriesApiClient,
    encrypt: bool = False,
    is_empty: bool = False,
    corrupt_md5: bool = False,
) -> str:
    """
    Загружает один эталонный файл в реестр (через S3 multipart или empty complete),
    прикрепляет его к реестру и устанавливает контрольную сумму MD5.
    Возвращает `uid` созданной сессии загрузки.
    """
    raw_bytes = file_path.read_bytes()
    file_size = len(raw_bytes)
    remote_name = f"{unique_name('file')}_{file_path.name}"

    # 1. Создаём сессию загрузки с нужным флагом шифрования (`encrypt`)
    session_resp = uploads_client.create_session(
        registry_uid,
        file_name=remote_name,
        file_size=file_size,
        encrypt=encrypt,
    )
    assert session_resp.status_code == 201, (
        f"Ожидался HTTP 201 при создании сессии для '{file_path.name}', получен {session_resp.status_code}: {session_resp.text}"
    )
    session_uid = str(session_resp.json()["uid"])

    # 2. Завершаем пустой файл (0 байт) без частей либо загружаем непустой файл в S3
    if is_empty or file_size == 0:
        complete_resp = uploads_client.complete_empty_upload(
            session_uid,
            registry_uid=registry_uid,
        )
        assert complete_resp.status_code == 200, (
            f"Ожидался HTTP 200 при завершении пустого файла '{file_path.name}', получен {complete_resp.status_code}"
        )
    else:
        presign_resp = uploads_client.presign_batch(session_uid, [1])
        assert presign_resp.status_code == 200, (
            f"Ожидался HTTP 200 при получении presigned URL для '{file_path.name}', получен {presign_resp.status_code}"
        )
        presigned = PresignBatchResponse.model_validate(presign_resp.json())
        presigned_url = presigned.urls[0].url

        s3_resp = uploads_client.put_to_presigned_url(presigned_url, file_path)
        assert s3_resp.is_success, f"Ожидался успешный ответ S3 при загрузке '{file_path.name}', получен {s3_resp.status_code}"
        etag = s3_resp.headers.get("ETag", "").strip('"')
        assert etag, f"S3 не вернул заголовок ETag для файла '{file_path.name}'"

        record_resp = uploads_client.record_parts(
            session_uid,
            etag=etag,
            size=file_size,
            part_number=1,
        )
        assert record_resp.status_code == 200, (
            f"Ожидался HTTP 200 при фиксации части для '{file_path.name}', получен {record_resp.status_code}"
        )

        complete_resp = uploads_client.complete_upload(
            session_uid,
            etag=etag,
            size=file_size,
            part_number=1,
        )
        assert complete_resp.status_code == 200, (
            f"Ожидался HTTP 200 при завершении загрузки '{file_path.name}', получен {complete_resp.status_code}"
        )

    # 3. Привязываем завершённую сессию загрузки к реестру
    attach_resp = registries_client.add_file(registry_uid, session_uid)
    assert attach_resp.status_code == 200, (
        f"Ожидался HTTP 200 при прикреплении файла '{file_path.name}' к реестру, получен {attach_resp.status_code}"
    )

    # 4. Устанавливаем эталонную или заведомо битую контрольную сумму MD5
    expected_md5 = "0" * 32 if corrupt_md5 else hashlib.md5(raw_bytes).hexdigest()
    md5_resp = uploads_client.set_expected_md5(session_uid, expected_md5)
    assert md5_resp.status_code == 200, (
        f"Ожидался HTTP 200 при установке MD5 для '{file_path.name}', получен {md5_resp.status_code}"
    )

    return session_uid
