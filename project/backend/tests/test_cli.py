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
    for name in ("init-db", "db-check", "serve", "check", "backup-db", "restore-db"):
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


# ---- backup-db（迁移前备份）----


def test_backup_db_skips_when_nothing_pending(monkeypatch, capsys):
    """没有待应用迁移时不写文件、不调用 pg_dump。"""
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe")
    calls = []

    code = cli._cmd_backup_db(
        None,
        pending=lambda _url: False,
        run=lambda *args: calls.append(args),
    )

    out = capsys.readouterr().out
    assert code == cli.EXIT_OK
    assert calls == []
    assert "跳过" in out


def test_backup_db_runs_when_pending_and_reports_path(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe")
    from app.db.backup import BackupResult

    target = tmp_path / "dump.sql"
    target.write_text("CREATE TABLE x();", encoding="utf-8")
    sentinel_run = []

    def fake_run(_url, _dir):
        sentinel_run.append((_url, _dir))
        return BackupResult(
            path=target,
            bytes_written=17,
            pending=("007_x.sql",),
            tables=("garments",),
            row_counts={"garments": 0},
            sha256="a" * 64,
        )

    code = cli._cmd_backup_db(
        str(tmp_path), pending=lambda _url: True, run=fake_run
    )

    out = capsys.readouterr().out
    assert code == cli.EXIT_OK
    assert sentinel_run == [("postgresql://u:p@127.0.0.1:5432/ai_wardrobe", str(tmp_path))]
    assert "backup-db 完成" in out
    assert "007_x.sql" in out
    assert "a" * 16 in out


def test_backup_db_failure_hides_password(monkeypatch, capsys, tmp_path):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)
    from app.db.backup import BackupError

    def failing(_url, _dir):
        raise BackupError("backup failed with " + dsn)

    code = cli._cmd_backup_db(
        str(tmp_path), pending=lambda _url: True, run=failing
    )

    captured = capsys.readouterr()
    assert code == cli.EXIT_ERROR
    assert "PaSSw0rd-secret" not in captured.err


def test_help_lists_backup_db(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])

    assert "backup-db" in capsys.readouterr().out


# ---- restore-db（破坏性恢复）----


def test_restore_db_requires_yes(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe")
    code = cli._cmd_restore_db(str(tmp_path / "b.sql"), confirmed=False)
    assert code == cli.EXIT_ERROR
    assert "--yes" in capsys.readouterr().err


def test_restore_db_runs_when_confirmed(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ai_wardrobe")
    calls = []
    code = cli._cmd_restore_db(
        str(tmp_path / "b.sql"),
        confirmed=True,
        run=lambda url, path: calls.append((url, path)) or ["users", "garments"],
    )
    out = capsys.readouterr().out
    assert code == cli.EXIT_OK
    assert calls and calls[0][1].endswith("b.sql")
    assert "已恢复 2 张表" in out


def test_restore_db_failure_hides_password(monkeypatch, capsys, tmp_path):
    dsn = "postgresql://u:PaSSw0rd-secret@127.0.0.1:5432/ai_wardrobe"
    monkeypatch.setenv("DATABASE_URL", dsn)
    from app.db.backup import BackupError

    code = cli._cmd_restore_db(
        str(tmp_path / "b.sql"),
        confirmed=True,
        run=lambda *_a: (_ for _ in ()).throw(BackupError("boom " + dsn)),
    )
    err = capsys.readouterr().err
    assert code == cli.EXIT_ERROR
    assert "PaSSw0rd-secret" not in err
