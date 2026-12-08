"""scripts/ops/live_readonly_inspect.py 단위 테스트."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

# scripts/ops 경로를 import 가능하게 추가
sys.path.insert(0, str(Path(__file__).resolve().parent))

import live_readonly_inspect as mod


class TestReadonlySqlGuard:
    """정적 읽기 전용 SQL 검증기 테스트."""

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT 1",
            "SELECT id, status FROM live_trading_session WHERE session_type = 'REAL';",
            "WITH x AS (SELECT id FROM dynamic_session) SELECT * FROM x",
            "EXPLAIN SELECT count(*) FROM position",
            "-- 주석\nSELECT 'DELETE UPDATE DROP' AS literal_text",
            "SELECT status, count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587 GROUP BY status",
        ],
    )
    def test_allows_valid_readonly_queries(self, sql: str) -> None:
        cleaned = mod.validate_readonly_sql(sql)
        assert cleaned
        assert not cleaned.endswith(";")

    @pytest.mark.parametrize(
        "sql",
        [
            "",
            "   ",
            "DELETE FROM position",
            "UPDATE live_trading_session SET status = 'STOPPED'",
            "INSERT INTO position VALUES (1)",
            "DROP TABLE position",
            "TRUNCATE TABLE position",
            "ALTER TABLE position ADD COLUMN x int",
            "SET transaction read write",
            "SELECT 1; DELETE FROM position",
            "WITH d AS (DELETE FROM position RETURNING id) SELECT * FROM d",
            "DO $$ BEGIN PERFORM 1; END $$;",
            "COPY position TO '/tmp/x'",
        ],
    )
    def test_blocks_mutating_or_multi_statement_sql(self, sql: str) -> None:
        with pytest.raises(mod.ReadonlyGuardError):
            mod.validate_readonly_sql(sql)

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT * FROM paper_trading.virtual_balance WHERE id = 587",
            "SELECT id, current_balance FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587",
            "SELECT id, realized_pnl FROM paper_trading.virtual_balance WHERE id = 522",
        ],
    )
    def test_blocks_s66_intermediate_performance_queries(self, sql: str) -> None:
        with pytest.raises(mod.ReadonlyGuardError):
            mod.validate_readonly_sql(sql)

    def test_all_preset_queries_pass_readonly_validation(self) -> None:
        for key, (_, queries) in mod.PRESET_DB_QUERIES.items():
            assert queries, f"프리셋 {key}가 비어 있습니다."
            for title, sql in queries:
                cleaned = mod.validate_readonly_sql(sql)
                assert cleaned, f"프리셋 {key}/{title} 검증 실패"


class TestSshReadonlyBuilder:
    """SSH 읽기 전용 명령 생성 및 셸 주입 차단 테스트."""

    def test_builds_isolated_password_ssh_command(self) -> None:
        cfg = mod.SshSessionConfig(
            host="10.0.0.10",
            port=2222,
            user="opsuser",
            repo_dir="~/crypto-auto-trader",
            allow_key=False,
        )
        cmd = mod.build_ssh_command(cfg, "status")
        assert cmd[0] == "ssh"
        assert "-p" in cmd and "2222" in cmd
        assert "ControlMaster=no" in cmd
        assert "ControlPersist=no" in cmd
        assert "PubkeyAuthentication=no" in cmd
        assert "opsuser@10.0.0.10" in cmd
        assert "docker compose -f docker-compose.prod.yml ps" in cmd[-1]

    def test_rejects_unknown_ssh_action(self) -> None:
        cfg = mod.SshSessionConfig(host="10.0.0.10", port=22, user="opsuser", repo_dir="~/app")
        with pytest.raises(mod.ReadonlyGuardError):
            mod.build_ssh_command(cfg, "restart")

    def test_builds_infra_preflight_readonly_ssh_command(self) -> None:
        cfg = mod.SshSessionConfig(host="10.0.0.10", port=22, user="opsuser", repo_dir="~/crypto-auto-trader")
        cmd = mod.build_ssh_command(cfg, "infra_preflight")
        assert '"$HOME/"crypto-auto-trader' in cmd[-1]
        assert "sha256sum docker-compose.prod.yml" in cmd[-1]
        assert "RepoDigests" in cmd[-1]

    @pytest.mark.parametrize("bad_host", ["10.0.0.1; rm -rf /", "host$(whoami)", ""])
    def test_rejects_shell_injection_in_host(self, bad_host: str) -> None:
        cfg = mod.SshSessionConfig(host=bad_host, port=22, user="opsuser", repo_dir="~/app")
        with pytest.raises(mod.ReadonlyGuardError):
            mod.build_ssh_command(cfg, "status")


class TestCredentialsAndFormatting:
    """세션별 자격 증명 프롬프트 및 표 포맷 테스트."""

    def test_prompts_credentials_without_persisting_env(self) -> None:
        answers = iter(["127.0.0.1", "5432", "crypto_auto_trader", "trader"])
        creds = mod.prompt_db_credentials(
            input_fn=lambda _: next(answers),
            getpass_fn=lambda _: "session-secret-pw",
        )
        assert creds.host == "127.0.0.1"
        assert creds.port == 5432
        assert creds.user == "trader"
        assert creds.password == "session-secret-pw"
        assert "session-secret-pw" not in os.environ.values()

    def test_cli_does_not_accept_password_flag(self) -> None:
        with pytest.raises(SystemExit):
            mod.parse_args(["--password", "secret"])

    def test_format_table_handles_nulls_and_empty_rows(self) -> None:
        rendered = mod.format_table(["id", "note"], [(203, None)])
        assert "203" in rendered
        assert "-" in rendered

        empty = mod.format_table(["id"], [])
        assert "(0행)" in empty
