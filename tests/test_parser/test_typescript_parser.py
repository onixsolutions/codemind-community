"""Tests for the TypeScript/Angular AST parser — nodes and edges from sample code."""

from pathlib import Path

import pytest

from codemind.core.graph import (
    EDGE_CALLS,
    EDGE_EXTENDS,
    EDGE_IMPLEMENTS,
    EDGE_IMPORTS,
    EDGE_INJECTS,
    NODE_CLASS,
    NODE_COMPONENT,
    NODE_DIRECTIVE,
    NODE_ENUM,
    NODE_GUARD,
    NODE_INTERFACE,
    NODE_MODULE,
    NODE_PIPE,
    NODE_SERVICE,
)
from codemind.parser.typescript_parser import TypeScriptParser


@pytest.fixture
def parser() -> TypeScriptParser:
    return TypeScriptParser()


def _parse(parser: TypeScriptParser, code: str, tmp_path: Path, filename: str = "test.ts"):
    """Write code to a temp .ts file and parse it."""
    f = tmp_path / filename
    f.write_text(code, encoding="utf-8")
    return parser.parse(f, tmp_path)


# ── Node extraction ───────────────────────────────────────────────────────────


class TestNodeExtraction:
    def test_injectable_service(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
import { Injectable } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class KpiService {
  calculateKpi(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert len(result.nodes) == 1
        node = result.nodes[0]
        assert node.name == "KpiService"
        assert node.type == NODE_SERVICE
        assert node.language == "typescript"

    def test_component_type(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
import { Component } from '@angular/core';

@Component({ selector: 'app-kpi', template: '' })
export class KpiComponent {
  updateDisplay(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert len(result.nodes) == 1
        assert result.nodes[0].type == NODE_COMPONENT

    def test_ngmodule_type(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
import { NgModule } from '@angular/core';

@NgModule({ declarations: [] })
export class AppModule {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_MODULE

    def test_pipe_type(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
import { Pipe } from '@angular/core';

@Pipe({ name: 'kpiFormat' })
export class KpiFormatPipe {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_PIPE

    def test_directive_type(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
import { Directive } from '@angular/core';

@Directive({ selector: '[appHighlight]' })
export class HighlightDirective {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_DIRECTIVE

    def test_interface_type(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export interface NotificationService {
  send(msg: string): void;
}
"""
        result = _parse(parser, code, tmp_path)
        assert len(result.nodes) == 1
        assert result.nodes[0].type == NODE_INTERFACE
        assert result.nodes[0].name == "NotificationService"

    def test_enum_type(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export enum KpiStatus {
  ACTIVE,
  INACTIVE,
}
"""
        result = _parse(parser, code, tmp_path)
        assert len(result.nodes) == 1
        assert result.nodes[0].type == NODE_ENUM
        assert result.nodes[0].name == "KpiStatus"

    def test_suffix_fallback_service(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export class EmailService {
  sendEmail(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_SERVICE

    def test_suffix_fallback_component(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export class DashboardComponent {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_COMPONENT

    def test_suffix_fallback_guard(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export class AuthGuard {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_GUARD

    def test_plain_class_falls_back_to_class(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export class SomeHelper {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_CLASS

    def test_node_id_uses_directory_as_package(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Node ID should be dir/ClassName."""
        sub = tmp_path / "src" / "app" / "kpi"
        sub.mkdir(parents=True)
        f = sub / "kpi.service.ts"
        f.write_text("export class KpiService {}", encoding="utf-8")
        result = parser.parse(f, tmp_path)
        assert result.nodes[0].id == "src/app/kpi/KpiService"
        assert result.nodes[0].package == "src/app/kpi"

    def test_methods_extracted(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export class KpiService {
  calculateKpi(): void {}
  getHistory(): void {}
  fetchData(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert "calculateKpi" in result.nodes[0].methods
        assert "getHistory" in result.nodes[0].methods
        assert "fetchData" in result.nodes[0].methods

    def test_constructor_excluded_from_methods(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable()
export class FooService {
  constructor(private bar: BarService) {}
  doWork(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert "constructor" not in result.nodes[0].methods
        assert "doWork" in result.nodes[0].methods

    def test_lifecycle_hooks_excluded_from_methods(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Component({ template: '' })
export class FooComponent {
  ngOnInit(): void {}
  ngOnDestroy(): void {}
  loadData(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        methods = result.nodes[0].methods
        assert "ngOnInit" not in methods
        assert "ngOnDestroy" not in methods
        assert "loadData" in methods

    def test_decorators_recorded_on_node(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable({ providedIn: 'root' })
export class FooService {}
"""
        result = _parse(parser, code, tmp_path)
        assert "Injectable" in result.nodes[0].annotations

    def test_line_number_recorded(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\

export class FooService {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].line >= 1

    def test_language_is_typescript(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = "export class FooService {}"
        result = _parse(parser, code, tmp_path)
        assert result.language == "typescript"
        assert result.nodes[0].language == "typescript"

    def test_empty_file_no_nodes(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        result = _parse(parser, "// empty file\n", tmp_path)
        assert result.nodes == []
        assert result.edges == []

    def test_tsx_extension_parsed(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = "export class FooComponent {}"
        result = _parse(parser, code, tmp_path, filename="foo.tsx")
        assert len(result.nodes) == 1

    def test_can_parse_ts_extension(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        assert parser.can_parse(tmp_path / "foo.ts")

    def test_can_parse_tsx_extension(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        assert parser.can_parse(tmp_path / "foo.tsx")

    def test_cannot_parse_java(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        assert not parser.can_parse(tmp_path / "Foo.java")


# ── Edge extraction ───────────────────────────────────────────────────────────


class TestEdgeExtraction:
    def test_constructor_injection_edge(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable()
export class AlertService {
  constructor(private emailService: EmailService) {}
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert any(e.target == "EmailService" for e in inject_edges)
        assert inject_edges[0].meta.get("via") == "constructor"

    def test_multiple_constructor_deps(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable()
export class MultiDepService {
  constructor(
    private serviceA: ServiceA,
    private serviceB: ServiceB,
    private serviceC: ServiceC,
  ) {}
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        targets = {e.target for e in inject_edges}
        assert "ServiceA" in targets
        assert "ServiceB" in targets
        assert "ServiceC" in targets

    def test_stdlib_types_not_injected(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable()
export class FooService {
  constructor(
    private http: HttpClient,
    private route: ActivatedRoute,
  ) {}
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert not any(e.target in ("HttpClient", "ActivatedRoute") for e in inject_edges)

    def test_extends_edge(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export class ChildService extends BaseService {}
"""
        result = _parse(parser, code, tmp_path)
        ext_edges = [e for e in result.edges if e.kind == EDGE_EXTENDS]
        assert any(e.target == "BaseService" for e in ext_edges)

    def test_implements_edge(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable()
export class EmailNotificationService implements NotificationService {
  send(): void {}
}
"""
        result = _parse(parser, code, tmp_path)
        impl_edges = [e for e in result.edges if e.kind == EDGE_IMPLEMENTS]
        assert any(e.target == "NotificationService" for e in impl_edges)

    def test_project_import_creates_imports_edge(
        self, parser: TypeScriptParser, tmp_path: Path
    ) -> None:
        code = """\
import { KpiService } from './kpi.service';

@Injectable()
export class AlertService {
  constructor(private kpiService: KpiService) {}
}
"""
        result = _parse(parser, code, tmp_path)
        import_edges = [e for e in result.edges if e.kind == EDGE_IMPORTS]
        assert any(e.target == "KpiService" for e in import_edges)

    def test_node_modules_import_not_an_edge(
        self, parser: TypeScriptParser, tmp_path: Path
    ) -> None:
        code = """\
import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';

@Injectable()
export class FooService {}
"""
        result = _parse(parser, code, tmp_path)
        import_edges = [e for e in result.edges if e.kind == EDGE_IMPORTS]
        # Angular/node_modules imports should not produce edges
        assert not any(e.target in ("Injectable", "HttpClient") for e in import_edges)

    def test_calls_edge_from_method_body(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
@Injectable()
export class AlertService {
  constructor(private emailService: EmailService) {}

  checkAndAlert(): void {
    this.emailService.send();
  }
}
"""
        result = _parse(parser, code, tmp_path)
        call_edges = [e for e in result.edges if e.kind == EDGE_CALLS]
        assert any(e.target == "EmailService" for e in call_edges)

    def test_source_id_is_pkg_slash_name(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Edge source should use the node's full dir/name ID."""
        sub = tmp_path / "src" / "app"
        sub.mkdir(parents=True)
        f = sub / "alert.service.ts"
        f.write_text(
            "@Injectable()\nexport class AlertService {\n"
            "  constructor(private email: EmailService) {}\n}\n",
            encoding="utf-8",
        )
        result = parser.parse(f, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert all(e.source == "src/app/AlertService" for e in inject_edges)

    def test_no_edges_for_interface(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Interfaces produce no injection edges."""
        code = """\
export interface NotificationService {
  send(msg: string): void;
}
"""
        result = _parse(parser, code, tmp_path)
        assert result.edges == []

    def test_import_meta_contains_from_path(
        self, parser: TypeScriptParser, tmp_path: Path
    ) -> None:
        code = """\
import { KpiService } from '../kpi/kpi.service';

@Injectable()
export class AlertService {
  constructor(private kpiService: KpiService) {}
}
"""
        result = _parse(parser, code, tmp_path)
        import_edges = [e for e in result.edges if e.kind == EDGE_IMPORTS and e.target == "KpiService"]
        assert import_edges, "Expected at least one imports edge for KpiService"
        assert "../kpi/kpi.service" in import_edges[0].meta.get("from", "")


# ── Parser registry ───────────────────────────────────────────────────────────


class TestParserRegistry:
    def test_can_parse_java(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        assert reg.can_parse(tmp_path / "Foo.java")

    def test_can_parse_ts(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        assert reg.can_parse(tmp_path / "foo.ts")

    def test_can_parse_tsx(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        assert reg.can_parse(tmp_path / "foo.tsx")

    def test_can_parse_python(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        assert reg.can_parse(tmp_path / "foo.py")

    def test_parse_returns_none_for_unknown(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        f = tmp_path / "foo.rb"
        f.write_text("puts 'hello'")
        assert reg.parse(f, tmp_path) is None

    def test_parse_routes_java(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        f = tmp_path / "Foo.java"
        f.write_text("package com.app;\npublic class Foo {}", encoding="utf-8")
        result = reg.parse(f, tmp_path)
        assert result is not None
        assert result.language == "java"

    def test_parse_routes_typescript(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        f = tmp_path / "foo.service.ts"
        f.write_text("export class FooService {}", encoding="utf-8")
        result = reg.parse(f, tmp_path)
        assert result is not None
        assert result.language == "typescript"

    def test_supported_extensions_includes_all(self, tmp_path: Path) -> None:
        from codemind.parser.registry import ParserRegistry
        reg = ParserRegistry()
        exts = reg.supported_extensions
        assert ".java" in exts
        assert ".ts" in exts
        assert ".tsx" in exts


# ── React functional components + hooks ──────────────────────────────────────


def _parse_tsx(parser: TypeScriptParser, code: str, tmp_path: Path, filename: str = "test.tsx"):
    """Write code to a temp .tsx file and parse it."""
    f = tmp_path / filename
    f.write_text(code, encoding="utf-8")
    return parser.parse(f, tmp_path)


class TestReactFunctionalComponents:
    def test_arrow_component_is_node_component(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export const UserCard = () => {
  return <div>Hello</div>;
};
"""
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 1
        node = result.nodes[0]
        assert node.name == "UserCard"
        assert node.type == NODE_COMPONENT

    def test_arrow_component_with_jsx_fragment(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export const Layout = () => {
  return <>
    <div>A</div>
    <div>B</div>
  </>;
};
"""
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 1
        assert result.nodes[0].type == NODE_COMPONENT

    def test_arrow_component_inline_jsx(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Arrow function with direct JSX return (no block body)."""
        code = "export const Badge = () => <span>badge</span>;\n"
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 1
        assert result.nodes[0].name == "Badge"
        assert result.nodes[0].type == NODE_COMPONENT

    def test_function_declaration_component(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export function ProductList() {
  return <ul><li>item</li></ul>;
}
"""
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 1
        node = result.nodes[0]
        assert node.name == "ProductList"
        assert node.type == NODE_COMPONENT

    def test_no_jsx_arrow_not_a_component(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Arrow function without JSX should NOT produce a component node."""
        code = """\
export const formatDate = (d: Date) => {
  return d.toISOString();
};
"""
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 0

    def test_lowercase_name_not_a_component(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Arrow function with lowercase name + JSX should NOT produce a component node."""
        code = """\
export const renderItem = () => {
  return <li>item</li>;
};
"""
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 0

    def test_component_has_functional_annotation(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = "export const Foo = () => <div />;\n"
        result = _parse_tsx(parser, code, tmp_path)
        assert result.nodes[0].annotations == ["functional"]

    def test_component_language_is_typescript(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = "export const Foo = () => <div />;\n"
        result = _parse_tsx(parser, code, tmp_path)
        assert result.nodes[0].language == "typescript"

    def test_can_parse_jsx_extension(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        assert parser.can_parse(tmp_path / "App.jsx")

    def test_jsx_file_component_detected(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = "export const App = () => <div>App</div>;\n"
        result = _parse_tsx(parser, code, tmp_path, filename="App.jsx")
        assert len(result.nodes) == 1
        assert result.nodes[0].type == NODE_COMPONENT


class TestReactHooks:
    def test_custom_hook_is_node_service(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = """\
export const useKpiData = () => {
  const [data, setData] = useState([]);
  return { data };
};
"""
        result = _parse_tsx(parser, code, tmp_path)
        assert len(result.nodes) == 1
        node = result.nodes[0]
        assert node.name == "useKpiData"
        assert node.type == NODE_SERVICE

    def test_hook_in_ts_file_detected(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Hooks in .ts files (no JSX) should still be detected by name pattern."""
        code = """\
export const useAuth = () => {
  return { user: null };
};
"""
        result = _parse(parser, code, tmp_path, filename="useAuth.ts")
        assert len(result.nodes) == 1
        assert result.nodes[0].name == "useAuth"
        assert result.nodes[0].type == NODE_SERVICE

    def test_use_lowercase_only_not_a_hook(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """'usestate' (all lowercase after 'use') is NOT a hook."""
        code = "export const usestate = () => {};\n"
        result = _parse(parser, code, tmp_path)
        assert len(result.nodes) == 0

    def test_hook_call_edge_extracted(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Component calling useKpiData() → EDGE_CALLS to useKpiData."""
        code = """\
import { useKpiData } from './useKpiData';

export const Dashboard = () => {
  const { data } = useKpiData();
  return <div>{data}</div>;
};
"""
        result = _parse_tsx(parser, code, tmp_path)
        calls = [e for e in result.edges if e.kind == EDGE_CALLS]
        assert any(e.target == "useKpiData" for e in calls)

    def test_hook_has_functional_annotation(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        code = "export const useCounter = () => ({ count: 0 });\n"
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].annotations == ["functional"]


class TestReactMixed:
    def test_class_and_functional_in_same_file(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """A file with both a class component (Angular) and a functional component."""
        code = """\
import { Injectable } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class DataService {}

export const DataView = () => <div />;
"""
        result = _parse_tsx(parser, code, tmp_path)
        names = {n.name for n in result.nodes}
        assert "DataService" in names
        assert "DataView" in names

    def test_import_edge_on_functional_component(self, parser: TypeScriptParser, tmp_path: Path) -> None:
        """Functional component should get import edges for project-local imports."""
        code = """\
import { DataService } from './data.service';

export const DataView = () => <div />;
"""
        result = _parse_tsx(parser, code, tmp_path)
        imports = [e for e in result.edges if e.kind == EDGE_IMPORTS]
        assert any(e.target == "DataService" for e in imports)
