"""Tests for CodeMind CLI and core functionality."""

from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

from typer.testing import CliRunner

from codemind.cli import app
from codemind.license.license import LicenseState, FREE_FEATURES
from codemind.core.config import CodemindConfig
from codemind.core.project import CodemindProject
from codemind.core.constants import CODEMIND_DIR, KNOWLEDGE_FILES
from codemind.core.graph import (
    CodeGraph,
    GraphEdge,
    GraphNode,
    EDGE_INJECTS,
    NODE_CONTROLLER,
    NODE_REPOSITORY,
    NODE_SERVICE,
)

runner = CliRunner()


def _make_free_license() -> LicenseState:
    """A fresh free install identity (CodeMind is free — nothing to enforce)."""
    return LicenseState(
        license_key="CM-TEST-FREE-0000-0000",
        features=list(FREE_FEATURES),
    )


def _patch_license_allowed():
    """Isolate init tests from the real ~/.codemind/license.yml and the network."""
    free_state = _make_free_license()
    return patch.multiple(
        "codemind.cli",
        LicenseManager=MagicMock(
            return_value=MagicMock(
                exists=MagicMock(return_value=True),
                load=MagicMock(return_value=free_state),
                save=MagicMock(),
            )
        ),
        LicenseClient=MagicMock(
            return_value=MagicMock(
                generate_trial=MagicMock(return_value=free_state),
                validate=MagicMock(return_value=free_state),  # simulate server ok
                register_email=MagicMock(return_value=True),
            )
        ),
    )


class TestInit:
    """Tests for codemind init command."""

    def test_init_creates_codemind_dir(self, tmp_project: Path) -> None:
        """Init should create .codemind/ directory."""
        with _patch_license_allowed():
            result = runner.invoke(app, ["init", str(tmp_project), "--yes"])
        assert result.exit_code == 0
        assert (tmp_project / CODEMIND_DIR).exists()

    def test_init_creates_config(self, tmp_project: Path) -> None:
        """Init should create config.yml."""
        with _patch_license_allowed():
            runner.invoke(app, ["init", str(tmp_project), "--yes"])
        assert (tmp_project / CODEMIND_DIR / "config.yml").exists()

    def test_init_creates_knowledge_files(self, tmp_project: Path) -> None:
        """Init should create all knowledge markdown files."""
        with _patch_license_allowed():
            runner.invoke(app, ["init", str(tmp_project), "--yes"])
        for filename in KNOWLEDGE_FILES:
            assert (tmp_project / CODEMIND_DIR / filename).exists()

    def test_init_creates_subdirectories(self, tmp_project: Path) -> None:
        """Init should create modules/, templates/, tasks/ dirs."""
        with _patch_license_allowed():
            runner.invoke(app, ["init", str(tmp_project), "--yes"])
        assert (tmp_project / CODEMIND_DIR / "modules").is_dir()
        assert (tmp_project / CODEMIND_DIR / "templates").is_dir()
        assert (tmp_project / CODEMIND_DIR / "tasks").is_dir()

    def test_init_detects_spring_boot(self, tmp_project: Path) -> None:
        """Init should auto-detect Spring Boot from pom.xml."""
        with _patch_license_allowed():
            runner.invoke(app, ["init", str(tmp_project), "--yes"])
        config = CodemindConfig.load(tmp_project / CODEMIND_DIR / "config.yml")
        assert config.tech_stack.backend_framework == "spring-boot"

    def test_init_offline_is_safe(self, tmp_project: Path, tmp_path: Path, monkeypatch) -> None:
        """init must succeed with the license server unreachable (BLOCK-1)."""
        from codemind.license.license import LicenseManager as RealManager

        monkeypatch.setenv("CODEMIND_LICENSE_SERVER", "http://127.0.0.1:9")
        mgr = RealManager(tmp_path / "license.yml")
        with patch("codemind.cli.LicenseManager", return_value=mgr):
            result = runner.invoke(app, ["init", str(tmp_project), "--yes"])
        assert result.exit_code == 0
        assert (tmp_project / CODEMIND_DIR).exists()          # no rollback
        assert mgr.load().license_key.startswith("CM-")       # local identity created

    def test_init_with_name(self, tmp_project: Path) -> None:
        """Init with --name should set project name."""
        with _patch_license_allowed():
            runner.invoke(app, ["init", str(tmp_project), "--yes", "--name", "My Project"])
        config = CodemindConfig.load(tmp_project / CODEMIND_DIR / "config.yml")
        assert config.project_name == "My Project"


class TestProject:
    """Tests for CodemindProject class."""

    def test_is_initialized(self, initialized_project: CodemindProject) -> None:
        """Initialized project should report as initialized."""
        assert initialized_project.is_initialized

    def test_not_initialized(self, tmp_project: Path) -> None:
        """New directory should not be initialized."""
        project = CodemindProject(tmp_project)
        assert not project.is_initialized

    def test_find_project_from_subdirectory(self, initialized_project: CodemindProject) -> None:
        """Should find .codemind/ when starting from a subdirectory."""
        subdir = initialized_project.root / "src" / "main"
        subdir.mkdir(parents=True, exist_ok=True)

        found = CodemindProject.find_project(subdir)
        assert found is not None
        assert found.root == initialized_project.root

    def test_get_all_knowledge_content(self, initialized_project: CodemindProject) -> None:
        """Should return content of all knowledge files."""
        content = initialized_project.get_all_knowledge_content()
        assert "ARCHITECTURE.md" in content
        assert "DECISIONS.md" in content


class TestConfig:
    """Tests for CodemindConfig."""

    def test_save_and_load(self, tmp_path: Path) -> None:
        """Config should survive save/load cycle."""
        config = CodemindConfig(
            project_name="Test",
            project_description="A test",
        )
        config.tech_stack.backend_language = "java"
        config.tech_stack.backend_framework = "spring-boot"

        config_path = tmp_path / "config.yml"
        config.save(config_path)

        loaded = CodemindConfig.load(config_path)
        assert loaded.project_name == "Test"
        assert loaded.tech_stack.backend_language == "java"
        assert loaded.tech_stack.backend_framework == "spring-boot"

    def test_default_values(self) -> None:
        """New config should have sensible defaults."""
        config = CodemindConfig()
        assert config.ai.model == "claude-sonnet-4-5-20250929"
        assert config.mcp.port == 3333
        assert config.mcp.host == "127.0.0.1"


class TestStatus:
    """Tests for codemind status command."""

    def test_status_requires_init(self, tmp_project: Path) -> None:
        """Status should fail if not initialized."""
        result = runner.invoke(app, ["status", str(tmp_project)])
        assert result.exit_code == 1

    def test_status_shows_project_name(self, initialized_project: CodemindProject) -> None:
        """Status should display project name."""
        result = runner.invoke(app, ["status", str(initialized_project.root)])
        assert result.exit_code == 0
        assert "Test Project" in result.stdout


class TestDetectTechStack:
    """Tests for _detect_tech_stack with nested project structures."""

    def test_root_level_pom_still_detected(self, tmp_project: Path) -> None:
        """Root-level pom.xml should still be detected (regression guard)."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(tmp_project)
        assert result.backend_language == "java"
        assert result.backend_framework == "spring-boot"

    def test_nested_pom_detected(self, nested_project: Path) -> None:
        """pom.xml one level deep should be detected."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(nested_project)
        assert result.backend_language == "java"
        assert result.backend_framework == "spring-boot"

    def test_nested_angular_detected(self, nested_project: Path) -> None:
        """package.json + angular.json one level deep should be detected."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(nested_project)
        assert result.frontend_language == "typescript"
        assert result.frontend_framework == "angular"

    def test_nested_oracle_detected(self, nested_project: Path) -> None:
        """Oracle in deeply nested application.yml should be detected."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(nested_project)
        assert result.database_type == "oracle"

    def test_nested_keycloak_detected(self, nested_project: Path) -> None:
        """Keycloak in deeply nested application.yml should be detected."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(nested_project)
        assert result.auth_provider == "keycloak"

    def test_root_oracle_detected(self, tmp_project: Path) -> None:
        """Oracle from root src/main/resources/application.yml should be detected."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(tmp_project)
        assert result.database_type == "oracle"

    def test_root_keycloak_detected(self, tmp_project: Path) -> None:
        """Keycloak from root src/main/resources/application.yml should be detected."""
        from codemind.cli import _detect_tech_stack

        result = _detect_tech_stack(tmp_project)
        assert result.auth_provider == "keycloak"

    def test_init_yes_applies_detection(self, nested_project: Path) -> None:
        """codemind init --yes should auto-detect and save tech stack."""
        with _patch_license_allowed():
            result = runner.invoke(app, ["init", str(nested_project), "--yes"])
        assert result.exit_code == 0

        from codemind.core.config import CodemindConfig
        from codemind.core.constants import CODEMIND_DIR

        config = CodemindConfig.load(nested_project / CODEMIND_DIR / "config.yml")
        assert config.tech_stack.backend_framework == "spring-boot"
        assert config.tech_stack.frontend_framework == "angular"
        assert config.tech_stack.database_type == "oracle"
        assert config.tech_stack.auth_provider == "keycloak"


class TestNote:
    """Tests for codemind note command."""

    def test_note_appends_to_decisions(self, initialized_project: CodemindProject) -> None:
        """Note should append to DECISIONS.md."""
        result = runner.invoke(
            app,
            ["note", "Chose Keycloak for SSO", "--path", str(initialized_project.root)],
        )
        assert result.exit_code == 0

        decisions = initialized_project.knowledge_file("DECISIONS.md")
        content = decisions.read_text(encoding="utf-8")
        assert "Chose Keycloak for SSO" in content


class TestDecide:
    """Tests for codemind decide command."""

    def test_decide_creates_decisions_dir(self, initialized_project: CodemindProject) -> None:
        result = runner.invoke(
            app,
            [
                "decide", "Add email alert",
                "--path", str(initialized_project.root),
                "--components", "EmailService",
                "--reason", "Faculty must be notified",
            ],
        )
        assert result.exit_code == 0
        assert (initialized_project.codemind_dir / "decisions").is_dir()

    def test_decide_creates_md_file(self, initialized_project: CodemindProject) -> None:
        runner.invoke(
            app,
            [
                "decide", "Add KPI threshold check",
                "--path", str(initialized_project.root),
                "--components", "ThresholdService",
                "--reason", "Business requirement",
            ],
        )
        files = list((initialized_project.codemind_dir / "decisions").glob("*.md"))
        assert len(files) == 1

    def test_decide_content_has_summary(self, initialized_project: CodemindProject) -> None:
        runner.invoke(
            app,
            [
                "decide", "My unique summary text",
                "--path", str(initialized_project.root),
                "--components", "",
                "--reason", "Some reason",
            ],
        )
        files = list((initialized_project.codemind_dir / "decisions").glob("*.md"))
        content = files[0].read_text(encoding="utf-8")
        assert "My unique summary text" in content

    def test_decide_content_has_reason(self, initialized_project: CodemindProject) -> None:
        runner.invoke(
            app,
            [
                "decide", "Task",
                "--path", str(initialized_project.root),
                "--components", "",
                "--reason", "The specific business reason",
            ],
        )
        files = list((initialized_project.codemind_dir / "decisions").glob("*.md"))
        content = files[0].read_text(encoding="utf-8")
        assert "The specific business reason" in content

    def test_decide_marks_unknown_component_new(self, initialized_project: CodemindProject) -> None:
        runner.invoke(
            app,
            [
                "decide", "Task",
                "--path", str(initialized_project.root),
                "--components", "UnknownWidget",
                "--reason", "Reason",
            ],
        )
        files = list((initialized_project.codemind_dir / "decisions").glob("*.md"))
        content = files[0].read_text(encoding="utf-8")
        assert "UnknownWidget (new)" in content

    def test_decide_with_pattern_notes(self, initialized_project: CodemindProject) -> None:
        runner.invoke(
            app,
            [
                "decide", "Task",
                "--path", str(initialized_project.root),
                "--components", "",
                "--reason", "Reason",
                "--pattern", "Followed existing service pattern",
            ],
        )
        files = list((initialized_project.codemind_dir / "decisions").glob("*.md"))
        content = files[0].read_text(encoding="utf-8")
        assert "Followed existing service pattern" in content

    def test_decide_shows_confirmation(self, initialized_project: CodemindProject) -> None:
        result = runner.invoke(
            app,
            [
                "decide", "Add alert",
                "--path", str(initialized_project.root),
                "--components", "",
                "--reason", "Reason",
            ],
        )
        assert "Decision recorded" in result.stdout

    def test_decide_requires_init(self, tmp_project: Path) -> None:
        result = runner.invoke(
            app,
            ["decide", "Task", "--path", str(tmp_project), "--reason", "R"],
        )
        assert result.exit_code == 1


class TestDecisions:
    """Tests for codemind decisions command."""

    def _write_decision(self, codemind_dir: Path, filename: str, summary: str) -> None:
        d = codemind_dir / "decisions"
        d.mkdir(exist_ok=True)
        (d / filename).write_text(f"# {summary}\n\n## Why\nSome reason\n", encoding="utf-8")

    def test_decisions_empty_message(self, initialized_project: CodemindProject) -> None:
        result = runner.invoke(
            app, ["decisions", "--path", str(initialized_project.root)]
        )
        assert result.exit_code == 0
        assert "No decisions recorded yet" in result.stdout

    def test_decisions_lists_files(self, initialized_project: CodemindProject) -> None:
        self._write_decision(
            initialized_project.codemind_dir,
            "2026-02-22-0100-add-email-alert.md",
            "Add email alert",
        )
        result = runner.invoke(
            app, ["decisions", "--path", str(initialized_project.root)]
        )
        assert result.exit_code == 0
        assert "2026-02-22-0100-add-email-alert.md" in result.stdout

    def test_decisions_shows_summary(self, initialized_project: CodemindProject) -> None:
        self._write_decision(
            initialized_project.codemind_dir,
            "2026-02-22-0100-add-email-alert.md",
            "Add email alert on KPI drop",
        )
        result = runner.invoke(
            app, ["decisions", "--path", str(initialized_project.root)]
        )
        assert "Add email alert on KPI drop" in result.stdout

    def test_decisions_show_by_slug(self, initialized_project: CodemindProject) -> None:
        self._write_decision(
            initialized_project.codemind_dir,
            "2026-02-22-0100-add-email-alert.md",
            "Add email alert on KPI drop",
        )
        result = runner.invoke(
            app,
            ["decisions", "--path", str(initialized_project.root), "--show", "email-alert"],
        )
        assert result.exit_code == 0
        assert "Add email alert on KPI drop" in result.stdout

    def test_decisions_show_not_found(self, initialized_project: CodemindProject) -> None:
        self._write_decision(
            initialized_project.codemind_dir,
            "2026-02-22-0100-some-task.md",
            "Some task",
        )
        result = runner.invoke(
            app,
            ["decisions", "--path", str(initialized_project.root), "--show", "nonexistent-slug"],
        )
        assert result.exit_code == 1

    def test_decisions_limit(self, initialized_project: CodemindProject) -> None:
        for i in range(8):
            self._write_decision(
                initialized_project.codemind_dir,
                f"2026-02-{i+1:02d}-0000-task-{i}.md",
                f"Task {i}",
            )
        result = runner.invoke(
            app, ["decisions", "--path", str(initialized_project.root), "--limit", "3"]
        )
        # Should show 3 of 8 total
        assert "3 of 8 total" in result.stdout


class TestInstallHook:
    """Tests for codemind install-hook command."""

    def _init_git(self, tmp_path: Path) -> Path:
        """Create a minimal git repo structure (no .codemind needed)."""
        (tmp_path / ".git" / "hooks").mkdir(parents=True)
        return tmp_path

    def test_install_creates_hook_file(self, tmp_path: Path) -> None:
        project_dir = self._init_git(tmp_path)
        result = runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        assert result.exit_code == 0
        hook = project_dir / ".git" / "hooks" / "pre-commit"
        assert hook.exists()

    def test_install_hook_contains_check_command(self, tmp_path: Path) -> None:
        project_dir = self._init_git(tmp_path)
        runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        content = (project_dir / ".git" / "hooks" / "pre-commit").read_text()
        assert "codemind check --pre-commit" in content

    def test_install_hook_is_executable(self, tmp_path: Path) -> None:
        import stat
        project_dir = self._init_git(tmp_path)
        runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        hook = project_dir / ".git" / "hooks" / "pre-commit"
        mode = hook.stat().st_mode
        assert mode & stat.S_IXUSR

    def test_install_hook_idempotent(self, tmp_path: Path) -> None:
        """Running install twice should not duplicate — just report already installed."""
        project_dir = self._init_git(tmp_path)
        runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        result = runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        assert result.exit_code == 0
        assert "already installed" in result.stdout

    def test_uninstall_removes_hook(self, tmp_path: Path) -> None:
        project_dir = self._init_git(tmp_path)
        runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        result = runner.invoke(app, ["install-hook", "--path", str(project_dir), "--uninstall"])
        assert result.exit_code == 0
        assert not (project_dir / ".git" / "hooks" / "pre-commit").exists()

    def test_uninstall_no_hook_is_graceful(self, tmp_path: Path) -> None:
        project_dir = self._init_git(tmp_path)
        result = runner.invoke(app, ["install-hook", "--path", str(project_dir), "--uninstall"])
        assert result.exit_code == 0

    def test_install_outside_git_repo_fails(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["install-hook", "--path", str(tmp_path)])
        assert result.exit_code == 1

    def test_install_does_not_overwrite_existing_foreign_hook(self, tmp_path: Path) -> None:
        """A hook not created by CodeMind should not be silently overwritten."""
        project_dir = self._init_git(tmp_path)
        hook = project_dir / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho 'custom hook'\n")
        result = runner.invoke(app, ["install-hook", "--path", str(project_dir)])
        assert result.exit_code != 0 or "manually" in result.stdout
        # Original hook must be untouched
        assert "custom hook" in hook.read_text()


# ── Helpers shared by Pro AI tests ────────────────────────────────────────────


def _init_codemind(tmp_path: Path) -> Path:
    """Create a minimal initialized .codemind/ (dir + config.yml) in tmp_path."""
    codemind_dir = tmp_path / ".codemind"
    codemind_dir.mkdir(exist_ok=True)
    (codemind_dir / "config.yml").write_text(
        "project_name: test\nproject_id: test-id\n", encoding="utf-8"
    )
    return codemind_dir


def _make_small_graph() -> CodeGraph:
    """Build a tiny graph: controller → service → repository."""
    g = CodeGraph.empty("test-project")
    svc = GraphNode(
        id="com.example.KpiService", name="KpiService", type=NODE_SERVICE,
        language="java", package="com.example", file="KpiService.java",
    )
    ctrl = GraphNode(
        id="com.example.KpiController", name="KpiController", type=NODE_CONTROLLER,
        language="java", package="com.example", file="KpiController.java",
    )
    repo = GraphNode(
        id="com.example.KpiRepository", name="KpiRepository", type=NODE_REPOSITORY,
        language="java", package="com.example", file="KpiRepository.java",
    )
    g.add_node(svc)
    g.add_node(ctrl)
    g.add_node(repo)
    g.add_edge(GraphEdge(source=ctrl.id, target=svc.id, kind=EDGE_INJECTS))
    g.add_edge(GraphEdge(source=svc.id, target=repo.id, kind=EDGE_INJECTS))
    return g


# ── TestReview ────────────────────────────────────────────────────────────────


class TestReview:
    """Tests for codemind review command (Pro AI)."""

    def test_exits_without_api_key(self, tmp_path: Path) -> None:
        """review should exit 1 when ANTHROPIC_API_KEY is not set."""
        _init_codemind(tmp_path)
        with patch.dict("os.environ", {}, clear=True):
            result = runner.invoke(app, ["review", "--path", str(tmp_path)])
        assert result.exit_code == 1
        assert "ANTHROPIC_API_KEY" in result.stdout

    def test_exits_when_no_graph(self, tmp_path: Path) -> None:
        """review should exit 1 when graph.json is absent."""
        _init_codemind(tmp_path)
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=None):
                result = runner.invoke(app, ["review", "--path", str(tmp_path)])
        assert result.exit_code == 1
        assert "scan" in result.stdout.lower()

    def test_generates_review_and_writes_file(self, tmp_path: Path) -> None:
        """review should call Claude, print the result, and write REVIEW.md."""
        codemind_dir = _init_codemind(tmp_path)
        graph = _make_small_graph()

        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## Architecture Review\n\n### Strengths\n- Good.",
                ):
                    result = runner.invoke(app, ["review", "--path", str(tmp_path)])

        assert result.exit_code == 0
        assert "Architecture Review" in result.stdout
        assert (codemind_dir / "REVIEW.md").exists()

    def test_cached_review_shows_cached_indicator(self, tmp_path: Path) -> None:
        """review should indicate when result is served from cache."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## Review",
                ) as mock_claude:
                    runner.invoke(app, ["review", "--path", str(tmp_path)])
                    result = runner.invoke(app, ["review", "--path", str(tmp_path)])

        assert result.exit_code == 0
        assert mock_claude.call_count == 1
        assert "cached" in result.stdout.lower()

    def test_force_flag_bypasses_cache(self, tmp_path: Path) -> None:
        """review --force should regenerate even when cache exists."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## Review",
                ) as mock_claude:
                    runner.invoke(app, ["review", "--path", str(tmp_path)])
                    runner.invoke(app, ["review", "--path", str(tmp_path), "--force"])

        assert mock_claude.call_count == 2


# ── TestBrief ─────────────────────────────────────────────────────────────────


class TestBrief:
    """Tests for codemind brief command (Pro AI)."""

    def test_exits_without_api_key(self, tmp_path: Path) -> None:
        _init_codemind(tmp_path)
        with patch.dict("os.environ", {}, clear=True):
            result = runner.invoke(app, ["brief", "--path", str(tmp_path)])
        assert result.exit_code == 1
        assert "ANTHROPIC_API_KEY" in result.stdout

    def test_exits_when_no_graph(self, tmp_path: Path) -> None:
        _init_codemind(tmp_path)
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=None):
                result = runner.invoke(app, ["brief", "--path", str(tmp_path)])
        assert result.exit_code == 1

    def test_generates_brief_and_writes_file(self, tmp_path: Path) -> None:
        codemind_dir = _init_codemind(tmp_path)
        graph = _make_small_graph()

        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## Developer Onboarding Brief\n\n### What This Does",
                ):
                    result = runner.invoke(app, ["brief", "--path", str(tmp_path)])

        assert result.exit_code == 0
        assert "Onboarding" in result.stdout
        assert (codemind_dir / "BRIEF.md").exists()

    def test_cached_brief_not_recalculated(self, tmp_path: Path) -> None:
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## Brief",
                ) as mock_claude:
                    runner.invoke(app, ["brief", "--path", str(tmp_path)])
                    runner.invoke(app, ["brief", "--path", str(tmp_path)])

        assert mock_claude.call_count == 1

    def test_force_regenerates(self, tmp_path: Path) -> None:
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## Brief",
                ) as mock_claude:
                    runner.invoke(app, ["brief", "--path", str(tmp_path)])
                    runner.invoke(app, ["brief", "--path", str(tmp_path), "--force"])

        assert mock_claude.call_count == 2


# ── TestImpact ────────────────────────────────────────────────────────────────


class TestImpact:
    """Tests for codemind impact command."""

    def test_exits_when_no_graph(self, tmp_path: Path) -> None:
        _init_codemind(tmp_path)
        with patch("codemind.graph.store.GraphStore.load", return_value=None):
            result = runner.invoke(app, ["impact", "KpiService", "--path", str(tmp_path)])
        assert result.exit_code == 1

    def test_structural_impact_found(self, tmp_path: Path) -> None:
        """impact without --ai shows structural BFS result."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()
        with patch("codemind.graph.store.GraphStore.load", return_value=graph):
            result = runner.invoke(app, ["impact", "KpiRepository", "--path", str(tmp_path)])
        assert result.exit_code == 0
        # KpiService injects KpiRepository → KpiService is a dependent
        assert "KpiService" in result.stdout or "KpiRepository" in result.stdout

    def test_unknown_component_exits(self, tmp_path: Path) -> None:
        _init_codemind(tmp_path)
        graph = _make_small_graph()
        with patch("codemind.graph.store.GraphStore.load", return_value=graph):
            result = runner.invoke(app, ["impact", "GhostService", "--path", str(tmp_path)])
        assert result.exit_code == 1
        assert "not found" in result.stdout.lower()

    def test_ai_flag_calls_claude(self, tmp_path: Path) -> None:
        """impact --ai should call predict_impact and include AI output."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch(
                    "codemind.ai.pro_features._call_claude",
                    return_value="## AI Impact Prediction\n\n🔴 HIGH",
                ):
                    result = runner.invoke(
                        app,
                        ["impact", "KpiRepository", "--path", str(tmp_path), "--ai"],
                    )
        assert result.exit_code == 0
        assert "HIGH" in result.stdout or "AI" in result.stdout

    def test_ai_flag_without_key_exits(self, tmp_path: Path) -> None:
        """impact --ai without API key should exit 1."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()
        with patch.dict("os.environ", {}, clear=True):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                result = runner.invoke(
                    app,
                    ["impact", "KpiRepository", "--path", str(tmp_path), "--ai"],
                )
        assert result.exit_code == 1
        assert "ANTHROPIC_API_KEY" in result.stdout

    def test_no_ai_flag_does_not_call_claude(self, tmp_path: Path) -> None:
        """impact without --ai must not invoke Claude even if key is set."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test"}):
            with patch("codemind.graph.store.GraphStore.load", return_value=graph):
                with patch("codemind.ai.pro_features._call_claude") as mock_claude:
                    runner.invoke(app, ["impact", "KpiRepository", "--path", str(tmp_path)])
        mock_claude.assert_not_called()


# ══════════════════════════════════════════════════════════════
# WATCH command
# ══════════════════════════════════════════════════════════════


class TestWatch:
    """Tests for codemind watch command."""

    def test_watch_no_graph_exits_with_error(self, tmp_path: Path) -> None:
        """watch must fail gracefully when graph.json does not exist."""
        _init_codemind(tmp_path)
        result = runner.invoke(app, ["watch", "--path", str(tmp_path)])
        assert result.exit_code == 1
        assert "codemind scan" in result.stdout

    def test_watch_starts_watcher_and_stops_on_keyboard_interrupt(
        self, tmp_path: Path
    ) -> None:
        """watch starts CodeMindWatcher and exits cleanly on KeyboardInterrupt."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        mock_watcher = MagicMock()
        mock_watcher.__enter__ = MagicMock(return_value=mock_watcher)
        mock_watcher.__exit__ = MagicMock(return_value=False)

        with patch("codemind.graph.store.GraphStore.load", return_value=graph):
            with patch("codemind.watcher.handler.CodeMindWatcher", return_value=mock_watcher):
                with patch("time.sleep", side_effect=KeyboardInterrupt):
                    result = runner.invoke(app, ["watch", "--path", str(tmp_path)])

        assert result.exit_code == 0
        assert "Watcher active" in result.stdout

    def test_watch_prints_node_and_edge_count(self, tmp_path: Path) -> None:
        """watch prints node and edge counts from the loaded graph."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        mock_watcher = MagicMock()
        mock_watcher.__enter__ = MagicMock(return_value=mock_watcher)
        mock_watcher.__exit__ = MagicMock(return_value=False)

        with patch("codemind.graph.store.GraphStore.load", return_value=graph):
            with patch("codemind.watcher.handler.CodeMindWatcher", return_value=mock_watcher):
                with patch("time.sleep", side_effect=KeyboardInterrupt):
                    result = runner.invoke(app, ["watch", "--path", str(tmp_path)])

        assert str(len(graph.nodes)) in result.stdout
        assert str(len(graph.edges)) in result.stdout

    def test_watch_passes_project_root_to_watcher(self, tmp_path: Path) -> None:
        """CodeMindWatcher must be initialised with the correct project root."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        mock_watcher = MagicMock()
        mock_watcher.__enter__ = MagicMock(return_value=mock_watcher)
        mock_watcher.__exit__ = MagicMock(return_value=False)

        with patch("codemind.graph.store.GraphStore.load", return_value=graph):
            with patch("codemind.watcher.handler.CodeMindWatcher", return_value=mock_watcher) as MockW:
                with patch("time.sleep", side_effect=KeyboardInterrupt):
                    runner.invoke(app, ["watch", "--path", str(tmp_path)])

        assert MockW.call_args is not None
        # project_root is the second positional arg: CodeMindWatcher(graph, root, codemind_dir, ...)
        passed_root = MockW.call_args[0][1]
        assert passed_root == tmp_path

    def test_watch_stopped_message_on_ctrl_c(self, tmp_path: Path) -> None:
        """Ctrl+C must print the 'Watcher stopped' message."""
        _init_codemind(tmp_path)
        graph = _make_small_graph()

        mock_watcher = MagicMock()
        mock_watcher.__enter__ = MagicMock(return_value=mock_watcher)
        mock_watcher.__exit__ = MagicMock(return_value=False)

        with patch("codemind.graph.store.GraphStore.load", return_value=graph):
            with patch("codemind.watcher.handler.CodeMindWatcher", return_value=mock_watcher):
                with patch("time.sleep", side_effect=KeyboardInterrupt):
                    result = runner.invoke(app, ["watch", "--path", str(tmp_path)])

        assert "stopped" in result.stdout.lower()


class TestSupportCommand:
    """codemind support — the discoverable home for the donation ask."""

    def test_support_works_offline_with_paypal_url(self) -> None:
        """No cache + unreachable server → bundled default still renders."""
        from codemind.license.pricing import DEFAULT_DONATION_URL, GITHUB_REPO_URL

        result = runner.invoke(app, ["support"])
        assert result.exit_code == 0
        assert "paypal.me" in result.stdout
        assert DEFAULT_DONATION_URL.split("/")[-1] in result.stdout
        assert "github.com" in result.stdout
        assert "star" in result.stdout.lower()

    def test_support_renders_freemium_from_cached_config(self) -> None:
        """mode=freemium + paid.enabled → paid offer rendered, no code change."""
        from codemind.license.pricing import save_cache

        save_cache(
            {
                "mode": "freemium",
                "donation": {"enabled": True, "url": "https://paypal.me/x", "message": "m"},
                "paid": {
                    "enabled": True,
                    "price_display": "$10/mo",
                    "checkout_url": "https://buy.example/pro",
                },
                "config_version": 2,
            }
        )
        result = runner.invoke(app, ["support"])
        assert result.exit_code == 0
        assert "$10/mo" in result.stdout


class TestDonationTouchpoints:
    """Exactly three touchpoints: init (once ever), support, status footer."""

    def test_init_donation_note_shown_once_ever(self, tmp_project: Path, tmp_path: Path) -> None:
        """First init prints the warm note; any later init never repeats it."""
        with _patch_license_allowed():
            first = runner.invoke(app, ["init", str(tmp_project), "--yes"])
        assert first.exit_code == 0
        assert "paypal.me" in first.stdout
        assert "codemind support" in first.stdout

        # A different project, same machine — global flag suppresses the note.
        second_dir = tmp_path / "second-project"
        second_dir.mkdir()
        with _patch_license_allowed():
            second = runner.invoke(app, ["init", str(second_dir), "--yes"])
        assert second.exit_code == 0
        assert "paypal.me" not in second.stdout

    def test_init_donation_note_sets_state_flag(self, tmp_project: Path) -> None:
        from codemind.license.state import get_flag

        with _patch_license_allowed():
            runner.invoke(app, ["init", str(tmp_project), "--yes"])
        assert get_flag("donation_note_shown") is True

    def test_status_shows_support_footer(self, initialized_project: CodemindProject) -> None:
        """status ends with exactly one dim support line."""
        result = runner.invoke(app, ["status", str(initialized_project.root)])
        assert result.exit_code == 0
        assert "codemind support" in result.stdout
        assert "Free & open source" in result.stdout

    def test_scan_output_has_no_donation_ask(self, initialized_project: CodemindProject) -> None:
        """No per-command hints: scan must not carry the donation ask."""
        with _patch_license_allowed():
            result = runner.invoke(app, ["scan", str(initialized_project.root)])
        assert "paypal.me" not in result.stdout


class TestScanEmailAskedOnce:
    """The optional email backfill asks once ever — a skip is final."""

    def _state(self) -> LicenseState:
        return LicenseState(license_key="CM-TEST-FREE-0000-0000", email="")

    def test_backfill_prompts_then_never_again(self, monkeypatch) -> None:
        import sys

        from codemind.cli import _maybe_backfill_email

        fake_stdin = MagicMock()
        fake_stdin.isatty.return_value = True
        monkeypatch.setattr(sys, "stdin", fake_stdin)

        with patch("codemind.cli._ask_optional_email", return_value="") as ask:
            _maybe_backfill_email(self._state(), MagicMock())
            assert ask.call_count == 1  # user pressed Enter to skip
            _maybe_backfill_email(self._state(), MagicMock())
            assert ask.call_count == 1  # skip is remembered — never re-asks

    def test_backfill_never_prompts_without_tty(self, monkeypatch) -> None:
        """Pipes/CI must never block on a prompt."""
        import sys

        from codemind.cli import _maybe_backfill_email

        fake_stdin = MagicMock()
        fake_stdin.isatty.return_value = False
        monkeypatch.setattr(sys, "stdin", fake_stdin)

        with patch("codemind.cli._ask_optional_email") as ask:
            _maybe_backfill_email(self._state(), MagicMock())
        ask.assert_not_called()

    def test_backfill_saves_entered_email(self, monkeypatch) -> None:
        import sys

        from codemind.cli import _maybe_backfill_email

        fake_stdin = MagicMock()
        fake_stdin.isatty.return_value = True
        monkeypatch.setattr(sys, "stdin", fake_stdin)

        state = self._state()
        mgr = MagicMock()
        with patch("codemind.cli._ask_optional_email", return_value="a@b.co"), \
             patch("codemind.cli.LicenseClient") as client:
            _maybe_backfill_email(state, mgr)

        assert state.email == "a@b.co"
        mgr.save.assert_called_once_with(state)
        client.return_value.register_email.assert_called_once()
