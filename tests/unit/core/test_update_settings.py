"""FEAT-0014: validation of the update settings."""

import pytest

from issuedeck.core.errors import InvalidSetting
from issuedeck.core.runtime_settings import DEFAULT_SETTINGS, _bool
from issuedeck.core.update_settings import (
    clean_check_hours,
    clean_installer_env,
    clean_online,
    validate_updates,
)


def _validate(**changes):
    group = {**DEFAULT_SETTINGS["updates"], **changes}
    return validate_updates(group, bool_check=_bool)


def test_the_defaults_are_valid_and_keep_their_values():
    assert _validate() == DEFAULT_SETTINGS["updates"]
    assert DEFAULT_SETTINGS["updates"]["repository"] == "EmbedFan/MyIssueDeck"
    assert DEFAULT_SETTINGS["updates"]["online"] == "auto"
    assert DEFAULT_SETTINGS["updates"]["installer_env"] == ""


@pytest.mark.parametrize("hours", [1, 24, 168, 12.0])
def test_a_sensible_interval_is_accepted(hours):
    assert clean_check_hours(hours) == int(hours)


@pytest.mark.parametrize("hours", [0, -1, 169, 1.5, "24", None, True])
def test_any_other_interval_is_refused(hours):
    with pytest.raises(InvalidSetting):
        clean_check_hours(hours)


@pytest.mark.parametrize("repository", [
    "EmbedFan/MyIssueDeck", "https://github.com/EmbedFan/MyIssueDeck.git", "a/b",
])
def test_the_repository_may_be_owner_slash_name_or_a_github_url(repository):
    assert _validate(repository=repository)["repository"] == repository


@pytest.mark.parametrize("repository", ["", "nonsense", "a/b/c/d", "https://evil.example/a/b"])
def test_a_repository_that_is_not_one_is_refused(repository):
    with pytest.raises(InvalidSetting):
        _validate(repository=repository)


def test_the_token_variable_is_optional_but_must_be_a_variable_name():
    assert _validate(token_env="")["token_env"] == ""
    assert _validate(token_env="MY_TOKEN")["token_env"] == "MY_TOKEN"
    with pytest.raises(InvalidSetting):
        _validate(token_env="not a name!")


@pytest.mark.parametrize("mode", ["auto", "always", "never"])
def test_the_online_modes(mode):
    assert clean_online(mode) == mode


@pytest.mark.parametrize("mode", ["", "maybe", None, True, "AUTO"])
def test_any_other_online_mode_is_refused(mode):
    with pytest.raises(InvalidSetting):
        clean_online(mode)


def test_installer_environment_lines_are_normalised():
    text = " PIP_NO_BINARY=sqlalchemy \r\n\r\n\nDISABLE_SQLALCHEMY_CEXT=1\n"
    assert clean_installer_env(text) == "PIP_NO_BINARY=sqlalchemy\nDISABLE_SQLALCHEMY_CEXT=1"
    assert clean_installer_env("") == "" and clean_installer_env(None) == ""


@pytest.mark.parametrize("line", [
    "PATH=c:\\evil", "PYTHONPATH=c:\\evil", "PYTHONSTARTUP=x.py", "COMSPEC=cmd.exe",
    "LD_PRELOAD=x.so", "NO_ASSIGNMENT", "=value", "PIP_X=1\x00", "pip_lower=1", "PIP_=1",
    "HTTPS_PROXY",
])
def test_an_environment_setting_outside_the_allowed_names_is_refused(line):
    with pytest.raises(InvalidSetting):
        clean_installer_env(line)


def test_a_value_may_contain_equals_signs_and_spaces():
    line = "PIP_INDEX_URL=https://x/simple?a=b&c=d"
    assert clean_installer_env(line) == line


def test_the_allowed_environment_names():
    allowed = ["PIP_NO_BINARY=sqlalchemy", "PIP_INDEX_URL=https://x/simple", "UV_NATIVE_TLS=1",
               "DISABLE_SQLALCHEMY_CEXT=1", "DISABLE_SQLALCHEMY_CEXT_RUNTIME=1",
               "HTTP_PROXY=http://p", "HTTPS_PROXY=http://p", "NO_PROXY=localhost",
               "SSL_CERT_FILE=c:\\certs\\ca.pem", "REQUESTS_CA_BUNDLE=c:\\certs\\ca.pem"]
    assert clean_installer_env("\n".join(allowed)) == "\n".join(allowed)


def test_there_is_a_limit_on_the_number_of_lines():
    ok = "\n".join(f"PIP_VAR_{i}=1" for i in range(20))
    assert clean_installer_env(ok) == ok
    with pytest.raises(InvalidSetting):
        clean_installer_env(ok + "\nPIP_ONE_MORE=1")
