"""
Pydantic-модели для проверки ответов API в домене «Реестры и модерация».

Зачем нужен файл:
Описывает ожидаемую структуру ответов при создании, обновлении, отправке на модерацию
и утверждении реестра. Валидация через эти модели автоматически проверяет наличие
обязательных полей и корректность типов данных, полученных от сервера.
"""

from datetime import datetime
from typing import Any

from framework.models.common import ApiResponseModel


class WorkflowStatusInfo(ApiResponseModel):
    """Текущий этап согласования реестра внутри `workflow_state`."""

    code: str
    name: str = ""
    is_final: bool = False
    is_error: bool = False


class WorkflowStateInfo(ApiResponseModel):
    """Состояние рабочего процесса (workflow) реестра."""

    uid: str = ""
    current_user_status: WorkflowStatusInfo | None = None


class RegistryResponse(ApiResponseModel):
    """
    Модель ответа для операций с реестром:
    - создание (`POST /api/registries/`);
    - чтение карточки (`GET /api/registries/{uid}/`);
    - обновление анкеты (`PATCH /api/registries/{uid}/`).
    """

    uid: str
    title: str
    description: str = ""
    status: str
    service_status: str = ""
    files_count: int
    anketa: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    moderator: int | None = None
    moderator_username: str | None = None
    moderation_comment: str = ""
    moderated_at: datetime | None = None
    workflow_state: WorkflowStateInfo | str | None = None


class ModerationRegistryResponse(ApiResponseModel):
    """
    Модель ответа для операций модератора:
    - взятие реестра в работу (`POST /api/moderation/registries/take/`);
    - утверждение реестра (`POST /api/moderation/registries/{uid}/approve/`);
    - чтение карточки модерации (`GET /api/moderation/registries/{uid}/`).
    """

    uid: str
    title: str
    status: str
    service_status: str = ""
    # В схеме ответа модерации `files_count` возвращается строкой
    files_count: str | int = "0"
    moderator: int | None = None
    moderator_username: str | None = None
    moderation_comment: str = ""
    moderated_at: datetime | None = None
    workflow_state: WorkflowStateInfo | None = None


class RegistryAddFileResponse(ApiResponseModel):
    """Модель ответа на прикрепление завершённой загрузки к реестру (`add-file/`)."""

    message: str
