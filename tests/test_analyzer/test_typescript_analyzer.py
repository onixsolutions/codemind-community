"""Tests for TypeScriptAnalyzer — tree-sitter-based TypeScript/Angular code analysis."""

from pathlib import Path

import pytest

from codemind.analyzer.typescript_analyzer import TypeScriptAnalyzer
from codemind.analyzer.base import AnalyzedClass, AnalyzerResult


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def angular_project(tmp_path: Path) -> Path:
    """Create a mini Angular project structure covering all major Angular artifacts."""
    app = tmp_path / "src" / "app"

    # ── users feature module ──────────────────────────────────────────────────

    users = app / "users"
    users.mkdir(parents=True)

    # NgModule
    (users / "users.module.ts").write_text(
        """
import { NgModule } from '@angular/core';
import { CommonModule } from '@angular/common';
import { UserListComponent } from './components/user-list/user-list.component';
import { UserService } from './services/user.service';

@NgModule({
  declarations: [UserListComponent],
  imports: [CommonModule],
  providers: [UserService],
  exports: [UserListComponent]
})
export class UsersModule {}
""",
        encoding="utf-8",
    )

    # Service
    svc = users / "services"
    svc.mkdir()
    (svc / "user.service.ts").write_text(
        """
import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { User } from '../models/user.model';

@Injectable({ providedIn: 'root' })
export class UserService {
  private apiUrl = '/api/v1/users';

  constructor(private http: HttpClient) {}

  getAll(): Observable<User[]> {
    return this.http.get<User[]>(this.apiUrl);
  }

  getById(id: number): Observable<User> {
    return this.http.get<User>(`${this.apiUrl}/${id}`);
  }

  create(user: User): Observable<User> {
    return this.http.post<User>(this.apiUrl, user);
  }

  delete(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/${id}`);
  }
}
""",
        encoding="utf-8",
    )

    # Component
    comp = users / "components" / "user-list"
    comp.mkdir(parents=True)
    (comp / "user-list.component.ts").write_text(
        """
import { Component, OnInit, OnDestroy } from '@angular/core';
import { UserService } from '../../services/user.service';
import { User } from '../../models/user.model';

@Component({
  selector: 'app-user-list',
  templateUrl: './user-list.component.html',
  styleUrls: ['./user-list.component.scss']
})
export class UserListComponent implements OnInit, OnDestroy {
  users: User[] = [];

  constructor(private userService: UserService) {}

  ngOnInit(): void {
    this.loadUsers();
  }

  ngOnDestroy(): void {}

  loadUsers(): void {
    this.userService.getAll().subscribe(data => this.users = data);
  }

  deleteUser(id: number): void {
    this.userService.delete(id).subscribe();
  }

  private formatName(user: User): string {
    return user.name;
  }
}
""",
        encoding="utf-8",
    )

    # Models — interface + enum in same file
    models = users / "models"
    models.mkdir()
    (models / "user.model.ts").write_text(
        """
export interface User {
  id: number;
  name: string;
  email: string;
  role: UserRole;
}

export enum UserRole {
  ADMIN = 'ADMIN',
  USER = 'USER',
  VIEWER = 'VIEWER'
}
""",
        encoding="utf-8",
    )

    # ── Pipe ─────────────────────────────────────────────────────────────────

    shared = app / "shared"
    shared.mkdir()
    (shared / "user-role.pipe.ts").write_text(
        """
import { Pipe, PipeTransform } from '@angular/core';

@Pipe({ name: 'userRole' })
export class UserRolePipe implements PipeTransform {
  transform(value: string, format?: string): string {
    return value.toLowerCase();
  }
}
""",
        encoding="utf-8",
    )

    # ── Directive ─────────────────────────────────────────────────────────────

    (shared / "highlight.directive.ts").write_text(
        """
import { Directive, Input, ElementRef } from '@angular/core';

@Directive({ selector: '[appHighlight]' })
export class HighlightDirective {
  @Input() color = 'yellow';

  constructor(private el: ElementRef) {}

  private applyColor(color: string): void {}
  public removeColor(): void {}
}
""",
        encoding="utf-8",
    )

    # ── Guard ─────────────────────────────────────────────────────────────────

    guards = app / "guards"
    guards.mkdir()
    (guards / "auth.guard.ts").write_text(
        """
import { Injectable } from '@angular/core';
import { CanActivate, Router } from '@angular/router';
import { AuthService } from '../auth/auth.service';

@Injectable({ providedIn: 'root' })
export class AuthGuard implements CanActivate {
  constructor(private authService: AuthService, private router: Router) {}

  canActivate(): boolean {
    if (!this.authService.isLoggedIn()) {
      this.router.navigate(['/login']);
      return false;
    }
    return true;
  }
}
""",
        encoding="utf-8",
    )

    # ── Abstract base class ───────────────────────────────────────────────────

    core = app / "core"
    core.mkdir()
    (core / "base.component.ts").write_text(
        """
import { OnDestroy } from '@angular/core';
import { Subject } from 'rxjs';

export abstract class BaseComponent implements OnDestroy {
  protected destroy$ = new Subject<void>();

  abstract load(): void;

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  protected handleError(err: Error): void {}
}
""",
        encoding="utf-8",
    )

    # ── Type declaration file (should be skipped) ─────────────────────────────

    (tmp_path / "index.d.ts").write_text(
        "declare module 'my-lib' { export class Foo {} }",
        encoding="utf-8",
    )

    # ── node_modules (should be excluded) ─────────────────────────────────────

    nm = tmp_path / "node_modules" / "@angular" / "core"
    nm.mkdir(parents=True)
    (nm / "index.ts").write_text("export class NgZone {}", encoding="utf-8")

    return tmp_path


@pytest.fixture
def analyzer() -> TypeScriptAnalyzer:
    return TypeScriptAnalyzer()


# ── can_analyze ───────────────────────────────────────────────────────────────


class TestCanAnalyze:
    def test_accepts_ts_files(self, analyzer: TypeScriptAnalyzer) -> None:
        assert analyzer.can_analyze(Path("user.service.ts")) is True

    def test_rejects_dts_files(self, analyzer: TypeScriptAnalyzer) -> None:
        assert analyzer.can_analyze(Path("index.d.ts")) is False

    def test_rejects_non_ts(self, analyzer: TypeScriptAnalyzer) -> None:
        assert analyzer.can_analyze(Path("user.component.html")) is False
        assert analyzer.can_analyze(Path("package.json")) is False


# ── Overall result ────────────────────────────────────────────────────────────


class TestAnalyzeResult:
    def test_language_is_typescript(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        assert result.language == "typescript"

    def test_dts_files_excluded(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        names = [c.name for c in result.classes]
        assert "Foo" not in names

    def test_node_modules_excluded(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        names = [c.name for c in result.classes]
        assert "NgZone" not in names

    def test_no_errors(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert result.errors == []


# ── Angular class type detection ──────────────────────────────────────────────


class TestClassTypeDetection:
    def test_module_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "UsersModule").class_type == "module"

    def test_service_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "UserService").class_type == "service"

    def test_component_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "UserListComponent").class_type == "component"

    def test_pipe_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "UserRolePipe").class_type == "pipe"

    def test_directive_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "HighlightDirective").class_type == "directive"

    def test_guard_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        # @Injectable + implements CanActivate → guard (not service)
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "AuthGuard").class_type == "guard"

    def test_interface_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "User").class_type == "interface"

    def test_enum_type(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "UserRole").class_type == "enum"

    def test_abstract_class_type(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        assert _find_class(result, "BaseComponent").class_type == "class"


# ── Decorator extraction ──────────────────────────────────────────────────────


class TestDecoratorExtraction:
    def test_component_decorator(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        comp = _find_class(result, "UserListComponent")
        assert "@Component" in comp.annotations

    def test_injectable_decorator(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        assert "@Injectable" in svc.annotations

    def test_ngmodule_decorator(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        mod = _find_class(result, "UsersModule")
        assert "@NgModule" in mod.annotations

    def test_pipe_decorator(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        pipe = _find_class(result, "UserRolePipe")
        assert "@Pipe" in pipe.annotations

    def test_directive_decorator(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        directive = _find_class(result, "HighlightDirective")
        assert "@Directive" in directive.annotations


# ── Interface / inheritance extraction ───────────────────────────────────────


class TestInheritance:
    def test_component_implements(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        comp = _find_class(result, "UserListComponent")
        assert "OnInit" in comp.interfaces
        assert "OnDestroy" in comp.interfaces

    def test_guard_implements_canactivate(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        guard = _find_class(result, "AuthGuard")
        assert "CanActivate" in guard.interfaces

    def test_no_interfaces(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        assert svc.interfaces == []

    def test_abstract_class_implements(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        base = _find_class(result, "BaseComponent")
        assert "OnDestroy" in base.interfaces


# ── Import extraction ─────────────────────────────────────────────────────────


class TestImportExtraction:
    def test_angular_imports(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        assert "@angular/core" in svc.imports
        assert "@angular/common/http" in svc.imports

    def test_local_imports(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        assert "../models/user.model" in svc.imports

    def test_rxjs_import(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        assert "rxjs" in svc.imports

    def test_deduped_imports(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        comp = _find_class(result, "UserListComponent")
        # '@angular/core' imported once even if multiple symbols come from it
        assert comp.imports.count("@angular/core") == 1


# ── Method extraction ─────────────────────────────────────────────────────────


class TestMethodExtraction:
    def test_service_method_names(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        names = [m.name for m in svc.methods]
        assert "getAll" in names
        assert "getById" in names
        assert "create" in names
        assert "delete" in names

    def test_constructor_included(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        assert any(m.name == "constructor" for m in svc.methods)

    def test_return_types(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        method_map = {m.name: m for m in svc.methods}
        assert "Observable" in method_map["getAll"].return_type
        assert "Observable" in method_map["getById"].return_type
        assert "void" in method_map["delete"].return_type

    def test_visibility_public(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        comp = _find_class(result, "UserListComponent")
        method_map = {m.name: m for m in comp.methods}
        assert method_map["loadUsers"].visibility == "public"
        assert method_map["ngOnInit"].visibility == "public"

    def test_visibility_private(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        comp = _find_class(result, "UserListComponent")
        method_map = {m.name: m for m in comp.methods}
        assert method_map["formatName"].visibility == "private"

    def test_visibility_explicit_public(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        directive = _find_class(result, "HighlightDirective")
        method_map = {m.name: m for m in directive.methods}
        assert method_map["applyColor"].visibility == "private"
        assert method_map["removeColor"].visibility == "public"

    def test_method_parameters(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        method_map = {m.name: m for m in svc.methods}
        assert method_map["getById"].parameters == ["number"]
        assert method_map["getAll"].parameters == []

    def test_optional_parameter(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        pipe = _find_class(result, "UserRolePipe")
        transform = next(m for m in pipe.methods if m.name == "transform")
        # value: string + format?: string → two params
        assert len(transform.parameters) == 2

    def test_abstract_method_extracted(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        base = _find_class(result, "BaseComponent")
        names = [m.name for m in base.methods]
        assert "load" in names
        assert "ngOnDestroy" in names
        assert "handleError" in names


# ── Module path computation ───────────────────────────────────────────────────


class TestModulePath:
    def test_strips_src_app_prefix(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        svc = _find_class(result, "UserService")
        # file is at src/app/users/services/user.service.ts
        assert "users" in svc.package

    def test_component_module_path(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        comp = _find_class(result, "UserListComponent")
        # file is at src/app/users/components/user-list/
        assert "users" in comp.package

    def test_multiple_classes_same_file(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        # user.model.ts has both User interface and UserRole enum
        result = analyzer.analyze(angular_project)
        user = _find_class(result, "User")
        role = _find_class(result, "UserRole")
        assert user.package == role.package


# ── Convenience filters ───────────────────────────────────────────────────────


class TestAnalyzerResultFilters:
    def test_services_filter(self, analyzer: TypeScriptAnalyzer, angular_project: Path) -> None:
        result = analyzer.analyze(angular_project)
        service_names = [c.name for c in result.services]
        assert "UserService" in service_names

    def test_components_filter(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        component_names = [c.name for c in result.components]
        assert "UserListComponent" in component_names

    def test_interfaces_filter(
        self, analyzer: TypeScriptAnalyzer, angular_project: Path
    ) -> None:
        result = analyzer.analyze(angular_project)
        interface_names = [c.name for c in result.interfaces]
        assert "User" in interface_names


# ── Edge cases ────────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_directory(
        self, analyzer: TypeScriptAnalyzer, tmp_path: Path
    ) -> None:
        result = analyzer.analyze(tmp_path)
        assert result.files_analyzed == 0
        assert result.classes == []
        assert result.errors == []

    def test_plain_class_no_decorator(
        self, analyzer: TypeScriptAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "helper.ts").write_text(
            "export class StringHelper { format(s: string): string { return s; } }\n",
            encoding="utf-8",
        )
        result = analyzer.analyze(tmp_path)
        assert result.classes[0].class_type == "class"
        assert result.classes[0].annotations == []

    def test_interface_only_file(
        self, analyzer: TypeScriptAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "contract.ts").write_text(
            "export interface IRepository<T> { findAll(): T[]; }\n",
            encoding="utf-8",
        )
        result = analyzer.analyze(tmp_path)
        assert result.classes[0].class_type == "interface"


# ── Helpers ───────────────────────────────────────────────────────────────────


def _find_class(result: AnalyzerResult, name: str) -> AnalyzedClass:
    matches = [c for c in result.classes if c.name == name]
    assert matches, (
        f"Class '{name}' not found. Available: {[c.name for c in result.classes]}"
    )
    return matches[0]
