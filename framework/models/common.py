"""
Базовые Pydantic-модели для проверки структуры ответов API (контрактов).

Зачем нужен файл:
В автотестах мы разделяем два уровня проверок:
1. Контракт API (структура JSON, наличие обязательных ключей и их типы) — проверяется
   автоматически при валидации ответа через наследников `ApiResponseModel`.
2. Бизнес-логика (конкретные статусы, счётчики, совпадение текстов) — проверяется
   явными `assert` в самих тестах.

Принцип расширения:
Все модели ответов в `framework/models/` наследуются от `ApiResponseModel`.
При добавлении нового домена (например, уведомлений или организаций) достаточно
создать новый файл моделей на основе этого базового класса.
"""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

# Переменная типа (TypeVar) для универсальной модели пагинации:
# позволяет подставить внутрь `PaginatedResponse[...]` любую конкретную модель элемента списка.
ItemT = TypeVar("ItemT")


class ApiResponseModel(BaseModel):
    """
    Единый базовый класс для всех входящих ответов от API платформы «Сегмент».

    Настройки модели:
    - `extra="ignore"`: если бэкенд добавит в ответ новые необязательные поля, тесты не упадут,
      но все объявленные в модели поля будут проверены строго.
    - `hide_input_in_errors=True`: если валидация упадёт, Pydantic не выведет в текст ошибки
      сырые входные данные ответа (дополнительная защита от утечки чувствительных полей).
    """

    model_config = ConfigDict(
        extra="ignore",
        hide_input_in_errors=True,
    )


class PaginatedResponse(ApiResponseModel, Generic[ItemT]):
    """
    Типовая обёртка списков Django REST Framework с постраничной навигацией.

    Пример использования в доменных моделях:
    `PaginatedResponse[ToolCatalogItem]` автоматически проверит поля `count`, `next`,
    `previous` и провалидирует каждый элемент списка `results` по схеме `ToolCatalogItem`.
    """

    count: int
    next: str | None = None
    previous: str | None = None
    results: list[ItemT]
