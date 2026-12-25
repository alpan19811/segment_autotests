"""
Фабрики тестовых данных (payload builders) для API-автотестов платформы «Сегмент».

Зачем нужен файл:
1. Убирает дублирование словарей с телами запросов из тестов и сервисных клиентов.
2. Гарантирует уникальность имён создаваемых сущностей за счёт префикса `autotest_`
   и случайного суффикса — это защищает параллельные потоки (`pytest-xdist`) от коллизий
   и помогает легко отличать тестовые данные на стенде от пользовательских.
"""

from typing import Any
from uuid import uuid4


def unique_name(prefix: str = "item") -> str:
    """
    Генерирует уникальное имя с префиксом `autotest_` (например, `autotest_registry_a1b2c3d4e5`).
    """
    return f"autotest_{prefix}_{uuid4().hex[:10]}"


# --- Блок 1: Тела запросов для реестров ---


def build_registry_create_payload(title: str | None = None) -> dict[str, str]:
    """Формирует тело запроса для создания нового реестра (`POST /api/registries/`)."""
    resolved_title = title or unique_name("registry")
    return {
        "title": resolved_title,
        "registry_display_name": resolved_title,
    }


def build_registry_anketa_payload() -> dict[str, dict[str, Any]]:
    """Формирует валидный набор полей анкеты реестра (`PATCH /api/registries/{uid}/`)."""
    return {
        "anketa": {
            "patients_count": 4,
            "samples_count": 4,
            "tissue": "кровь",
            "molecule": "ДНК",
            "read_type": "paired-end",
            "instrument_model": "Illumina NovaSeq",
            "data_type": "WGS",
            "sample_description": f"Тестовое описание образцов ({unique_name('sample')})",
        }
    }


def build_registry_database_payload() -> dict[str, dict[str, Any]]:
    """
    Формирует тело запроса для добавления базы данных в реестр
    (`POST /api/registries/{registry_uid}/databases/`).
    """
    return {
        "database": {
            "name": unique_name("db"),
            "description": "Автотестовая база данных для проверки E2E-сценария",
            "kind": "genetic",
            "fips_number": f"AT-{uuid4().hex[:8].upper()}",
            "registered_at": "2026-10-01",
            "people_count": 2,
            "size_bytes": 1024,
        }
    }


# --- Блок 2: Тела запросов для загрузки файлов ---


def build_upload_create_payload(
    registry_uid: str,
    *,
    file_name: str,
    file_size: int,
    content_type: str = "application/octet-stream",
    encrypt: bool = False,
) -> dict[str, Any]:
    """Формирует тело запроса для старта сессии загрузки (`POST /api/uploads/`)."""
    return {
        "file_name": file_name,
        "file_size": file_size,
        "content_type": content_type,
        "encrypt": encrypt,
        "registry_id": registry_uid,
        "relative_path": file_name,
        "on_conflict": "reject",
    }


def build_upload_parts_payload(
    etag: str,
    size: int,
    *,
    part_number: int = 1,
) -> dict[str, list[dict[str, Any]]]:
    """
    Формирует список загруженных частей для `parts-recorded/` и `complete/`.
    Убирает обрамляющие кавычки вокруг `ETag`, которые часто возвращает S3-хранилище.
    """
    return {
        "parts": [
            {
                "part_number": part_number,
                "etag": etag.strip('"'),
                "size": size,
            }
        ]
    }


# --- Блок 3: Тела запросов для заявок ---


def build_vm_allocation_payload(os_id: str) -> dict[str, Any]:
    """
    Формирует тело запроса на выделение виртуальной машины
    (`POST /api/vm-allocation-requests/`).
    """
    return {
        "title": unique_name("vm"),
        "description": "Автотестовая заявка на выделение ВМ (E2E API)",
        "cpu": 1,
        "ram_gb": 16,
        "ssd_gb": 250,
        "os_id": os_id,
    }


def build_tool_request_payload(catalog_item_uids: list[str]) -> dict[str, Any]:
    """
    Формирует тело запроса на программные инструменты из каталога
    (`POST /api/tool-requests/`).
    """
    return {
        "title": unique_name("tools"),
        "description": "Автотестовая заявка на инструменты каталога (E2E API)",
        "catalog_item_uids": list(catalog_item_uids),
        "custom_tools": [
            {
                "name": unique_name("custom_tool"),
                "version": "1.0.0",
                "repo_url": "https://example.org",
                "comment": "Тестовый пользовательский инструмент",
            }
        ],
    }
