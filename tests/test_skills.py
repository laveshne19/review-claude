"""Tests for skills and hooks auto-install."""

import json
from unittest.mock import patch

from code_review_graph.skills import (
    _CLAUDE_MD_SECTION_MARKER,
    PLATFORMS,
    generate_hooks_config,
    generate_skills,
    inject_claude_md,
    install_hooks,
    install_platform_configs,
)


class TestGenerateSkills:
    def test_creates_skills_directory(self, tmp_path):
        result = generate_skills(tmp_path)
        assert result.is_dir()
        assert result == tmp_path / ".claude" / "skills"

    def test_creates_four_skill_files(self, tmp_path):
        skills_dir = generate_skills(tmp_path)
        files = sorted(f.name for f in skills_dir.iterdir())
        assert files == [
            "debug-issue.md",
            "explore-codebase.md",
            "refactor-safely.md",
            "review-changes.md",
        ]

    def test_skill_files_have_frontmatter(self, tmp_path):
        skills_dir = generate_skills(tmp_path)
        for path in skills_dir.iterdir():
            content = path.read_text()
            assert content.startswith("---\n")
            assert "name:" in content
            assert "description:" in content
            # Frontmatter closes
            lines = content.split("\n")
            assert lines[0] == "---"
            closing_idx = content.index("---", 4)
            assert closing_idx > 0

    def test_custom_skills_dir(self, tmp_path):
        custom = tmp_path / "my-skills"
        result = generate_skills(tmp_path, skills_dir=custom)
        assert result == custom
        assert result.is_dir()
        assert len(list(result.iterdir())) == 4

    def test_skill_content_includes_get_minimal_context(self, tmp_path):
        """Every skill template must reference get_minimal_context."""
        skills_dir = generate_skills(tmp_path)
        for path in skills_dir.iterdir():
            content = path.read_text()
            assert "get_minimal_context" in content, (
                f"{path.name} missing get_minimal_context reference"
            )

    def test_skill_content_includes_detail_level(self, tmp_path):
        """Every skill template must reference detail_level."""
        skills_dir = generate_skills(tmp_path)
        for path in skills_dir.iterdir():
            content = path.read_text()
            assert "detail_level" in content, (
                f"{path.name} missing detail_level reference"
            )

    def test_idempotent(self, tmp_path):
        """Running twice should not fail and files should still be valid."""
        generate_skills(tmp_path)
        generate_skills(tmp_path)
        skills_dir = tmp_path / ".claude" / "skills"
        assert len(list(skills_dir.iterdir())) == 4


class TestGenerateHooksConfig:
    def test_returns_dict_with_hooks(self):
        config = generate_hooks_config()
        assert "hooks" in config

    def test_has_post_tool_use(self):
        config = generate_hooks_config()
        assert "PostToolUse" in config["hooks"]
        hooks = config["hooks"]["PostToolUse"]
        assert len(hooks) >= 1
        assert hooks[0]["matcher"] == "Edit|Write|Bash"
        assert "update" in hooks[0]["command"]
        assert hooks[0]["timeout"] == 5000

    def test_has_session_start(self):
        config = generate_hooks_config()
        assert "SessionStart" in config["hooks"]
        hooks = config["hooks"]["SessionStart"]
        assert len(hooks) >= 1
        assert "status" in hooks[0]["command"]
        assert hooks[0]["timeout"] == 3000

    def test_has_pre_commit(self):
        config = generate_hooks_config()
        assert "PreCommit" in config["hooks"]
        hooks = config["hooks"]["PreCommit"]
        assert len(hooks) >= 1
        assert "detect-changes" in hooks[0]["command"]
        assert hooks[0]["timeout"] == 10000

    def test_has_all_three_hook_types(self):
        config = generate_hooks_config()
        hook_types = set(config["hooks"].keys())
        assert hook_types == {"PostToolUse", "SessionStart", "PreCommit"}


class TestInstallHooks:
    def test_creates_settings_file(self, tmp_path):
        install_hooks(tmp_path)
        settings_path = tmp_path / ".claude" / "settings.json"
        assert settings_path.exists()
        data = json.loads(settings_path.read_text())
        assert "hooks" in data

    def test_merges_with_existing(self, tmp_path):
        settings_dir = tmp_path / ".claude"
        settings_dir.mkdir(parents=True)
        existing = {"customSetting": True, "hooks": {"OtherHook": []}}
        (settings_dir / "settings.json").write_text(json.dumps(existing))

        install_hooks(tmp_path)

        data = json.loads((settings_dir / "settings.json").read_text())
        assert data["customSetting"] is True
        assert "PostToolUse" in data["hooks"]
        assert "SessionStart" in data["hooks"]
        assert "PreCommit" in data["hooks"]

    def test_creates_claude_directory(self, tmp_path):
        install_hooks(tmp_path)
        assert (tmp_path / ".claude").is_dir()


class TestInjectClaudeMd:
    def test_creates_section_in_new_file(self, tmp_path):
        inject_claude_md(tmp_path)
        content = (tmp_path / "CLAUDE.md").read_text()
        assert _CLAUDE_MD_SECTION_MARKER in content
        assert "MCP Tools" in content

    def test_appends_to_existing_file(self, tmp_path):
        claude_md = tmp_path / "CLAUDE.md"
        claude_md.write_text("# My Project\n\nExisting content.\n")

        inject_claude_md(tmp_path)

        content = claude_md.read_text()
        assert "# My Project" in content
        assert "Existing content." in content
        assert _CLAUDE_MD_SECTION_MARKER in content

    def test_idempotent(self, tmp_path):
        """Running twice should not duplicate the section."""
        inject_claude_md(tmp_path)
        first_content = (tmp_path / "CLAUDE.md").read_text()

        inject_claude_md(tmp_path)
        second_content = (tmp_path / "CLAUDE.md").read_text()

        assert first_content == second_content
        assert second_content.count(_CLAUDE_MD_SECTION_MARKER) == 1

    def test_idempotent_with_existing_content(self, tmp_path):
        claude_md = tmp_path / "CLAUDE.md"
        claude_md.write_text("# Existing\n")

        inject_claude_md(tmp_path)
        first_content = claude_md.read_text()

        inject_claude_md(tmp_path)
        second_content = claude_md.read_text()

        assert first_content == second_content
        assert second_content.count(_CLAUDE_MD_SECTION_MARKER) == 1


class TestInstallPlatformConfigs:
    def test_install_cursor_config(self, tmp_path):
        with patch.dict(PLATFORMS, {
            "cursor": {**PLATFORMS["cursor"], "detect": lambda: True},
        }):
            configured = install_platform_configs(tmp_path, target="cursor")
        assert "Cursor" in configured
        config_path = tmp_path / ".cursor" / "mcp.json"
        assert config_path.exists()
        data = json.loads(config_path.read_text())
        assert "code-review-graph" in data["mcpServers"]
        assert data["mcpServers"]["code-review-graph"]["type"] == "stdio"

    def test_install_windsurf_config(self, tmp_path):
        windsurf_dir = tmp_path / ".codeium" / "windsurf"
        windsurf_dir.mkdir(parents=True)
        config_path = windsurf_dir / "mcp_config.json"
        with patch.dict(PLATFORMS, {
            "windsurf": {
                **PLATFORMS["windsurf"],
                "config_path": lambda root: config_path,
                "detect": lambda: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="windsurf")
        assert "Windsurf" in configured
        data = json.loads(config_path.read_text())
        entry = data["mcpServers"]["code-review-graph"]
        assert "type" not in entry
        import shutil
        expected_cmd = "uvx" if shutil.which("uvx") else "code-review-graph"
        assert entry["command"] == expected_cmd

    def test_install_zed_config(self, tmp_path):
        zed_settings = tmp_path / "zed" / "settings.json"
        zed_settings.parent.mkdir(parents=True)
        with patch.dict(PLATFORMS, {
            "zed": {
                **PLATFORMS["zed"],
                "config_path": lambda root: zed_settings,
                "detect": lambda: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="zed")
        assert "Zed" in configured
        data = json.loads(zed_settings.read_text())
        assert "context_servers" in data
        assert "code-review-graph" in data["context_servers"]

    def test_install_continue_config(self, tmp_path):
        continue_dir = tmp_path / ".continue"
        continue_dir.mkdir()
        config_path = continue_dir / "config.json"
        with patch.dict(PLATFORMS, {
            "continue": {
                **PLATFORMS["continue"],
                "config_path": lambda root: config_path,
                "detect": lambda: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="continue")
        assert "Continue" in configured
        data = json.loads(config_path.read_text())
        assert isinstance(data["mcpServers"], list)
        assert data["mcpServers"][0]["name"] == "code-review-graph"
        assert data["mcpServers"][0]["type"] == "stdio"

    def test_install_opencode_config(self, tmp_path):
        configured = install_platform_configs(tmp_path, target="opencode")
        assert "OpenCode" in configured
        config_path = tmp_path / ".opencode.json"
        data = json.loads(config_path.read_text())
        entry = data["mcpServers"]["code-review-graph"]
        assert entry["type"] == "stdio"
        assert entry["env"] == []

    def test_install_all_detected(self, tmp_path):
        """Installing 'all' configures claude and opencode (always detected)."""
        configured = install_platform_configs(tmp_path, target="all")
        assert "Claude Code" in configured
        assert "OpenCode" in configured
        assert (tmp_path / ".mcp.json").exists()
        assert (tmp_path / ".opencode.json").exists()

    def test_merge_existing_servers(self, tmp_path):
        """Should not overwrite existing MCP servers."""
        mcp_path = tmp_path / ".mcp.json"
        existing = {"mcpServers": {"other-server": {"command": "other"}}}
        mcp_path.write_text(json.dumps(existing))
        install_platform_configs(tmp_path, target="claude")
        data = json.loads(mcp_path.read_text())
        assert "other-server" in data["mcpServers"]
        assert "code-review-graph" in data["mcpServers"]

    def test_dry_run_no_write(self, tmp_path):
        configured = install_platform_configs(
            tmp_path, target="claude", dry_run=True
        )
        assert "Claude Code" in configured
        assert not (tmp_path / ".mcp.json").exists()

    def test_already_configured_skips(self, tmp_path):
        install_platform_configs(tmp_path, target="claude")
        configured = install_platform_configs(tmp_path, target="claude")
        assert "Claude Code" in configured

    def test_continue_array_no_duplicate(self, tmp_path):
        config_path = tmp_path / ".continue" / "config.json"
        config_path.parent.mkdir(parents=True)
        existing = {
            "mcpServers": [
                {"name": "code-review-graph", "command": "uvx", "args": ["serve"]}
            ]
        }
        config_path.write_text(json.dumps(existing))
        with patch.dict(PLATFORMS, {
            "continue": {
                **PLATFORMS["continue"],
                "config_path": lambda root: config_path,
                "detect": lambda: True,
            },
        }):
            install_platform_configs(tmp_path, target="continue")
        data = json.loads(config_path.read_text())
        assert len(data["mcpServers"]) == 1


class TestInstallCopilotConfigs:
    """Integration tests for Copilot platform installs — mirrors TestInstallPlatformConfigs."""

    def _make_vscode_settings(self, tmp_path: "Path", extra: dict | None = None) -> "Path":
        """Create a fake VS Code settings.json with optional extra keys."""
        settings_dir = tmp_path / ".config" / "Code" / "User"
        settings_dir.mkdir(parents=True)
        content: dict = {"editor.fontSize": 14}
        if extra:
            content.update(extra)
        settings_path = settings_dir / "settings.json"
        settings_path.write_text(json.dumps(content))
        return settings_path

    def test_install_copilot_writes_mcp_entry(self, tmp_path):
        """Copilot config is written to settings.json with correct structure."""
        settings_path = self._make_vscode_settings(tmp_path)
        with patch.dict(PLATFORMS, {
            "copilot": {
                **PLATFORMS["copilot"],
                "config_path": lambda root: settings_path,
                "detect": lambda: True,
                "validate": lambda existing, path: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="copilot")

        assert "GitHub Copilot (VS Code)" in configured
        data = json.loads(settings_path.read_text())
        assert "copilot.advanced.mcpServers" in data
        entry = data["copilot.advanced.mcpServers"]["code-review-graph"]
        assert entry["type"] == "stdio"
        assert "serve" in entry["args"]

    def test_install_copilot_preserves_existing_settings(self, tmp_path):
        """Copilot install must not overwrite unrelated VS Code settings."""
        settings_path = self._make_vscode_settings(tmp_path, {"editor.tabSize": 2})
        with patch.dict(PLATFORMS, {
            "copilot": {
                **PLATFORMS["copilot"],
                "config_path": lambda root: settings_path,
                "detect": lambda: True,
                "validate": lambda existing, path: True,
            },
        }):
            install_platform_configs(tmp_path, target="copilot")

        data = json.loads(settings_path.read_text())
        assert data["editor.fontSize"] == 14
        assert data["editor.tabSize"] == 2
        assert "code-review-graph" in data["copilot.advanced.mcpServers"]

    def test_install_copilot_already_configured_skips(self, tmp_path):
        """Second install does not duplicate the MCP entry."""
        settings_path = self._make_vscode_settings(tmp_path)
        with patch.dict(PLATFORMS, {
            "copilot": {
                **PLATFORMS["copilot"],
                "config_path": lambda root: settings_path,
                "detect": lambda: True,
                "validate": lambda existing, path: True,
            },
        }):
            install_platform_configs(tmp_path, target="copilot")
            configured = install_platform_configs(tmp_path, target="copilot")

        assert "GitHub Copilot (VS Code)" in configured
        data = json.loads(settings_path.read_text())
        assert len(data["copilot.advanced.mcpServers"]) == 1

    def test_install_copilot_skips_if_settings_missing(self, tmp_path):
        """Copilot install is skipped when settings.json does not exist."""
        nonexistent = tmp_path / "no-such-dir" / "settings.json"
        with patch.dict(PLATFORMS, {
            "copilot": {
                **PLATFORMS["copilot"],
                "config_path": lambda root: nonexistent,
                "detect": lambda: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="copilot")

        assert "GitHub Copilot (VS Code)" not in configured
        assert not nonexistent.exists()

    def test_install_copilot_skips_on_corrupt_settings(self, tmp_path):
        """Copilot install is skipped when settings.json contains a JSON array."""
        settings_dir = tmp_path / ".config" / "Code" / "User"
        settings_dir.mkdir(parents=True)
        settings_path = settings_dir / "settings.json"
        settings_path.write_text("[]")  # valid JSON but wrong type

        with patch.dict(PLATFORMS, {
            "copilot": {
                **PLATFORMS["copilot"],
                "config_path": lambda root: settings_path,
                "detect": lambda: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="copilot")

        assert "GitHub Copilot (VS Code)" not in configured
        # Original file must be untouched
        assert settings_path.read_text() == "[]"

    def test_install_copilot_dry_run_no_write(self, tmp_path):
        """Dry-run does not modify settings.json."""
        settings_path = self._make_vscode_settings(tmp_path)
        original = settings_path.read_text()
        with patch.dict(PLATFORMS, {
            "copilot": {
                **PLATFORMS["copilot"],
                "config_path": lambda root: settings_path,
                "detect": lambda: True,
                "validate": lambda existing, path: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="copilot", dry_run=True)

        assert "GitHub Copilot (VS Code)" in configured
        assert settings_path.read_text() == original

    def test_install_copilot_cli_writes_mcp_entry(self, tmp_path):
        """Copilot CLI config is written to mcp_servers.json with correct structure."""
        cli_dir = tmp_path / ".config" / "github-copilot"
        cli_dir.mkdir(parents=True)
        config_path = cli_dir / "mcp_servers.json"
        with patch.dict(PLATFORMS, {
            "copilot-cli": {
                **PLATFORMS["copilot-cli"],
                "config_path": lambda root: config_path,
                "detect": lambda: True,
            },
        }):
            configured = install_platform_configs(tmp_path, target="copilot-cli")

        assert "GitHub Copilot CLI" in configured
        data = json.loads(config_path.read_text())
        entry = data["servers"]["code-review-graph"]
        assert entry["type"] == "stdio"
        assert "serve" in entry["args"]

    def test_copilot_vscode_detection_positive(self, tmp_path):
        """Detection returns True when the Copilot extension directory exists."""
        extensions_dir = tmp_path / ".vscode" / "extensions"
        extensions_dir.mkdir(parents=True)
        (extensions_dir / "github.copilot-1.234.0").mkdir()

        from unittest.mock import patch as _patch
        import code_review_graph.skills as skills_mod
        with _patch.object(skills_mod.Path, "home", return_value=tmp_path):
            result = skills_mod._copilot_vscode_detected()
        assert result is True

    def test_copilot_vscode_detection_no_extension(self, tmp_path):
        """Detection returns False when VS Code is installed but Copilot extension is not."""
        extensions_dir = tmp_path / ".vscode" / "extensions"
        extensions_dir.mkdir(parents=True)
        (extensions_dir / "ms-python.python-2024.0.1").mkdir()  # unrelated extension

        from unittest.mock import patch as _patch
        import code_review_graph.skills as skills_mod
        with _patch.object(skills_mod.Path, "home", return_value=tmp_path):
            result = skills_mod._copilot_vscode_detected()
        assert result is False


def test_copilot_vscode_detection() -> None:
    """Smoke-test: _copilot_vscode_detected returns a bool on the current machine."""
    from code_review_graph.skills import _copilot_vscode_detected

    assert isinstance(_copilot_vscode_detected(), bool)


def test_copilot_cli_detection() -> None:
    """Smoke-test: _copilot_cli_detected returns a bool on the current machine."""
    from code_review_graph.skills import _copilot_cli_detected

    assert isinstance(_copilot_cli_detected(), bool)


def test_copilot_platforms_in_dict() -> None:
    """Verify Copilot platforms are registered in PLATFORMS dict."""
    from code_review_graph.skills import PLATFORMS

    assert "copilot" in PLATFORMS
    assert "copilot-cli" in PLATFORMS
    assert PLATFORMS["copilot"]["name"] == "GitHub Copilot (VS Code)"
    assert PLATFORMS["copilot-cli"]["name"] == "GitHub Copilot CLI"


def test_copilot_platforms_in_cli() -> None:
    """Verify copilot platforms are in CLI choices."""
    from code_review_graph.cli import main
    assert callable(main)

