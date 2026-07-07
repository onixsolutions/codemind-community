"""Tests for connection_builder.py — import resolution and connection mapping."""

from __future__ import annotations

from pathlib import Path

import pytest

from codemind.knowledge.connection_builder import (
    ConnectionBuilder,
    apply_connections,
    _resolve_java_imports,
    _resolve_java_injections,
    _resolve_ts_imports,
)
from codemind.knowledge.index_builder import ComponentEntry, ProjectIndex


# ── Helpers ───────────────────────────────────────────────────────────────────


def _comp(
    name: str,
    *,
    type: str = "service",
    language: str = "java",
    package: str = "com.app.business.service",
    file: str = "src/Service.java",
) -> ComponentEntry:
    return ComponentEntry(
        name=name,
        type=type,
        language=language,
        package=package,
        file=file,
    )


def _ts_comp(name: str, file: str, type: str = "service") -> ComponentEntry:
    return ComponentEntry(
        name=name,
        type=type,
        language="typescript",
        package="app/services",
        file=file,
    )


def _make_index(components: list[ComponentEntry]) -> ProjectIndex:
    idx = ProjectIndex.__new__(ProjectIndex)
    idx.components = components
    idx.dependencies = []
    return idx


# ── Java import resolution ────────────────────────────────────────────────────


class TestResolveJavaImports:
    def test_fqn_resolved_to_simple_name(self):
        name_set = {"UserService", "UserRepository"}
        result = _resolve_java_imports(
            ["com.app.business.service.UserService"], name_set
        )
        assert result == ["UserService"]

    def test_unknown_class_skipped(self):
        name_set = {"UserService"}
        result = _resolve_java_imports(["com.app.business.service.OtherThing"], name_set)
        assert result == []

    def test_stdlib_prefixes_skipped(self):
        name_set = {"ArrayList"}
        result = _resolve_java_imports(["java.util.ArrayList"], name_set)
        assert result == []

    def test_spring_prefixes_skipped(self):
        name_set = {"Autowired"}
        result = _resolve_java_imports(["org.springframework.beans.factory.annotation.Autowired"], name_set)
        assert result == []

    def test_wildcard_import_skipped(self):
        name_set = {"UserService"}
        result = _resolve_java_imports(["com.app.business.service.*"], name_set)
        assert result == []

    def test_multiple_imports(self):
        name_set = {"UserService", "UserRepository", "UserController"}
        imports = [
            "com.app.business.service.UserService",
            "com.app.business.repository.UserRepository",
            "java.util.List",
        ]
        result = _resolve_java_imports(imports, name_set)
        assert set(result) == {"UserService", "UserRepository"}

    def test_jakarta_prefix_skipped(self):
        name_set = {"Entity"}
        result = _resolve_java_imports(["jakarta.persistence.Entity"], name_set)
        assert result == []

    def test_empty_imports(self):
        assert _resolve_java_imports([], {"UserService"}) == []


# ── TypeScript import resolution ──────────────────────────────────────────────


class TestResolveTsImports:
    def _make_stem_map(self):
        """dept-service.ts → DepartmentService"""
        return {
            "dept-service": ["DepartmentService"],
            "user.service": ["UserService"],
            "user": ["UserService"],
            "auth-guard": ["AuthGuard"],
        }

    def test_relative_path_resolved(self):
        stem_map = self._make_stem_map()
        name_set = {"DepartmentService"}
        result = _resolve_ts_imports(
            ["../../../../services/dept-service"], name_set, stem_map
        )
        assert result == ["DepartmentService"]

    def test_angular_convention_stem(self):
        """user.service → resolved via dot-split to 'user'"""
        stem_map = self._make_stem_map()
        name_set = {"UserService"}
        result = _resolve_ts_imports(
            ["./user.service"], name_set, stem_map
        )
        assert result == ["UserService"]

    def test_external_packages_skipped(self):
        stem_map = self._make_stem_map()
        name_set = {"UserService"}
        result = _resolve_ts_imports(
            ["@angular/core", "rxjs", "primeng/table"], name_set, stem_map
        )
        assert result == []

    def test_non_relative_skipped(self):
        stem_map = self._make_stem_map()
        name_set = {"UserService"}
        result = _resolve_ts_imports(["some-package"], name_set, stem_map)
        assert result == []

    def test_unknown_stem_skipped(self):
        stem_map = self._make_stem_map()
        name_set = {"UserService"}
        result = _resolve_ts_imports(["./unknown-thing"], name_set, stem_map)
        assert result == []

    def test_multiple_imports(self):
        stem_map = self._make_stem_map()
        name_set = {"DepartmentService", "UserService"}
        result = _resolve_ts_imports(
            ["../../../../services/dept-service", "./user.service"],
            name_set,
            stem_map,
        )
        assert set(result) == {"DepartmentService", "UserService"}

    def test_empty_imports(self):
        assert _resolve_ts_imports([], {"UserService"}, {}) == []


# ── ConnectionBuilder.build ───────────────────────────────────────────────────


class TestConnectionBuilderBuild:
    def _make_result(
        self, comp_name: str, file_path: Path, imports: list[str]
    ):
        """Create a real AnalyzerResult with one AnalyzedClass."""
        from codemind.analyzer.base import AnalyzedClass, AnalyzerResult

        cls = AnalyzedClass(
            name=comp_name,
            class_type="service",
            package="com.app",
            file_path=file_path,
            imports=imports,
        )
        return AnalyzerResult(language="java", files_analyzed=1, classes=[cls])

    def test_java_uses_relationship(self, tmp_path):
        svc = _comp("UserService", file="src/UserService.java")
        repo = _comp("UserRepository", type="repository", file="src/UserRepository.java")
        index = _make_index([svc, repo])

        svc_path = tmp_path / "src" / "UserService.java"
        result = self._make_result(
            "UserService",
            svc_path,
            ["com.app.business.repository.UserRepository"],
        )

        conn_data = ConnectionBuilder().build(index, [result], tmp_path)

        assert "UserRepository" in conn_data["uses"].get("UserService", [])
        assert "UserService" in conn_data["used_by"].get("UserRepository", [])

    def test_self_references_excluded(self, tmp_path):
        svc = _comp("UserService", file="src/UserService.java")
        index = _make_index([svc])

        svc_path = tmp_path / "src" / "UserService.java"
        result = self._make_result(
            "UserService",
            svc_path,
            ["com.app.business.service.UserService"],
        )

        conn_data = ConnectionBuilder().build(index, [result], tmp_path)
        # UserService should NOT list itself
        assert "UserService" not in conn_data["uses"].get("UserService", [])

    def test_empty_results(self, tmp_path):
        svc = _comp("UserService")
        index = _make_index([svc])
        conn_data = ConnectionBuilder().build(index, [], tmp_path)
        assert conn_data["uses"] == {}
        assert conn_data["used_by"] == {}

    def test_bidirectional_consistency(self, tmp_path):
        a = _comp("A", file="src/A.java")
        b = _comp("B", file="src/B.java")
        index = _make_index([a, b])

        a_path = tmp_path / "src" / "A.java"
        result = self._make_result("A", a_path, ["com.app.B"])

        conn_data = ConnectionBuilder().build(index, [result], tmp_path)

        assert "B" in conn_data["uses"].get("A", [])
        assert "A" in conn_data["used_by"].get("B", [])


# ── ConnectionBuilder.api_mapping ─────────────────────────────────────────────


class TestApiMapping:
    def _make_java_ctrl(self, name: str) -> ComponentEntry:
        return ComponentEntry(
            name=name, type="controller", language="java",
            package="com.app.ctrl", file="src/Ctrl.java",
        )

    def _make_ts_svc(self, name: str) -> ComponentEntry:
        return ComponentEntry(
            name=name, type="service", language="typescript",
            package="app/services", file="src/svc.ts",
        )

    def test_matched_by_shared_word(self):
        comps = [
            self._make_java_ctrl("DepartmentController"),
            self._make_ts_svc("DepartmentService"),
        ]
        mapping = ConnectionBuilder().api_mapping(comps)
        assert ("DepartmentService", "DepartmentController") in mapping

    def test_no_match_for_unrelated_names(self):
        comps = [
            self._make_java_ctrl("UserController"),
            self._make_ts_svc("DepartmentService"),
        ]
        mapping = ConnectionBuilder().api_mapping(comps)
        assert mapping == []

    def test_no_duplicate_pairs(self):
        comps = [
            self._make_java_ctrl("DepartmentController"),
            self._make_ts_svc("DepartmentManagementService"),
        ]
        mapping = ConnectionBuilder().api_mapping(comps)
        # Should appear exactly once
        assert len([p for p in mapping if p[1] == "DepartmentController"]) == 1

    def test_short_words_ignored(self):
        """Words < 3 chars should not create matches."""
        comps = [
            self._make_java_ctrl("KpiController"),
            self._make_ts_svc("KpiService"),
        ]
        # 'kpi' is in the exclusion list
        mapping = ConnectionBuilder().api_mapping(comps)
        assert mapping == []

    def test_empty_components(self):
        assert ConnectionBuilder().api_mapping([]) == []

    def test_returns_sorted(self):
        comps = [
            self._make_java_ctrl("ZetaController"),
            self._make_ts_svc("ZetaService"),
            self._make_java_ctrl("AlphaController"),
            self._make_ts_svc("AlphaService"),
        ]
        mapping = ConnectionBuilder().api_mapping(comps)
        assert mapping == sorted(mapping)


# ── apply_connections ─────────────────────────────────────────────────────────


class TestApplyConnections:
    def test_uses_written_to_component(self):
        svc = _comp("UserService")
        repo = _comp("UserRepository")
        comps = [svc, repo]

        apply_connections(comps, {
            "uses": {"UserService": ["UserRepository"]},
            "used_by": {"UserRepository": ["UserService"]},
        })

        assert svc.uses == ["UserRepository"]
        assert repo.used_by == ["UserService"]

    def test_unconnected_components_unchanged(self):
        svc = _comp("UserService")
        comps = [svc]

        apply_connections(comps, {"uses": {}, "used_by": {}})

        assert svc.uses == []
        assert svc.used_by == []

    def test_missing_keys_do_not_crash(self):
        svc = _comp("UserService")
        apply_connections([svc], {})  # no 'uses' or 'used_by' keys

    def test_component_not_in_conn_data_untouched(self):
        svc = _comp("UserService")
        repo = _comp("UserRepository")
        comps = [svc, repo]

        apply_connections(comps, {
            "uses": {"UserService": ["UserRepository"]},
            "used_by": {},
        })

        # repo.used_by was not set in conn_data, stays empty
        assert repo.used_by == []


# ── Same-package dependency via injected_types ────────────────────────────────


class TestResolveJavaInjections:
    def test_resolves_simple_name_in_name_set(self):
        name_set = {"EmailService", "UserRepository"}
        result = _resolve_java_injections(["EmailService"], name_set)
        assert "EmailService" in result

    def test_unknown_type_not_resolved(self):
        name_set = {"EmailService"}
        result = _resolve_java_injections(["NotInIndex"], name_set)
        assert result == []

    def test_multiple_types_partial_match(self):
        name_set = {"EmailService"}
        result = _resolve_java_injections(["EmailService", "String", "List"], name_set)
        assert result == ["EmailService"]

    def test_empty_injected_types(self):
        assert _resolve_java_injections([], {"EmailService"}) == []

    def test_empty_name_set(self):
        assert _resolve_java_injections(["EmailService"], set()) == []


class TestSamePackageDependency:
    """Same-package deps have no import statement — must be found via injected_types."""

    def _make_result_with_injections(
        self, comp_name: str, file_path: Path, injected_types: list[str]
    ):
        from codemind.analyzer.base import AnalyzedClass, AnalyzerResult

        cls = AnalyzedClass(
            name=comp_name,
            class_type="service",
            package="com.app.kpi.auth.jwt.services",
            file_path=file_path,
            imports=[],  # No imports — same-package classes need no import
            injected_types=injected_types,
        )
        return AnalyzerResult(language="java", files_analyzed=1, classes=[cls])

    def test_same_package_dep_detected(self, tmp_path):
        """PasswordResetService → EmailService (no import, same package)."""
        email_svc = _comp("EmailService", file="src/EmailService.java")
        reset_svc = _comp("PasswordResetService", file="src/PasswordResetService.java")
        index = _make_index([email_svc, reset_svc])

        reset_path = tmp_path / "src" / "PasswordResetService.java"
        result = self._make_result_with_injections(
            "PasswordResetService", reset_path, ["EmailService"]
        )

        conn_data = ConnectionBuilder().build(index, [result], tmp_path)

        assert "EmailService" in conn_data["uses"].get("PasswordResetService", [])
        assert "PasswordResetService" in conn_data["used_by"].get("EmailService", [])

    def test_both_import_and_injection_sources_combined(self, tmp_path):
        """Both import-based and injection-based deps are merged without duplicates."""
        from codemind.analyzer.base import AnalyzedClass, AnalyzerResult

        email_svc = _comp("EmailService", file="src/EmailService.java")
        user_repo = _comp("UserRepository", type="repository", file="src/UserRepository.java")
        reset_svc = _comp("PasswordResetService", file="src/PasswordResetService.java")
        index = _make_index([email_svc, user_repo, reset_svc])

        reset_path = tmp_path / "src" / "PasswordResetService.java"
        # UserRepository via import (cross-package), EmailService via injection (same-package)
        cls = AnalyzedClass(
            name="PasswordResetService",
            class_type="service",
            package="com.app.kpi.auth.jwt.services",
            file_path=reset_path,
            imports=["com.app.kpi.repository.UserRepository"],
            injected_types=["EmailService"],
        )
        result = AnalyzerResult(language="java", files_analyzed=1, classes=[cls])

        conn_data = ConnectionBuilder().build(index, [result], tmp_path)
        uses = conn_data["uses"].get("PasswordResetService", [])

        assert "EmailService" in uses
        assert "UserRepository" in uses
        # No duplicates
        assert len(uses) == len(set(uses))


# ── TypeScript stem map ───────────────────────────────────────────────────────


class TestBuildTsStemMap:
    def test_kebab_stem_mapped(self):
        comp = _ts_comp("DepartmentService", "src/app/services/dept-service.ts")
        stem_map = ConnectionBuilder._build_ts_stem_map([comp])
        assert "DepartmentService" in stem_map.get("dept-service", [])

    def test_angular_dot_convention(self):
        """department.service.ts → 'department.service' and 'department' both mapped."""
        comp = _ts_comp("DepartmentService", "src/app/services/department.service.ts")
        stem_map = ConnectionBuilder._build_ts_stem_map([comp])
        assert "DepartmentService" in stem_map.get("department.service", [])
        assert "DepartmentService" in stem_map.get("department", [])

    def test_java_components_excluded(self):
        java_comp = _comp("UserService")
        stem_map = ConnectionBuilder._build_ts_stem_map([java_comp])
        assert stem_map == {}
