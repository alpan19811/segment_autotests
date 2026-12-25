"""
Сервисный API-клиент для работы с реестрами и их базами данных (`/api/registries/`).

Зачем нужен:
Инкапсулирует пути эндпоинтов, форматы тел запросов и шаги отчёта Allure для всех
операций с реестром: создание, заполнение анкеты, добавление БД, прикрепление
загруженного файла, заполнение документа метаданных, отправка на модерацию
и удаление тестового реестра после прогона.
"""

import io
import uuid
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
    def fill_metadata_template_xlsx(
        template_bytes: bytes,
        *,
        sample_id_prefix: str = "sample",
        file_category: str = "Другое",
        assay_type: str = "WGS (Полногеномное секвенирование)",
    ) -> bytes:
        """
        Заполняет обязательные ячейки (колонки C, D, E) для всех строк файлов
        в скачанном XLSX-шаблоне без использования внешних библиотек (openpyxl/pandas).

        Как устроен метод по блокам:
        1. Открывает шаблон как ZIP-архив в оперативной памяти (`io.BytesIO`), так как
           любой файл `.xlsx` по стандарту OpenXML является архивом XML-документов.
        2. Переписывает все служебные файлы (стили, справочники выпадающих списков `sheet2.xml`)
           без изменений, а главный лист таблицы (`xl/worksheets/sheet1.xml`) разбирает как XML.
        3. Проходит по всем строкам начиная со 2-й (1-я строка — шапка), проверяет наличие
           имени файла в колонке `A` и пропускает пустые строки-заготовки.
        4. Для каждого файла генерирует уникальный случайный `sample_id` (`sample_<8 hex>`)
           и записывает значения в ячейки `C` (`sample_id`), `D` (`file_category`), `E` (`assay_type`).
        """
        output = io.BytesIO()
        with (
            zipfile.ZipFile(io.BytesIO(template_bytes), "r") as src_zip,
            zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as dst_zip,
        ):
            for info in src_zip.infolist():
                raw_data = src_zip.read(info.filename)

                # --- Блок 1: Разбор главного листа таблицы (`sheet1.xml`) ---
                if info.filename == "xl/worksheets/sheet1.xml":
                    root = ET.fromstring(raw_data)
                    # Извлекаем пространство имён из корневого тега XML (<{ns}worksheet>),
                    # чтобы при сохранении Excel не выдал предупреждение о повреждении структуры
                    ns = root.tag[1 : root.tag.index("}")] if root.tag.startswith("{") else ""
                    prefix = f"{{{ns}}}" if ns else ""
                    if ns:
                        ET.register_namespace("", ns)

                    # --- Блок 2: Поиск всех строк с загруженными файлами (строки 2..N) ---
                    for row in root.iter(f"{prefix}row"):
                        row_num_str = row.attrib.get("r", "")
                        # Пропускаем шапку таблицы (строка 1) и некорректные номера строк
                        if not row_num_str.isdigit() or int(row_num_str) < 2:
                            continue

                        existing = {c.attrib.get("r"): c for c in row.findall(f"{prefix}c")}
                        # Проверяем колонку `A`: сервер вписывает туда имя загруженного файла.
                        # Если ячейка `A` пустая — значит реальные файлы закончились.
                        cell_a = existing.get(f"A{row_num_str}")
                        if cell_a is None or not "".join(cell_a.itertext()).strip():
                            continue

                        # --- Блок 3: Генерация уникального случайного ID образца для текущей строки ---
                        row_sample_id = f"{sample_id_prefix}_{uuid.uuid4().hex[:8]}"
                        column_values = {
                            "C": row_sample_id,
                            "D": file_category,
                            "E": assay_type,
                        }

                        # --- Блок 4: Запись значений в ячейки C, D, E формата `inlineStr` ---
                        for col_letter, text_val in column_values.items():
                            coord = f"{col_letter}{row_num_str}"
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

                # --- Блок 5: Сохранение файла обратно в итоговый XLSX-архив в памяти ---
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
