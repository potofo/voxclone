"""Tests for the Service Bus sender helper (Requirements 1.1, 3.1, 4.1)."""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from apps.common.service_bus import JobQueueSender, ServiceBusError


class _FakeMessage:
    """Captures the body Azure SDK ``ServiceBusMessage`` would carry."""

    def __init__(self, body: str | bytes, **kwargs: Any) -> None:
        self.body = body
        self.kwargs = kwargs


class _FakeSender:
    def __init__(self) -> None:
        self.sent: list[_FakeMessage] = []
        self.send_should_fail = 0

    def send_messages(self, message: _FakeMessage) -> None:
        if self.send_should_fail > 0:
            self.send_should_fail -= 1
            raise _Transient("queue throttled")
        self.sent.append(message)

    def __enter__(self) -> _FakeSender:
        return self

    def __exit__(self, *_exc) -> None:
        return None


class _FakeServiceBusClient:
    def __init__(self, sender: _FakeSender) -> None:
        self._sender = sender
        self.requested_queue: str | None = None

    def get_queue_sender(self, queue_name: str) -> _FakeSender:
        self.requested_queue = queue_name
        return self._sender

    def close(self) -> None:
        pass


class _Transient(Exception):
    """Stand-in for ``azure.core.exceptions.ServiceRequestError``."""


@pytest.fixture
def queue_sender() -> _FakeSender:
    return _FakeSender()


@pytest.fixture
def client(queue_sender) -> _FakeServiceBusClient:
    return _FakeServiceBusClient(queue_sender)


@pytest.fixture
def sender(client) -> JobQueueSender:
    return JobQueueSender(
        servicebus_client=client,
        queue_name="tts-jobs",
        message_factory=_FakeMessage,
        retry_attempts=3,
        retry_initial_delay=0,
        retryable_exceptions=(_Transient,),
    )


class TestEnqueueJob:
    def test_serialises_payload_as_json_to_configured_queue(
        self, sender: JobQueueSender, client: _FakeServiceBusClient, queue_sender
    ) -> None:
        sender.enqueue(
            {
                "job_id": "job_1",
                "job_type": "synthesize",
                "owner_id": "u",
                "request_id": "rid",
                "output_blob_path": "outputs/u/job_1.wav",
            }
        )
        assert client.requested_queue == "tts-jobs"
        assert len(queue_sender.sent) == 1
        body = json.loads(queue_sender.sent[0].body)
        assert body["job_id"] == "job_1"
        assert body["request_id"] == "rid"

    def test_includes_request_id_application_property(
        self, sender: JobQueueSender, queue_sender
    ) -> None:
        sender.enqueue(
            {"job_id": "job_2", "request_id": "rid-app", "output_blob_path": "x"}
        )
        msg = queue_sender.sent[-1]
        # Helps Service Bus filtering and Log Analytics correlation.
        assert msg.kwargs["application_properties"] == {
            "request_id": "rid-app",
            "job_id": "job_2",
        }

    def test_retries_transient_failures(
        self, sender: JobQueueSender, queue_sender
    ) -> None:
        queue_sender.send_should_fail = 2
        sender.enqueue({"job_id": "job_3", "output_blob_path": "x", "request_id": ""})
        assert len(queue_sender.sent) == 1

    def test_gives_up_after_retry_budget(self, sender: JobQueueSender, queue_sender):
        queue_sender.send_should_fail = 5
        with pytest.raises(ServiceBusError):
            sender.enqueue(
                {"job_id": "job_4", "output_blob_path": "x", "request_id": ""}
            )


class TestFromSettings:
    def test_constructs_real_client_with_connection_string(self, settings) -> None:
        from apps.common import service_bus as sb_module

        settings.AZURE_SERVICEBUS_CONNECTION_STRING = "Endpoint=sb://x/;Shared..."
        settings.AZURE_SERVICEBUS_QUEUE = "tts-jobs"
        fake_client = MagicMock()
        fake_client_class = MagicMock(return_value=fake_client)
        sb_module.ServiceBusClient = MagicMock(
            from_connection_string=fake_client_class
        )
        sender = JobQueueSender.from_settings(settings)
        fake_client_class.assert_called_once_with(
            "Endpoint=sb://x/;Shared..."
        )
        assert sender.queue_name == "tts-jobs"
