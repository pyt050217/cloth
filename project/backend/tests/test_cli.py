"""cli.py：子命令骨架与 db-check。

验收（计划 T0.3）：`python -m app --help` 列出 init-db / db-check / serve；
缺 DATABASE_URL 时抛明确错误；任何路径都不打印密钥或含密码的 DSN。
"""

import pytest

from app import cli


def test_help_lists_all_subcommands(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])

    assert exc.value.code == 0
    out = capsys.readouterr().out
    for name in ("init-db", "db-check", "serve", "check"):
        assert name in out


def test_db_check_without_database_url_explains_and_exits_nonzero(
    monkeypatch, capsys
):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-SECRET-do-not-print")

    code = cli.main(["db-check"])

    captured = capsys.readouterr()
    assert code != 0
    assert "DATABASE_URL" in captured.err
    assert "sk-test-SECRET-do-not-print" not in captured.err
    assert "sk-test-SECRET-do-not-print" not in captured.out


def test_db_check_reports_host_and_database_but_not_password(monkeypatch, capsys):
    dsn = "postgresql://wardrobe:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)

    calls = []

    def fake_connect(url):
        calls.append(url)

    code = cli.main(["db-check"], connect=fake_connect)

    out = capsys.readouterr().out
    assert code == 0
    assert calls == [dsn]
    assert "ai_wardrobe" in out
    assert "PaSSw0rd-secret" not in out


def test_db_check_also_checks_test_database_when_set(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h:5432/ai_wardrobe")
    monkeypatch.setenv(
        "TEST_DATABASE_URL", "postgresql://u:p@h:5432/ai_wardrobe_test"
    )

    calls = []
    code = cli.main(["db-check"], connect=lambda url: calls.append(url))

    assert code == 0
    assert len(calls) == 2


def test_db_check_reports_connection_failure_without_leaking_dsn(
    monkeypatch, capsys
):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)

    def failing_connect(url):
        raise OSError("connection refused: " + url)

    code = cli.main(["db-check"], connect=failing_connect)

    captured = capsys.readouterr()
    assert code != 0
    assert "PaSSw0rd-secret" not in captured.err
    assert "PaSSw0rd-secret" not in captured.out


def test_init_db_is_not_implemented_yet(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h:5432/ai_wardrobe")

    code = cli.main(["init-db"])

    assert code == cli.EXIT_NOT_IMPLEMENTED
    assert "T2.1" in capsys.readouterr().err
