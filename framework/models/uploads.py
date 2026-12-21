"""
Pydantic-модели для проверки ответов API в домене «Загрузка файлов».

Зачем нужен файл:
Валидирует структуру JSON-ответов на каждом этапе загрузки файла:
1. Создание и отслеживание статуса сессии (`UploadSessionResponse`).
2. Получение временных подписанных ссылок S3 (`PresignBatchResponse`).
3. Завершение многочастной загрузки (`UploadCompleteResponse`).
4. Проверка конфликтов имён перед потоковой загрузкой (`NameConflictsResponse`).
"""

from typing import Any

from framework.models.common import ApiResponseModel


class UploadSessionResponse(ApiResponseModel):
    """
    Модель ответа для операций с сессией загрузки:
    - создание (`POST /api/uploads/`);
    - чтение состояния (`GET /api/uploads/{uid}/`);
    - фиксация загруженных частей (`POST /api/uploads/{uid}/parts-recorded/`).
    """

    uid: str
    file_name: str
    file_size: int
    status: str
    chunk_size: int
    total_parts: int
    uploaded_parts: int
    progress_percent: float = 0.0
    s3_key: str | None = None
    s3_upload_id: str | None = None
    registry: str | None = None


class PresignedPartUrl(ApiResponseModel):
    """Одна временная подписанная ссылка S3 для конкретной части файла (`part_number`)."""

    part_number: int
    url: str


class PresignBatchResponse(ApiResponseModel):
    """Модель ответа на запрос пакета подписанных ссылок (`POST /api/uploads/{uid}/presign-batch/`)."""

    urls: list[PresignedPartUrl]


class UploadCompleteResponse(ApiResponseModel):
    """Модель ответа на завершение multipart-загрузки (`POST /api/uploads/{uid}/complete/`)."""

    session_id: str
    file_size: int
    s3_key: str
    etag: str


class NameConflictsResponse(ApiResponseModel):
    """Модель ответа проверки конфликтов имён файлов (`POST /api/uploads/name-conflicts/`)."""

    has_conflicts: bool = False
    conflicts: list[dict[str, Any]] = []


class PartsRecordedResponse(ApiResponseModel):
    """Модель ответа на фиксацию загруженных частей (`POST /api/uploads/{uid}/parts-recorded/`)."""

    uploaded_parts: int
    total_parts: int
    progress_percent: float = 0.0
