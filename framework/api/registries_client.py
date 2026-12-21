"""
Сервисный API-клиент для работы с реестрами и их базами данных (`/api/registries/`).

Зачем нужен:
Инкапсулирует пути эндпоинтов, форматы тел запросов и шаги отчёта Allure для всех
операций с реестром: создание, заполнение анкеты, добавление БД, прикрепление
загруженного файла, заполнение документа метаданных, отправка на модерацию
и удаление тестового реестра после прогона.
"""

import io
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

import allure
import httpx

from framework.api.base_client import BaseApiClient
from framework.models.payloads import (
    build_registry_anketa_payload,
    build_registry_create_payload,
    build_registry_database_payload,
)


class RegistriesApiClient(BaseApiClient):
    """Клиент для управления реестрами поставщика информации."""

    BASE_PATH = "api/registries/"

    @allure.step("Создать новый реестр")
    def create_registry(self, payload: dict[str, Any] | None = None) -> httpx.Response:
        """Создаёт реестр через `POST /api/registries/`."""
        body = payload if payload is not None else build_registry_create_payload()
        return self.post(self.BASE_PATH, json_body=body)

    @allure.step("Получить данные реестра {registry_uid}")
    def get_registry(self, registry_uid: str) -> httpx.Response:
        """Возвращает текущее состояние карточки реестра (`GET /api/registries/{uid}/`)."""
        return self.get(f"{self.BASE_PATH}{registry_uid}/")

    @allure.step("Обновить данные реестра {registry_uid}")
    def update_registry(
        self,
        registry_uid: str,
        payload: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Частично обновляет поля или анкету реестра (`PATCH /api/registries/{uid}/`)."""
        body = payload if payload is not None else build_registry_anketa_payload()
        return self.patch(f"{self.BASE_PATH}{registry_uid}/", json_body=body)

    @allure.step("Добавить базу данных в реестр {registry_uid}")
    def add_database(
        self,
        registry_uid: str,
        payload: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Создаёт запись о базе данных внутри реестра (`POST /api/registries/{registry_uid}/databases/`)."""
        body = payload if payload is not None else build_registry_database_payload()
        return self.post(f"{self.BASE_PATH}{registry_uid}/databases/", json_body=body)

    @allure.step("Прикрепить загруженный файл (сессия {upload_session_uid}) к реестру {registry_uid}")
    def add_file(self, registry_uid: str, upload_session_uid: str) -> httpx.Response:
        """Привязывает завершённую сессию загрузки к реестру (`POST /api/registries/{uid}/add-file/`)."""
        body: dict[str, Any] = {
            "upload_session_id": upload_session_uid,
            "file_metadata": {},
        }
        return self.post(f"{self.BASE_PATH}{registry_uid}/add-file/", json_body=body)

    @allure.step("Скачать шаблон XLSX документа метаданных для реестра {registry_uid}")
    def download_metadata_template(self, registry_uid: str) -> httpx.Response:
        """Возвращает готовый XLSX-шаблон со строками файлов реестра (`GET /api/registries/{uid}/metadata-template/`)."""
        return self.get(f"{self.BASE_PATH}{registry_uid}/metadata-template/")

    @staticmethod
    @staticmethod
    def fill_metadata_template_xlsx(
        template_bytes: bytes,
        *,
        sample_id: str = "3009",
        file_category: str = "Другое",
        assay_type: str = "WGS (Полногеномное секвенирование)",
    ) -> bytes:
        """
        Заполняет обязательные ячейки первой строки файла (`C2`, `D2`, `E2`)
        в скачанном XLSX-шаблоне без использования внешних библиотек.
        """
        cell_values = {"C2": sample_id, "D2": file_category, "E2": assay_type}

        output = io.BytesIO()
        with (
            zipfile.ZipFile(io.BytesIO(template_bytes), "r") as src_zip,
            zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as dst_zip,
        ):
            for info in src_zip.infolist():
                raw_data = src_zip.read(info.filename)
                if info.filename == "xl/worksheets/sheet1.xml":
                    root = ET.fromstring(raw_data)
                    # Извлекаем точное пространство имён из корневого тега XML (<{ns}worksheet>)
                    ns = root.tag[1 : root.tag.index("}")] if root.tag.startswith("{") else ""
                    prefix = f"{{{ns}}}" if ns else ""
                    if ns:
                        ET.register_namespace("", ns)

                    for row in root.iter(f"{prefix}row"):
                        if row.attrib.get("r") != "2":
                            continue
                        existing = {c.attrib.get("r"): c for c in row.findall(f"{prefix}c")}
                        for coord, text_val in cell_values.items():
                            cell = existing.get(coord)
                            if cell is None:
                                cell = ET.SubElement(row, f"{prefix}c", {"r": coord})
                            for child in list(cell):
                                cell.remove(child)
                            cell.attrib["t"] = "inlineStr"
                            is_el = ET.SubElement(cell, f"{prefix}is")
                            t_el = ET.SubElement(is_el, f"{prefix}t")
                            t_el.text = text_val
                    raw_data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                dst_zip.writestr(info, raw_data)
        return output.getvalue()

    @allure.step("Загрузить документ метаданных файлов в реестр {registry_uid}")
    def upload_metadata_document(
        self,
        registry_uid: str,
        xlsx_bytes: bytes,
        *,
        file_name: str = "metadata.xlsx",
    ) -> httpx.Response:
        """Загружает заполненный XLSX-документ метаданных (`POST /api/registries/{uid}/metadata-document/`)."""
        xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return self.post(
            f"{self.BASE_PATH}{registry_uid}/metadata-document/",
            files={"file": (file_name, xlsx_bytes, xlsx_mime)},
        )

    @allure.step("Отправить реестр {registry_uid} на модерацию")
    def submit_registry(self, registry_uid: str) -> httpx.Response:
        """Переводит реестр на этап модерации (`POST /api/registries/{uid}/submit/`)."""
        return self.post(f"{self.BASE_PATH}{registry_uid}/submit/", json_body={})

    @allure.step("Удалить реестр {registry_uid}")
    def delete_registry(self, registry_uid: str) -> httpx.Response:
        """Удаляет реестр и связанные с ним файлы (`DELETE /api/registries/{uid}/`)."""
        return self.delete(f"{self.BASE_PATH}{registry_uid}/")
