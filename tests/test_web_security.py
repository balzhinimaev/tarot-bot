"""Тесты подписи cookie (web/security.py)."""

from web.security import sign_value, unsign_value

SECRET = "test-secret"


def test_sign_unsign_roundtrip():
    signed = sign_value("hello", SECRET)
    assert unsign_value(signed, SECRET) == "hello"


def test_tampered_value_rejected():
    signed = sign_value("1", SECRET)
    payload, _, sig = signed.partition(".")
    forged = f"{payload}.{sig[:-2]}xx"
    assert unsign_value(forged, SECRET) is None


def test_wrong_secret_rejected():
    signed = sign_value("1", SECRET)
    assert unsign_value(signed, "other-secret") is None


def test_garbage_and_none():
    assert unsign_value(None, SECRET) is None
    assert unsign_value("no-dot", SECRET) is None
