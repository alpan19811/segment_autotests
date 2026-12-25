"""
Сервисный API-клиент для загрузки файлов (`/api/uploads/` и `/api/stream/upload`).

Зачем нужен:
Инкапсулирует все шаги многочастной (multipart) и потоковой (stream) загрузки файлов,
а также отмену и удаление временных сессий загрузки при очистке после тестов.
"""

import time
from pathlib import Path
from typing import Any

import allure
import httpx

from framework.api.base_client import BaseApiClient
from framework.config.settings import settings
from framework.models.payloads import (
    build_upload_create_payload,
    build_upload_parts_payload,
)


class UploadsApiClient(BaseApiClient):
    """Клиент для управления сессиями загрузки файлов в платформу «Сегмент»."""

    UPLOADS_PATH = "api/uploads/"
    STREAM_UPLOAD_PATH = "api/stream/upload"

    # --- Блок 1: Многочастная (multipart) загрузка через S3 ---

    @allure.step("Создать сессию загрузки файла {file_name}")
    def create_session(
        self,
        registry_uid: str,
        *,
        file_name: str,
        file_size: int,
        content_type: str = "application/octet-stream",
        encrypt: bool = False,
    ) -> httpx.Response:
        """Создаёт сессию загрузки (`POST /api/uploads/`)."""
        body = build_upload_create_payload(
            registry_uid,
            file_name=file_name,
            file_size=file_size,
            content_type=content_type,
            encrypt=encrypt,
        )
        return self.post(self.UPLOADS_PATH, json_body=body)

    @allure.step("Получить состояние сессии загрузки {upload_uid}")
    def get_session(self, upload_uid: str) -> httpx.Response:
        """Читает статус и счётчики частей сессии загрузки (`GET /api/uploads/{uid}/`)."""
        return self.get(f"{self.UPLOADS_PATH}{upload_uid}/")

    @allure.step("Дождаться завершения обработки файла {upload_uid}")
    def wait_until_completed(
        self,
        upload_uid: str,
        *,
        timeout_sec: float = 10.0,
        poll_interval_sec: float = 0.5,
    ) -> httpx.Response:
        """
        Ожидает перехода сессии загрузки в статус `completed` (`GET /api/uploads/{uid}/`),
        чтобы последующие шаги (шаблон метаданных и отправка на модерацию) не попадали в гонку.
        """
        deadline = time.monotonic() + timeout_sec
        last_response = self.get_session(upload_uid)
        while time.monotonic() < deadline:
            if last_response.status_code == 200 and last_response.json().get("status") == "completed":
                return last_response
            time.sleep(poll_interval_sec)
            last_response = self.get_session(upload_uid)
        return last_response

    @allure.step("Запросить подписанные ссылки (presigned URL) для сессии {upload_uid}")
    def presign_batch(self, upload_uid: str, part_numbers: list[int]) -> httpx.Response:
        """Получает временные S3-ссылки для загрузки частей (`POST /api/uploads/{uid}/presign-batch/`)."""
        return self.post(
            f"{self.UPLOADS_PATH}{upload_uid}/presign-batch/",
            json_body={"part_numbers": list(part_numbers)},
        )

    @allure.step("Зафиксировать загруженную часть в сессии {upload_uid}")
    def record_parts(
        self,
        upload_uid: str,
        *,
        etag: str,
        size: int,
        part_number: int = 1,
    ) -> httpx.Response:
        """Сообщает серверу ETag и размер загруженной в S3 части (`POST /api/uploads/{uid}/parts-recorded/`)."""
        body = build_upload_parts_payload(etag=etag, size=size, part_number=part_number)
        return self.post(f"{self.UPLOADS_PATH}{upload_uid}/parts-recorded/", json_body=body)

    @allure.step("Завершить многочастную загрузку {upload_uid}")
    def complete_upload(
        self,
        upload_uid: str,
        *,
        etag: str,
        size: int,
        part_number: int = 1,
    ) -> httpx.Response:
        """Финализирует сборку файла в хранилище (`POST /api/uploads/{uid}/complete/`)."""
        body = build_upload_parts_payload(etag=etag, size=size, part_number=part_number)
        return self.post(f"{self.UPLOADS_PATH}{upload_uid}/complete/", json_body=body)

    @allure.step("Завершить загрузку пустого файла (0 байт) {upload_uid}")
    def complete_empty_upload(
        self,
        upload_uid: str,
        *,
        registry_uid: str,
    ) -> httpx.Response:
        """Финализирует загрузку файла нулевого размера (`POST /api/uploads/{uid}/complete/` с `parts=[]`)."""
        body: dict[str, Any] = {
            "parts": [],
            "registry_id": registry_uid,
        }
        return self.post(f"{self.UPLOADS_PATH}{upload_uid}/complete/", json_body=body)

    @allure.step("Установить эталонный MD5 для загрузки {upload_uid}")
    def set_expected_md5(self, upload_uid: str, md5_hash: str) -> httpx.Response:
        """Сохраняет эталонную контрольную сумму MD5 файла (`PATCH /api/uploads/{uid}/expected-md5/`)."""
        return self.patch(
            f"{self.UPLOADS_PATH}{upload_uid}/expected-md5/",
            json_body={"md5": md5_hash},
        )

    @allure.step("Отменить незавершённую загрузку {upload_uid}")
    def abort_upload(self, upload_uid: str) -> httpx.Response:
        """Прерывает незавершённую multipart-сессию в S3 (`POST /api/uploads/{uid}/abort/`)."""
        return self.post(f"{self.UPLOADS_PATH}{upload_uid}/abort/", json_body={})

    @allure.step("Удалить сессию загрузки {upload_uid}")
    def delete_session(self, upload_uid: str) -> httpx.Response:
        """Удаляет запись о сессии загрузки (`DELETE /api/uploads/{uid}/`)."""
        return self.delete(f"{self.UPLOADS_PATH}{upload_uid}/")

    # --- Блок 2: Потоковая загрузка (stream upload) ---

    @allure.step("Проверить конфликты имени файла {file_name} в реестре {registry_uid}")
    def check_name_conflicts(
        self,
        registry_uid: str,
        *,
        file_name: str,
        file_size: int,
    ) -> httpx.Response:
        """Проверяет отсутствие дубликатов имени файла (`POST /api/uploads/name-conflicts/`)."""
        body: dict[str, Any] = {
            "registry_id": registry_uid,
            "files": [
                {
                    "file_name": file_name,
                    "file_size": file_size,
                    "relative_path": "",
                }
            ],
        }
        extra_headers: dict[str, str] = {}
        if settings.api_token.strip():
            extra_headers["Authorization"] = f"Token {settings.api_token.strip()}"
        return self.post(
            f"{self.UPLOADS_PATH}name-conflicts/",
            json_body=body,
            headers=extra_headers or None,
        )

    @allure.step("Загрузить файл {file_path} потоково в реестр {registry_uid}")
    def stream_upload(
        self,
        registry_uid: str,
        file_path: Path,
        *,
        content_type: str = "text/plain",
    ) -> httpx.Response:
        """
        Отправляет файл в реестр одним multipart/form-data запросом (`POST /api/stream/upload`).
        Для потоковой загрузки сервер требует сервисный консольный токен (`API_TOKEN`).
        """
        file_size = file_path.stat().st_size
        form_data: dict[str, Any] = {
            "registry_id": registry_uid,
            "file_name": file_path.name,
            "file_size": str(file_size),
            "relative_path": file_path.name,
        }
        # Подставляем токен консольной загрузки, если он задан в `.env` / CI
        extra_headers: dict[str, str] | None = (
            {"Authorization": f"Token {settings.api_token.strip()}"} if settings.api_token.strip() else None
        )
        with file_path.open("rb") as file_stream:
            files_payload = {"file": (file_path.name, file_stream, content_type)}
            return self.post(
                self.STREAM_UPLOAD_PATH,
                data=form_data,
                files=files_payload,
                headers=extra_headers,
            )
