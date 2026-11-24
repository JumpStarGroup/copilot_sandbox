import os
import sys
import threading

import pytest
from cryptography.fernet import Fernet

from backend.device_codes import DeviceCodeCipher, DeviceCodeError
from backend.device_flow import (
    DeviceFlowError,
    isolated_environment,
    parse_device_code,
    run_device_login,
    verify_secret_store,
)


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("To authenticate, visit https://github.com/login/device and enter code abcd-1234", "ABCD-1234"),
        ("Enter one-time code: 1234-5678 at https://github.com/login/device\n", "1234-5678"),
        ("\x1b[32mEnter code: ABCD-1234\x1b[0m at https://github.com/login/device", "ABCD-1234"),
        ("Enter code ABCD-1234 at https://github.com.evil.test/login/device", None),
        ("Enter code ABCD-1234 at https://github.com/login/device?next=evil", None),
        ("Enter code ABCD-1234 at https://evil.test/https://github.com/login/device", None),
        ("Enter code ABCD-1234 at https://github.com/login/device/other", None),
        ("https://github.com/login/device code ABCD-1234-extra", None),
    ],
)
def test_only_github_device_codes_are_accepted(output, expected):
    assert parse_device_code(output) == expected


def test_environment_excludes_ambient_github_credentials(tmp_path):
    home = tmp_path / "isolated"
    env = isolated_environment(home, {
        "COPILOT_GITHUB_TOKEN": "secret-a",
        "GH_TOKEN": "secret-b",
        "GITHUB_TOKEN": "secret-c",
        "GH_ENTERPRISE_TOKEN": "secret-d",
        "AZURE_CLIENT_SECRET": "secret-e",
        "COPILOT_PROVIDER_API_KEY": "secret-f",
        "GH_HOST": "example.test",
        "PATH": os.environ.get("PATH", ""),
    })
    assert all(key not in env for key in (
        "COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GH_HOST",
        "AZURE_CLIENT_SECRET", "COPILOT_PROVIDER_API_KEY",
    ))
    assert env["HOME"] == str(home)
    assert env["GH_CONFIG_DIR"].startswith(str(home))
    assert env["COPILOT_AUTO_UPDATE"] == "false"


def test_encrypted_code_is_bound_to_resource_and_operation():
    cipher = DeviceCodeCipher(Fernet.generate_key().decode("ascii"))
    encrypted = cipher.encrypt("TEST-1234", "resource", "operation")
    assert "TEST-1234" not in encrypted
    assert cipher.decrypt(encrypted, "resource", "operation") == "TEST-1234"
    with pytest.raises(DeviceCodeError):
        cipher.decrypt(encrypted, "different-resource", "operation")
    with pytest.raises(DeviceCodeError):
        cipher.decrypt(encrypted, "resource", "different-operation")


def test_unavailable_keychain_fails_before_login(monkeypatch, tmp_path):
    def missing(*_args, **_kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr("backend.device_flow.subprocess.run", missing)
    with pytest.raises(DeviceFlowError, match="credential_store_unavailable"):
        verify_secret_store(isolated_environment(tmp_path / "home", {}))


def test_existing_home_is_never_reused_or_modified(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    existing = home / "existing-data"
    existing.write_text("keep", encoding="utf-8")
    with pytest.raises(DeviceFlowError, match="sandbox_home_not_fresh"):
        run_device_login(
            home, lambda _status: None, command=(sys.executable, "-c", "pass"),
            verify_store=lambda _env: None,
        )
    assert existing.read_text(encoding="utf-8") == "keep"


def test_login_streams_only_the_user_code_and_clears_ambient_tokens(tmp_path, capsys):
    emitted = []
    program = (
        "import os; "
        "assert not any(k in os.environ for k in ('COPILOT_GITHUB_TOKEN','GH_TOKEN','GITHUB_TOKEN')); "
        "print('To authenticate, visit https://github.com/login/device and enter code TEST-1234', flush=True); "
        "print('private-output-must-not-be-logged', flush=True)"
    )
    result = run_device_login(
        tmp_path / "home",
        emitted.append,
        command=(sys.executable, "-u", "-c", program),
        source_environment={"GH_TOKEN": "fake-secret", "PATH": os.environ.get("PATH", "")},
        verify_store=lambda _env: None,
    )
    assert result.state == "authorized"
    assert len(emitted) == 1
    assert emitted[0].user_code == "TEST-1234"
    assert emitted[0].expires_at is not None
    captured = capsys.readouterr()
    assert "TEST-1234" not in captured.out + captured.err
    assert "private-output-must-not-be-logged" not in captured.out + captured.err


def test_login_does_not_accept_success_without_a_device_code(tmp_path):
    result = run_device_login(
        tmp_path / "home", lambda _status: pytest.fail("No code should be emitted."),
        command=(sys.executable, "-c", "pass"), verify_store=lambda _env: None,
    )
    assert (result.state, result.error_code) == ("failed", "device_code_not_received")


def test_plaintext_credential_is_not_treated_as_success(tmp_path):
    program = (
        "import json, os, pathlib; "
        "p=pathlib.Path(os.environ['COPILOT_HOME']); p.mkdir(parents=True); "
        "(p/'config.json').write_text(json.dumps({'token':'gho_fake_test_value'})); "
        "print('Enter code TEST-1234 at https://github.com/login/device', flush=True)"
    )
    home = tmp_path / "home"
    with pytest.raises(DeviceFlowError, match="plaintext_credential_detected"):
        run_device_login(
            home, lambda _status: None,
            command=(sys.executable, "-u", "-c", program), verify_store=lambda _env: None,
        )
    assert not (home / ".copilot" / "config.json").exists()


def test_timeout_and_cancellation_stop_the_child(tmp_path):
    command = (sys.executable, "-c", "import time; time.sleep(20)")
    expired = run_device_login(
        tmp_path / "timeout", lambda _status: None, command=command,
        timeout_seconds=1, verify_store=lambda _env: None,
    )
    cancelled = threading.Event()
    cancelled.set()
    stopped = run_device_login(
        tmp_path / "cancelled", lambda _status: None, command=command,
        cancel=cancelled, verify_store=lambda _env: None,
    )
    assert expired.state == "expired"
    assert stopped.state == "cancelled"
