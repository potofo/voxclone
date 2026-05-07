"""Azure Service Bus sender for backend → inference job dispatch (Requirements 1.1, 3.1, 4.1)."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from azure.core.exceptions import ServiceRequestError, ServiceResponseError
from azure.servicebus import ServiceBusClient, ServiceBusMessage


class ServiceBusError(Exception):
    """Raised when the Service Bus sender exhausts its retry budget."""


_DEFAULT_RETRYABLE: tuple[type[Exception], ...] = (
    ServiceRequestError,
    ServiceResponseError,
)

MessageFactory = Callable[..., Any]


class JobQueueSender:
    """Serialises and dispatches job messages to the configured queue."""

    def __init__(
        self,
        *,
        servicebus_client: Any,
        queue_name: str,
        message_factory: MessageFactory = ServiceBusMessage,
        retry_attempts: int = 3,
        retry_initial_delay: float = 1.0,
        retryable_exceptions: tuple[type[Exception], ...] = _DEFAULT_RETRYABLE,
    ) -> None:
        self._client = servicebus_client
        self.queue_name = queue_name
        self._make_message = message_factory
        self._retry_attempts = max(retry_attempts, 1)
        self._retry_initial_delay = max(retry_initial_delay, 0)
        self._retryable = retryable_exceptions

    @classmethod
    def from_settings(cls, settings: Any) -> JobQueueSender:
        connection = settings.AZURE_SERVICEBUS_CONNECTION_STRING
        queue = settings.AZURE_SERVICEBUS_QUEUE
        client = ServiceBusClient.from_connection_string(connection)
        return cls(servicebus_client=client, queue_name=queue)

    # ------------------------------------------------------------------
    def enqueue(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False)
        application_properties = {
            "request_id": payload.get("request_id", ""),
            "job_id": payload.get("job_id", ""),
        }
        message = self._make_message(
            body, application_properties=application_properties
        )

        delay = self._retry_initial_delay
        last_exc: Exception | None = None
        for attempt in range(self._retry_attempts):
            try:
                with self._client.get_queue_sender(self.queue_name) as sender:
                    sender.send_messages(message)
                return
            except self._retryable as exc:
                last_exc = exc
                if attempt < self._retry_attempts - 1 and delay > 0:
                    time.sleep(delay)
                delay = max(delay * 2, self._retry_initial_delay)
        raise ServiceBusError(
            f"failed to enqueue job after {self._retry_attempts} attempts"
        ) from last_exc


__all__ = ["JobQueueSender", "ServiceBusError"]
