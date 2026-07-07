"""Tests for the Java AST parser — nodes and edges extracted from sample code."""

from pathlib import Path

import pytest

from codemind.core.graph import (
    EDGE_CALLS,
    EDGE_EXTENDS,
    EDGE_IMPLEMENTS,
    EDGE_INJECTS,
    NODE_CLASS,
    NODE_CONFIGURATION,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_ENUM,
    NODE_INTERFACE,
    NODE_REPOSITORY,
    NODE_SERVICE,
)
from codemind.parser.java_parser import JavaParser


@pytest.fixture
def parser() -> JavaParser:
    return JavaParser()


def _parse(parser: JavaParser, code: str, tmp_path: Path):
    """Write code to a temp .java file and parse it."""
    f = tmp_path / "Test.java"
    f.write_text(code, encoding="utf-8")
    return parser.parse(f, tmp_path)


# ── Node extraction ───────────────────────────────────────────────────────────


class TestNodeExtraction:
    def test_simple_service_class(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.kpi.business.kpi;
import org.springframework.stereotype.Service;

@Service
public class KpiCalculationService {
    public void calculateKpi() {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert len(result.nodes) == 1
        node = result.nodes[0]
        assert node.name == "KpiCalculationService"
        assert node.type == NODE_SERVICE
        assert node.package == "com.app.kpi.business.kpi"
        assert "calculateKpi" in node.methods

    def test_rest_controller_type(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.api;
@RestController
public class UserController {
    public String getUser() { return ""; }
}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_CONTROLLER

    def test_entity_from_annotation(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.model;
import javax.persistence.Entity;
@Entity
public class KpiEntity {
    private Long id;
}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_ENTITY

    def test_repository_from_annotation(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.repo;
@Repository
public interface KpiRepository {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_REPOSITORY

    def test_interface_type(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.contract;
public interface NotificationService {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_INTERFACE

    def test_enum_type(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.enums;
public enum KpiStatus { ACTIVE, INACTIVE }
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_ENUM

    def test_configuration_from_annotation(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.config;
@Configuration
public class AppConfig {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_CONFIGURATION

    def test_suffix_fallback_service(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
public class EmailService {
    public void sendEmail() {}
}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].type == NODE_SERVICE

    def test_node_id_is_fully_qualified(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.kpi;
@Service
public class FooService {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].id == "com.app.kpi.FooService"

    def test_annotations_recorded(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
@Transactional
public class FooService {}
"""
        result = _parse(parser, code, tmp_path)
        anns = result.nodes[0].annotations
        assert "Service" in anns
        assert "Transactional" in anns

    def test_line_number_recorded(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """\npackage com.app;\n@Service\npublic class FooService {}\n"""
        result = _parse(parser, code, tmp_path)
        assert result.nodes[0].line >= 1

    def test_empty_file_no_nodes(self, parser: JavaParser, tmp_path: Path) -> None:
        result = _parse(parser, "package com.app;", tmp_path)
        assert result.nodes == []


# ── Edge extraction ───────────────────────────────────────────────────────────


class TestEdgeExtraction:
    def test_constructor_injection_edge(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class KpiService {
    private final ThresholdEvaluator evaluator;
    public KpiService(ThresholdEvaluator evaluator) {
        this.evaluator = evaluator;
    }
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert any(e.target == "ThresholdEvaluator" for e in inject_edges)
        via_edges = [e for e in inject_edges if e.target == "ThresholdEvaluator"]
        assert via_edges[0].meta.get("via") == "constructor"

    def test_autowired_field_injection_edge(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class AlertService {
    @Autowired
    private EmailService emailService;
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert any(e.target == "EmailService" for e in inject_edges)

    def test_extends_edge(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
public class ChildService extends BaseService {
}
"""
        result = _parse(parser, code, tmp_path)
        ext_edges = [e for e in result.edges if e.kind == EDGE_EXTENDS]
        assert any(e.target == "BaseService" for e in ext_edges)

    def test_implements_edge(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class EmailNotificationService implements NotificationService {
    public void send() {}
}
"""
        result = _parse(parser, code, tmp_path)
        impl_edges = [e for e in result.edges if e.kind == EDGE_IMPLEMENTS]
        assert any(e.target == "NotificationService" for e in impl_edges)

    def test_calls_edge_from_method_body(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class KpiService {
    private final ThresholdEvaluator evaluator;
    public KpiService(ThresholdEvaluator evaluator) {
        this.evaluator = evaluator;
    }
    public void calculate() {
        evaluator.evaluate(null);
    }
}
"""
        result = _parse(parser, code, tmp_path)
        call_edges = [e for e in result.edges if e.kind == EDGE_CALLS]
        assert any(e.target == "ThresholdEvaluator" for e in call_edges)

    def test_stdlib_types_not_injected(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class FooService {
    private final String name;
    private final List<String> items;
    public FooService(String name, List<String> items) {
        this.name = name;
        this.items = items;
    }
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert not any(e.target in ("String", "List") for e in inject_edges)

    def test_no_duplicate_inject_edges(self, parser: JavaParser, tmp_path: Path) -> None:
        """Same type injected via field AND constructor should appear once."""
        code = """
package com.app;
@Service
public class FooService {
    @Autowired
    private BarService barService;
    public FooService(BarService barService) {
        this.barService = barService;
    }
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS and e.target == "BarService"]
        assert len(inject_edges) == 1

    def test_multiple_constructor_deps(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class MultiDepService {
    public MultiDepService(ServiceA a, ServiceB b, ServiceC c) {}
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        targets = {e.target for e in inject_edges}
        assert "ServiceA" in targets
        assert "ServiceB" in targets
        assert "ServiceC" in targets

    def test_source_is_fully_qualified_id(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app.kpi;
@Service
public class KpiService {
    public KpiService(RepoService repo) {}
}
"""
        result = _parse(parser, code, tmp_path)
        inject_edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert all(e.source == "com.app.kpi.KpiService" for e in inject_edges)

    def test_language_is_java(self, parser: JavaParser, tmp_path: Path) -> None:
        code = """
package com.app;
@Service
public class FooService {}
"""
        result = _parse(parser, code, tmp_path)
        assert result.language == "java"
        assert result.nodes[0].language == "java"
