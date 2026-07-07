"""Tests for JavaAnalyzer — tree-sitter-based Java code analysis."""

from pathlib import Path

import pytest

from codemind.analyzer.java_analyzer import JavaAnalyzer
from codemind.analyzer.base import AnalyzedClass, AnalyzedMethod, AnalyzerResult


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def java_project(tmp_path: Path) -> Path:
    """Create a mini Spring Boot project structure for testing."""
    base = tmp_path / "src" / "main" / "java" / "com" / "example" / "demo"

    # ── Service ──────────────────────────────────────────────────────────────
    svc = base / "service"
    svc.mkdir(parents=True)
    (svc / "UserService.java").write_text(
        """
package com.example.demo.service;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.example.demo.repository.UserRepository;
import com.example.demo.model.User;

@Service
@Transactional
public class UserService extends BaseService implements IUserService {

    @Autowired
    private UserRepository userRepository;

    public User getUser(Long id) {
        return userRepository.findById(id).orElse(null);
    }

    @Transactional(readOnly = true)
    public List<User> getAllUsers() {
        return userRepository.findAll();
    }

    protected void helperMethod() {}

    private String format(Long id, String name) {
        return id + name;
    }
}
""",
        encoding="utf-8",
    )

    # ── Controller ────────────────────────────────────────────────────────────
    ctrl = base / "controller"
    ctrl.mkdir(parents=True)
    (ctrl / "UserController.java").write_text(
        """
package com.example.demo.controller;

import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;

@RestController
@RequestMapping("/api/v1/users")
public class UserController {

    @GetMapping
    public List<User> getAll() {
        return null;
    }

    @PostMapping
    public User create(User user) {
        return null;
    }
}
""",
        encoding="utf-8",
    )

    # ── Repository ────────────────────────────────────────────────────────────
    repo = base / "repository"
    repo.mkdir(parents=True)
    (repo / "UserRepository.java").write_text(
        """
package com.example.demo.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

@Repository
public interface UserRepository extends JpaRepository<User, Long> {

    List<User> findByEmail(String email);
}
""",
        encoding="utf-8",
    )

    # ── Entity ────────────────────────────────────────────────────────────────
    model = base / "model"
    model.mkdir(parents=True)
    (model / "User.java").write_text(
        """
package com.example.demo.model;

import jakarta.persistence.Entity;
import jakarta.persistence.Table;
import jakarta.persistence.Id;

@Entity
@Table(name = "users")
public class User {

    @Id
    private Long id;

    private String name;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
}
""",
        encoding="utf-8",
    )

    # ── Enum ──────────────────────────────────────────────────────────────────
    (model / "UserStatus.java").write_text(
        """
package com.example.demo.model;

public enum UserStatus {
    ACTIVE, INACTIVE, PENDING
}
""",
        encoding="utf-8",
    )

    # ── Interface ─────────────────────────────────────────────────────────────
    (svc / "IUserService.java").write_text(
        """
package com.example.demo.service;

public interface IUserService {
    User getUser(Long id);
}
""",
        encoding="utf-8",
    )

    # ── File in target/ (should be excluded) ─────────────────────────────────
    target = tmp_path / "target" / "classes"
    target.mkdir(parents=True)
    (target / "ShouldBeIgnored.java").write_text(
        "package ignored; public class ShouldBeIgnored {}",
        encoding="utf-8",
    )

    return tmp_path


@pytest.fixture
def analyzer() -> JavaAnalyzer:
    return JavaAnalyzer()


# ── can_analyze ───────────────────────────────────────────────────────────────


class TestCanAnalyze:
    def test_accepts_java_files(self, analyzer: JavaAnalyzer) -> None:
        assert analyzer.can_analyze(Path("UserService.java")) is True

    def test_rejects_non_java(self, analyzer: JavaAnalyzer) -> None:
        assert analyzer.can_analyze(Path("index.ts")) is False
        assert analyzer.can_analyze(Path("pom.xml")) is False
        assert analyzer.can_analyze(Path("UserService.class")) is False


# ── Overall result ────────────────────────────────────────────────────────────


class TestAnalyzeResult:
    def test_language_is_java(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert result.language == "java"

    def test_files_analyzed_count(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        # 6 files: UserService, UserController, UserRepository, User, UserStatus, IUserService
        assert result.files_analyzed == 6

    def test_target_dir_excluded(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        names = [c.name for c in result.classes]
        assert "ShouldBeIgnored" not in names

    def test_no_errors(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert result.errors == []


# ── Package extraction ────────────────────────────────────────────────────────


class TestPackageExtraction:
    def test_service_package(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        assert svc.package == "com.example.demo.service"

    def test_controller_package(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        ctrl = _find_class(result, "UserController")
        assert ctrl.package == "com.example.demo.controller"

    def test_fully_qualified_name(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        assert svc.fully_qualified_name == "com.example.demo.service.UserService"


# ── Import extraction ─────────────────────────────────────────────────────────


class TestImportExtraction:
    def test_service_imports(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        assert "org.springframework.stereotype.Service" in svc.imports
        assert "org.springframework.transaction.annotation.Transactional" in svc.imports
        assert "com.example.demo.repository.UserRepository" in svc.imports

    def test_controller_imports(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        ctrl = _find_class(result, "UserController")
        assert "org.springframework.web.bind.annotation.RestController" in ctrl.imports


# ── Class type detection ──────────────────────────────────────────────────────


class TestClassTypeDetection:
    def test_service_type(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert _find_class(result, "UserService").class_type == "service"

    def test_controller_type(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert _find_class(result, "UserController").class_type == "controller"

    def test_repository_type(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        # @Repository on an interface → repository wins over interface (Spring Data JPA pattern)
        result = analyzer.analyze(java_project)
        assert _find_class(result, "UserRepository").class_type == "repository"

    def test_entity_type(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert _find_class(result, "User").class_type == "entity"

    def test_enum_type(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert _find_class(result, "UserStatus").class_type == "enum"

    def test_interface_type(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert _find_class(result, "IUserService").class_type == "interface"


# ── Annotation extraction ─────────────────────────────────────────────────────


class TestAnnotationExtraction:
    def test_service_annotations(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        assert "@Service" in svc.annotations
        assert "@Transactional" in svc.annotations

    def test_controller_annotations(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        ctrl = _find_class(result, "UserController")
        assert "@RestController" in ctrl.annotations
        assert "@RequestMapping" in ctrl.annotations

    def test_entity_annotations(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        entity = _find_class(result, "User")
        assert "@Entity" in entity.annotations
        assert "@Table" in entity.annotations


# ── Inheritance extraction ────────────────────────────────────────────────────


class TestInheritance:
    def test_superclass(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        assert svc.superclass == "BaseService"

    def test_interfaces(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        assert "IUserService" in svc.interfaces

    def test_no_superclass(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        ctrl = _find_class(result, "UserController")
        assert ctrl.superclass == ""


# ── Method extraction ─────────────────────────────────────────────────────────


class TestMethodExtraction:
    def test_method_count(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        # getUser, getAllUsers, helperMethod, format
        assert len(svc.methods) == 4

    def test_method_names(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        names = [m.name for m in svc.methods]
        assert "getUser" in names
        assert "getAllUsers" in names
        assert "helperMethod" in names
        assert "format" in names

    def test_return_types(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        method_map = {m.name: m for m in svc.methods}
        assert method_map["getUser"].return_type == "User"
        assert method_map["helperMethod"].return_type == "void"
        assert method_map["format"].return_type == "String"

    def test_method_annotations(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        ctrl = _find_class(result, "UserController")
        method_map = {m.name: m for m in ctrl.methods}
        assert "@GetMapping" in method_map["getAll"].annotations
        assert "@PostMapping" in method_map["create"].annotations

    def test_visibility(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        method_map = {m.name: m for m in svc.methods}
        assert method_map["getUser"].visibility == "public"
        assert method_map["helperMethod"].visibility == "protected"
        assert method_map["format"].visibility == "private"

    def test_parameters(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        svc = _find_class(result, "UserService")
        method_map = {m.name: m for m in svc.methods}
        assert method_map["getUser"].parameters == ["Long"]
        assert method_map["format"].parameters == ["Long", "String"]
        assert method_map["getAllUsers"].parameters == []


# ── Convenience filters on AnalyzerResult ─────────────────────────────────────


class TestAnalyzerResultFilters:
    def test_services_filter(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert len(result.services) == 1
        assert result.services[0].name == "UserService"

    def test_controllers_filter(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert len(result.controllers) == 1
        assert result.controllers[0].name == "UserController"

    def test_repositories_filter(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert len(result.repositories) == 1
        assert result.repositories[0].name == "UserRepository"

    def test_entities_filter(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        result = analyzer.analyze(java_project)
        assert len(result.entities) == 1
        assert result.entities[0].name == "User"

    def test_interfaces_filter(self, analyzer: JavaAnalyzer, java_project: Path) -> None:
        # UserRepository has @Repository so it's counted as repository, not interface
        result = analyzer.analyze(java_project)
        interface_names = [c.name for c in result.interfaces]
        assert "IUserService" in interface_names
        assert "UserRepository" not in interface_names


# ── Edge cases ────────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_directory(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        result = analyzer.analyze(tmp_path)
        assert result.files_analyzed == 0
        assert result.classes == []
        assert result.errors == []

    def test_class_without_annotations(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        (tmp_path / "Plain.java").write_text(
            "package com.example;\npublic class Plain {}\n",
            encoding="utf-8",
        )
        result = analyzer.analyze(tmp_path)
        assert result.classes[0].class_type == "class"
        assert result.classes[0].annotations == []

    def test_generic_return_type(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        (tmp_path / "Foo.java").write_text(
            """
package com.example;
import org.springframework.stereotype.Service;
@Service
public class Foo {
    public List<String> getNames() { return null; }
    public Map<Long, User> getMap() { return null; }
}
""",
            encoding="utf-8",
        )
        result = analyzer.analyze(tmp_path)
        method_map = {m.name: m for m in result.classes[0].methods}
        assert "List" in method_map["getNames"].return_type
        assert "Map" in method_map["getMap"].return_type


# ── Injected types extraction ─────────────────────────────────────────────────


class TestInjectedTypes:
    """Verify that _extract_injected_types captures Spring/Lombok injection patterns."""

    def _write(self, tmp_path: Path, content: str) -> None:
        (tmp_path / "TestClass.java").write_text(content, encoding="utf-8")

    def test_constructor_injection(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        self._write(tmp_path, """
package com.app.auth.services;
import org.springframework.stereotype.Service;
@Service
public class PasswordResetService {
    private final EmailService emailService;
    public PasswordResetService(EmailService emailService) {
        this.emailService = emailService;
    }
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "PasswordResetService")
        assert "EmailService" in cls.injected_types

    def test_autowired_field_injection(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        self._write(tmp_path, """
package com.app.auth.services;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Autowired;
@Service
public class UserManagementService {
    @Autowired
    private EmailService emailService;
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "UserManagementService")
        assert "EmailService" in cls.injected_types

    def test_final_field_injection(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        """Final fields (Lombok @RequiredArgsConstructor pattern) are captured."""
        self._write(tmp_path, """
package com.app.services;
import org.springframework.stereotype.Service;
@Service
public class NotificationService {
    private final EmailService emailService;
    private final UserRepository userRepository;
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "NotificationService")
        assert "EmailService" in cls.injected_types
        assert "UserRepository" in cls.injected_types

    def test_plain_non_final_field_not_captured(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        """A plain private field (no @Autowired, not final) must NOT be captured."""
        self._write(tmp_path, """
package com.app.services;
public class SomeService {
    private EmailService emailService;
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "SomeService")
        assert "EmailService" not in cls.injected_types

    def test_multiple_constructor_params(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        self._write(tmp_path, """
package com.app.services;
import org.springframework.stereotype.Service;
@Service
public class MultiDepService {
    public MultiDepService(EmailService emailService, UserRepository userRepo) {}
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "MultiDepService")
        assert "EmailService" in cls.injected_types
        assert "UserRepository" in cls.injected_types

    def test_primitive_types_excluded(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        """Lowercase-starting types (int, boolean, long) are excluded."""
        self._write(tmp_path, """
package com.app.services;
@org.springframework.stereotype.Service
public class SomeService {
    public SomeService(int count, boolean flag) {}
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "SomeService")
        assert "int" not in cls.injected_types
        assert "boolean" not in cls.injected_types

    def test_generic_type_stripped_to_base(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        """List<EmailService> → base type 'List' not inner type 'EmailService'."""
        self._write(tmp_path, """
package com.app.services;
public class BatchService {
    public BatchService(java.util.List<EmailService> services) {}
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "BatchService")
        # "EmailService" is not captured from generics — only outer type "List" is
        assert "EmailService" not in cls.injected_types

    def test_no_injections_empty_list(self, analyzer: JavaAnalyzer, tmp_path: Path) -> None:
        """Class with no injected dependencies has empty injected_types."""
        self._write(tmp_path, """
package com.app.model;
import jakarta.persistence.Entity;
@Entity
public class UserEntity {
    private Long id;
}
""")
        result = analyzer.analyze(tmp_path)
        cls = _find_class(result, "UserEntity")
        assert cls.injected_types == []


# ── Helpers ───────────────────────────────────────────────────────────────────


def _find_class(result: AnalyzerResult, name: str) -> AnalyzedClass:
    """Find a class by name in the result, raising AssertionError if not found."""
    matches = [c for c in result.classes if c.name == name]
    assert matches, f"Class '{name}' not found. Available: {[c.name for c in result.classes]}"
    return matches[0]
