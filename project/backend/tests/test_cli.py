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


def test_init_db_applies_schema_via_injected_runner(monkeypatch, capsys):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)

    applied = []
    code = cli.main(["init-db"], apply_schema=applied.append)

    out = capsys.readouterr().out
    assert code == cli.EXIT_OK
    assert applied == [dsn]
    assert "PaSSw0rd-secret" not in out
    assert "ai_wardrobe" in out


def test_init_db_is_safe_to_repeat(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe")

    applied = []
    cli.main(["init-db"], apply_schema=applied.append)
    cli.main(["init-db"], apply_schema=applied.append)

    assert len(applied) == 2
    assert "已存在" in capsys.readouterr().out


def test_init_db_without_database_url_explains_and_exits_nonzero(
    monkeypatch, capsys
):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    code = cli.main(["init-db"])

    assert code == cli.EXIT_ERROR
    assert "DATABASE_URL" in capsys.readouterr().err


def test_init_db_failure_is_reported_without_dsn(monkeypatch, capsys):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)

    def failing(_dsn):
        raise OSError("boom " + dsn)

    code = cli.main(["init-db"], apply_schema=failing)

    captured = capsys.readouterr()
    assert code == cli.EXIT_ERROR
    assert "PaSSw0rd-secret" not in captured.err


def test_migrate_reports_applied_versions(monkeypatch, capsys):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)

    calls = []
    code = cli.main(
        ["migrate"],
        apply_migrations=lambda url: calls.append(url) or ["001_x.sql"],
    )

    out = capsys.readouterr().out
    assert code == cli.EXIT_OK
    assert calls == [dsn]
    assert "001_x.sql" in out
    assert "PaSSw0rd-secret" not in out


def test_migrate_with_nothing_pending(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe")

    code = cli.main(["migrate"], apply_migrations=lambda _url: [])

    assert code == cli.EXIT_OK
    assert "没有待应用的迁移" in capsys.readouterr().out


def test_migrate_failure_hides_dsn(monkeypatch, capsys):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)

    def failing(_url):
        raise OSError("boom " + dsn)

    code = cli.main(["migrate"], apply_migrations=failing)

    captured = capsys.readouterr()
    assert code == cli.EXIT_ERROR
    assert "PaSSw0rd-secret" not in captured.err


def test_help_lists_migrate(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])

    assert "migrate" in capsys.readouterr().out
