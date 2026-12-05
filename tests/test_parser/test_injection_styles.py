"""Injection written the ways real projects write it (found missing on a real Lombok/Angular 16+ project)."""

from __future__ import annotations

from pathlib import Path

from codemind.parser.java_parser import JavaParser
from codemind.parser.typescript_parser import TypeScriptParser


def _edges(parser, tmp_path: Path, name: str, text: str) -> dict[str, set[str]]:
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    out: dict[str, set[str]] = {}
    for e in parser.parse(f, tmp_path).edges:
        out.setdefault(e.kind, set()).add(e.target)
    return out


def test_lombok_final_fields_are_injections(tmp_path: Path) -> None:
    edges = _edges(JavaParser(), tmp_path, "OfferService.java", """
package x;
@Service
@RequiredArgsConstructor
public class OfferService {
    private static final Logger LOG = LoggerFactory.getLogger(OfferService.class);
    private final OfferRepository offerRepository;
    private final SubscriptionService subscriptionService;
    private final Map<String, Offer> cache = new HashMap<>();
    @Resource private AuditService audit;
    public void a() { offerRepository.save(null); subscriptionService.check(); }
}
""")
    assert edges["injects"] == {"OfferRepository", "SubscriptionService", "AuditService"}
    assert {"OfferRepository", "SubscriptionService"} <= edges["calls"]


def test_angular_inject_function(tmp_path: Path) -> None:
    edges = _edges(TypeScriptParser(), tmp_path, "notification.service.ts", """
import { Injectable, inject } from '@angular/core';
@Injectable({ providedIn: 'root' })
export class NotificationService {
  private readonly http = inject(HttpClient);
  private readonly log = inject(LogService).createComponentLogger('NotificationService');
  private readonly title = 'inject(NotAType)';
  private readonly store = inject(NotificationStore, { optional: true });
  private logger: LoggerService;
  constructor(private readonly auth: AuthService) {
    this.logger = inject(LoggerService);
  }
  load() { return this.store.all(); }
}
""")
    assert {"NotificationStore", "LoggerService", "AuthService", "LogService"} <= edges["injects"]
    assert "NotAType" not in edges["injects"]
    assert "NotificationStore" in edges["calls"]


def test_which_methods_use_which_dependency(tmp_path: Path) -> None:
    f = tmp_path / "S.java"
    f.write_text("""
package x;
@Service @RequiredArgsConstructor
public class S {
    private final ARepository a;
    private final BClient b;
    public void one() { a.save(null); a.find(1); }
    public void two() { this.b.send(); a.find(2); }
}
""", encoding="utf-8")
    [node] = JavaParser().parse(f, tmp_path).nodes
    use = node.metadata["dependency_use"]
    assert use["methods"] == {"one": ["ARepository"], "two": ["ARepository", "BClient"]}
    assert use["calls"]["ARepository"]["methods"] == ["find", "save"] and use["calls"]["ARepository"]["sites"] == 3
    assert use["calls"]["BClient"]["line"] == 8


def test_unused_private_dependencies(tmp_path: Path) -> None:
    f = tmp_path / "S.java"
    f.write_text("""
package x;
@Service
public class S {
    private final ARepository a;
    private final BClient b;
    private final CMapper c;
    protected final DHelper d;
    public S(ARepository a, BClient b, CMapper c, DHelper d) { this.a = a; this.b = b; this.c = c; this.d = d; this.fallback = null; }
    public void one() { a.save(null); }
    public Object two(Object o) { return Optional.of(o).map(c::toDto); }
    private final DataSource fallback;
    Object pick(Object x) { Object target; target = fallback; return target; }
}
""", encoding="utf-8")
    [node] = JavaParser().parse(f, tmp_path).nodes
    assert node.metadata["dependency_use"]["unused"] == ["BClient"]


def test_unused_injection_in_an_angular_service_but_not_a_component(tmp_path: Path) -> None:
    src = """
import { Injectable, inject } from '@angular/core';
@Injectable({ providedIn: 'root' })
export class XService {
  private readonly store = inject(StoreService);
  private readonly unused = inject(AuditService);
  constructor(private auth: AuthService, private spare: SpareService) {}
  go() { return this.store.all() && this.auth.ok(); }
}
"""
    f = tmp_path / "x.service.ts"
    f.write_text(src, encoding="utf-8")
    [node] = TypeScriptParser().parse(f, tmp_path).nodes
    assert node.metadata["dependency_use"]["unused"] == ["AuditService", "SpareService"]
    g = tmp_path / "x.component.ts"
    g.write_text(src.replace("@Injectable({ providedIn: 'root' })", "@Component({ selector: 'x', templateUrl: './x.html' })")
                 .replace("XService", "XComponent"), encoding="utf-8")
    [comp] = TypeScriptParser().parse(g, tmp_path).nodes
    assert "unused" not in comp.metadata.get("dependency_use", {})


def test_lombok_getters_make_fields_used(tmp_path: Path) -> None:
    f = tmp_path / "Holder.java"
    f.write_text("""
package x;
@Getter
@RequiredArgsConstructor
public class Holder {
    private final ConfigService config;
}
""", encoding="utf-8")
    [node] = JavaParser().parse(f, tmp_path).nodes
    assert "unused" not in node.metadata["dependency_use"]
