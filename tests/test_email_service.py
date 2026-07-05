"""Тесты отправки почтовых кодов: выбор провайдера, SMTP-ошибки."""

import os
import smtplib

os.environ.setdefault("BOT_TOKEN", "42:TEST")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

import pytest  # noqa: E402

from core.config import get_settings  # noqa: E402
from services.email_service import (  # noqa: E402
    ConsoleEmailSender,
    EmailError,
    SmtpEmailSender,
    build_email_sender,
)

settings = get_settings()


def test_console_sender_by_default(monkeypatch):
    monkeypatch.setattr(settings, "email_provider", "console")
    assert isinstance(build_email_sender(settings), ConsoleEmailSender)


def test_smtp_sender_requires_host_and_from(monkeypatch):
    monkeypatch.setattr(settings, "email_provider", "smtp")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "email_from", "")
    assert isinstance(build_email_sender(settings), ConsoleEmailSender)  # host/from пустые
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "email_from", "noreply@example.com")
    assert isinstance(build_email_sender(settings), SmtpEmailSender)


async def test_smtp_sender_maps_errors(monkeypatch):
    sender = SmtpEmailSender("smtp.example.com", 465, "u", "p", "noreply@example.com")

    def boom(message):
        raise smtplib.SMTPException("no connection")

    monkeypatch.setattr(sender, "_send_sync", boom)
    with pytest.raises(EmailError):
        await sender.send_code("a@example.com", "123456")


async def test_smtp_sender_builds_message(monkeypatch):
    sender = SmtpEmailSender("smtp.example.com", 465, "u", "p", "noreply@example.com")
    sent = {}

    def capture(message):
        sent["msg"] = message

    monkeypatch.setattr(sender, "_send_sync", capture)
    await sender.send_code("a@example.com", "123456")
    msg = sent["msg"]
    assert msg["To"] == "a@example.com"
    assert "noreply@example.com" in msg["From"]
    assert "123456" in msg["Subject"]  # код в теме — виден из уведомления
    plain = msg.get_body(preferencelist=("plain",))
    html = msg.get_body(preferencelist=("html",))
    assert plain is not None and "123456" in plain.get_content()
    assert html is not None and "123456" in html.get_content()
    assert "Arcana" in html.get_content()
