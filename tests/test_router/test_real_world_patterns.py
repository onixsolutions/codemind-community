"""URL styles found in widely used public Spring + Angular projects.

The router first grew around projects that write ``/api/...`` literally. These tests pin the
other common styles, each reduced to the smallest source that shows it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from codemind.core.graph import CodeGraph, GraphNode
from codemind.router.call_extractor import (
    _extract_angular_calls_general,
    enrich_graph_with_api_calls,
)
from codemind.router.linker import _paths_match, create_cross_layer_edges
from codemind.router.route_extractor import (
    enrich_graph_with_routes,
    extract_routes_from_source,
    strip_java_comments,
)


def _paths(source: str, env: dict[str, str] | None = None) -> list[str]:
    return [c.path for c in _extract_angular_calls_general(source, "n", env or {})]


class TestFrontendUrlExpressions:
    def test_field_built_from_an_environment_value_and_a_bare_word(self) -> None:
        source = """
        export class OwnerService {
          entityUrl = environment.REST_API_URL + 'owners';
          constructor(private http: HttpClient) {}
          all() { return this.http.get<Owner[]>(this.entityUrl); }
          one(id: number) { return this.http.get<Owner>(this.entityUrl + '/' + id); }
        }"""
        assert _paths(source, {"REST_API_URL": "/petclinic/api/"}) == [
            "/petclinic/api/owners", "/petclinic/api/owners/{*}"]
        # Without the environment file the base is unknown; what is known is kept.
        assert _paths(source) == ["/owners", "/owners/{*}"]

    def test_template_field_whose_base_variable_ends_with_the_slash(self) -> None:
        source = """
        export class BankAccountService {
          protected readonly http = inject(HttpClient);
          protected readonly resourceUrl = `${serverApiUrl}api/bank-accounts`;
          create(a: A) { return this.http.post<A>(this.resourceUrl, a); }
          find(id: number) {
            return this.http.get<A>(`${this.resourceUrl}/${encodeURIComponent(id)}`);
          }
        }"""
        assert _paths(source) == ["/api/bank-accounts", "/api/bank-accounts/{*}"]

    def test_helper_call_wrapping_the_path(self) -> None:
        source = """
        export class UserService {
          private resourceUrl = this.applicationConfigService.getEndpointFor('api/admin/users');
          query() { return this.http.get<U[]>(this.resourceUrl); }
          direct() { return this.http.get(this.config.getEndpointFor('api/account')); }
        }"""
        assert _paths(source) == ["/api/admin/users", "/api/account"]

    def test_multi_line_call_with_a_generic_type(self) -> None:
        source = """
        export class S {
          private url = environment.apiUrl + '/api/reports';
          run() {
            return this.http
              .get<Map<string, Report[]>>(
                `${this.url}/monthly`, { params });
          }
        }"""
        assert _paths(source, {"apiUrl": ""}) == ["/api/reports/monthly"]

    def test_commented_out_field_is_not_a_field(self) -> None:
        source = """
        export class S {
          // private readonly baseUrl = `${environment.apiUrl}/api/old`;
          private readonly baseUrl = makeUrl(CONFIG.THING.BASE);
          go() { return this.http.get(`${this.baseUrl}/monthly/summary`); }
        }"""
        assert _paths(source) == ["/monthly/summary"]

    def test_a_url_that_is_only_a_variable_is_dropped(self) -> None:
        source = """
        export class S {
          go(url: string, id: number) {
            this.http.get(url);
            return this.http.get(`${this.base}/${id}`);
          }
        }"""
        assert _paths(source) == []

    def test_getters_returning_templates_and_parenthesised_sums(self) -> None:
        source = """
        export class DashboardService {
          all() { return this.http.get(`${this.dashboardUrl}/summary`); }
          kiosk(id: string) { return this.http.post(`${this.kioskPath}/${id}/data`, {}); }
          private get baseUrl() { return '/backend'; }
          private get dashboardUrl() { return `${this.baseUrl}/api/v3/dashboard`; }
          private get kioskPath() {
            return (
              this.commons.basePath +
              '/api/v3/dashboard/kiosk'
            );
          }
        }"""
        assert _paths(source) == ["/backend/api/v3/dashboard/summary", "/api/v3/dashboard/kiosk/{*}/data"]

    def test_url_built_by_a_getter(self) -> None:
        source = """
        export class UserService {
          private platformServicesCommons = inject(PlatformServicesCommons);
          all() { return this.http.get(this.usersPath, { params }); }
          one(id: string) { return this.http.get(`${this.usersPath}/user/${id}`); }
          private get usersPath(): string {
            return this.platformServicesCommons.apiBasePath + '/users';
          }
        }"""
        assert _paths(source) == ["/users", "/users/user/{*}"]

    def test_url_in_a_local_variable_built_from_a_constant(self) -> None:
        source = """
        const URL_ITEMS = 'persons';
        export class ItemService {
          backendUrl: string;
          constructor(private http: HttpClient) { this.backendUrl = environment.backend; }
          getItem(id: number) {
            const url = `${this.backendUrl}/${URL_ITEMS}/${id}`;
            return this.http.get<Item>(url).pipe(map(r => r.data));
          }
          list() {
            const url = `${this.backendUrl}/${URL_ITEMS}`;
            return this.http.get<Item[]>(url);
          }
        }"""
        assert _paths(source) == ["/persons/{*}", "/persons"]

    def test_constant_imported_from_a_neighbouring_file(self, tmp_path: Path) -> None:
        (tmp_path / "item.constants.ts").write_text(
            "export const URL_ITEMS = 'continents';\nexport const PAGE = 20;\n", encoding="utf-8")
        service = tmp_path / "item.service.ts"
        service.write_text("""
            import { URL_ITEMS } from './item.constants';
            export class ItemService {
              list() {
                const url = `${this.backendUrl}/${URL_ITEMS}`;
                return this.http.get<Item[]>(url);
              }
            }""", encoding="utf-8")
        g = CodeGraph.empty("p")
        g.add_node(GraphNode(id="item.service", name="ItemService", type="service",
                             language="typescript", package="", file="item.service.ts"))
        enrich_graph_with_api_calls(g, tmp_path)
        assert g.nodes["item.service"].metadata["api_calls"] == ["/continents"]

    def test_calls_through_the_projects_own_http_wrapper(self, tmp_path: Path) -> None:
        (tmp_path / "api-request.service.ts").write_text("""
            export class ApiRequestService {
              constructor(private http: HttpClient, private appConfig: AppConfig) {}
              get(url: string, params?: any) { return this.http.get(this.appConfig.base + url); }
              post(url: string, body: any) { return this.http.post(this.appConfig.base + url, body); }
            }""", encoding="utf-8")
        (tmp_path / "order.service.ts").write_text("""
            export class OrderService {
              constructor(private apiRequest: ApiRequestService, private form: FormGroup) {}
              list(params: any) { return this.apiRequest.get('api/orders', params); }
              name() { return this.form.get('customer'); }
            }""", encoding="utf-8")
        g = CodeGraph.empty("p")
        g.add_node(GraphNode(id="api-request.service", name="ApiRequestService", type="service",
                             language="typescript", package="", file="api-request.service.ts",
                             methods=["get", "post"]))
        g.add_node(GraphNode(id="order.service", name="OrderService", type="service",
                             language="typescript", package="", file="order.service.ts",
                             methods=["list", "name"]))
        enrich_graph_with_api_calls(g, tmp_path)
        assert g.nodes["order.service"].metadata["api_calls"] == ["/api/orders"]  # not /customer
        assert not (g.nodes["api-request.service"].metadata or {}).get("api_calls")

    def test_absolute_url_keeps_only_its_path(self) -> None:
        source = "export class S { go() { return this.http.get('http://localhost:8080/api/vets'); } }"
        assert _paths(source) == ["/api/vets"]


class TestBackendRoutes:
    def test_the_word_class_in_a_javadoc_does_not_hide_the_class_prefix(self) -> None:
        source = '''
        /**
         * REST controller for managing users.
         * This class accesses the User entity { and has braces in its comment }.
         */
        @RestController
        @RequestMapping("/api/admin")
        public class UserResource {
            // @GetMapping("/commented-out")
            @GetMapping("/users")
            public List<User> all() { return null; }
            @GetMapping("/users/{login}")
            public User one(@PathVariable String login) { return null; }
        }'''
        routes = sorted({r.path for r in extract_routes_from_source(source, "n", "java")})
        assert routes == ["/api/admin/users", "/api/admin/users/{*}"]

    def test_paths_without_a_leading_slash_and_only_path_attributes(self) -> None:
        source = '''
        @RestController
        @RequestMapping("/api/v2/users")
        public class UserResource {
            @GetMapping(path = "username/{username}", produces = MediaType.APPLICATION_JSON_VALUE)
            public User byName(@PathVariable String username) { return null; }
            @PutMapping(value = "{id}/mode", consumes = "application/json")
            public void mode() {}
            @PostMapping("service")
            public void service() {}
        }'''
        routes = sorted({r.path for r in extract_routes_from_source(source, "n", "java")})
        assert routes == ["/api/v2/users/service", "/api/v2/users/username/{*}",
                          "/api/v2/users/{*}/mode"]

    def test_strip_java_comments_keeps_strings(self) -> None:
        stripped = strip_java_comments('String a = "http://x/y"; // gone\n/* gone too */ int b;')
        assert '"http://x/y"' in stripped and "gone" not in stripped


class TestPathMatching:
    @pytest.mark.parametrize("frontend,backend", [
        ("/api/owners", "/api/owners"),
        ("/api/owners/{*}", "/api/owners"),               # call below a controller prefix
        ("/owners", "/owners/{*}"),                       # base path and a route below it
        ("/petclinic/api/owners", "/api/owners"),         # backend served under a context path
        ("/redemptions/verify", "/api/redemptions/verify"),  # frontend base variable unknown
        ("/templates/search", "/api/template-builder/templates/search"),
    ])
    def test_matches(self, frontend: str, backend: str) -> None:
        assert _paths_match(frontend, backend)

    @pytest.mark.parametrize("frontend,backend", [
        ("/api/owners", "/"),                              # the root route is not a prefix of all
        ("/api", "/api/owners"),                           # nor is a bare base word
        ("/dashboard", "/api/analytics/dashboard"),        # one word is not evidence
        ("/debug/status", "/api/datasets/{*}/status"),     # a variable is not evidence
        ("/offers/{*}/redemptions", "/api/offers/status/{*}"),
        ("/templates/search", "/api/permissions/templates/{*}"),
        ("/api/owners", "/api/pets"),
        ("/company/location", "/product/set-quantity/{*}/{*}"),  # route variables are not evidence
    ])
    def test_does_not_match(self, frontend: str, backend: str) -> None:
        assert not _paths_match(frontend, backend)


class TestOpenApiRoutes:
    SPEC = """
openapi: 3.0.1
servers:
  - url: http://localhost:9966/petclinic/api
paths:
  /owners:
    get: {operationId: listOwners}
    post: {operationId: addOwner}
  /owners/{ownerId}:
    get: {operationId: getOwner}
  /vets:
    get: {operationId: listVets}
"""

    def _project(self, tmp_path: Path) -> tuple[CodeGraph, Path]:
        (tmp_path / "backend" / "src").mkdir(parents=True)
        (tmp_path / "backend" / "src" / "openapi.yml").write_text(self.SPEC, encoding="utf-8")
        (tmp_path / "node_modules" / "x").mkdir(parents=True)
        (tmp_path / "node_modules" / "x" / "openapi.yml").write_text(
            "openapi: 3.0.1\npaths:\n  /evil:\n    get: {operationId: listOwners}\n", encoding="utf-8")
        (tmp_path / "frontend" / "src" / "environments").mkdir(parents=True)
        (tmp_path / "frontend" / "src" / "environments" / "environment.ts").write_text(
            "export const environment = { REST_API_URL: 'http://localhost:9966/petclinic/api/' };",
            encoding="utf-8")
        (tmp_path / "frontend" / "src" / "owner.service.ts").write_text("""
            export class OwnerService {
              entityUrl = environment.REST_API_URL + 'owners';
              all() { return this.http.get<Owner[]>(this.entityUrl); }
            }""", encoding="utf-8")
        g = CodeGraph.empty("p")
        g.add_node(GraphNode(id="c.OwnerRestController", name="OwnerRestController", type="controller",
                             language="java", package="c", file="backend/src/OwnerRestController.java",
                             methods=["listOwners", "addOwner", "getOwner"], interfaces=["OwnersApi"]))
        g.add_node(GraphNode(id="c.VetRestController", name="VetRestController", type="controller",
                             language="java", package="c", file="backend/src/VetRestController.java",
                             methods=["listVets"], interfaces=["VetsApi"]))
        g.add_node(GraphNode(id="c.LegacyController", name="LegacyController", type="controller",
                             language="java", package="c", file="backend/src/LegacyController.java",
                             methods=["listOwners"], interfaces=["Serializable"]))
        g.add_node(GraphNode(id="c.OwnerMapper", name="OwnerMapper", type="class", language="java",
                             package="c", file="backend/src/OwnerMapper.java", methods=["getOwner"]))
        g.add_node(GraphNode(id="frontend/src/owner.service", name="OwnerService", type="service",
                             language="typescript", package="frontend/src",
                             file="frontend/src/owner.service.ts"))
        return g, tmp_path

    def test_controllers_get_routes_from_the_specification(self, tmp_path: Path) -> None:
        g, root = self._project(tmp_path)
        enrich_graph_with_routes(g, root)
        assert g.nodes["c.OwnerRestController"].metadata["routes"] == [
            "/petclinic/api/owners", "/petclinic/api/owners/{*}"]
        assert g.nodes["c.VetRestController"].metadata["routes"] == ["/petclinic/api/vets"]
        # Sharing a method name with an operation is not enough.
        assert not (g.nodes["c.OwnerMapper"].metadata or {}).get("routes")
        assert not (g.nodes["c.LegacyController"].metadata or {}).get("routes")

    def test_frontend_service_links_to_the_controller(self, tmp_path: Path) -> None:
        g, root = self._project(tmp_path)
        enrich_graph_with_routes(g, root)
        enrich_graph_with_api_calls(g, root)
        create_cross_layer_edges(g)
        links = {(e.source, e.target) for e in g.edges if e.kind == "cross_layer"}
        assert links == {("frontend/src/owner.service", "c.OwnerRestController")}

    def test_a_broken_or_unrelated_yaml_file_is_ignored(self, tmp_path: Path) -> None:
        g, root = self._project(tmp_path)
        (root / "backend" / "src" / "openapi.yml").write_text("{ not: [valid", encoding="utf-8")
        (root / "backend" / "api.yml").write_text("just: a config file\n", encoding="utf-8")
        enrich_graph_with_routes(g, root)
        assert not (g.nodes["c.OwnerRestController"].metadata or {}).get("routes")


class TestUrlsPassedThroughTemplates:
    def _project(self, tmp_path: Path) -> CodeGraph:
        (tmp_path / "routes.constant.ts").write_text(
            "export class Routes {\n  static CATEGORY_SEARCH = '/product/category/search?term=';\n}\n",
            encoding="utf-8")
        (tmp_path / "supplier.component.ts").write_text("""
            import { Routes } from './routes.constant';
            @Component({ selector: 'app-supplier', templateUrl: './supplier.component.html' })
            export class SupplierComponent { protected readonly ROUTES = Routes; }""", encoding="utf-8")
        (tmp_path / "supplier.component.html").write_text("""
            <app-search-dropdown [option]="'title'" [searchUrl]="ROUTES.CATEGORY_SEARCH">
            </app-search-dropdown>
            <a routerLink="/products/list">Products</a>""", encoding="utf-8")
        (tmp_path / "search-dropdown.component.ts").write_text("""
            export class SearchDropdownComponent {
              @Input() public searchUrl = '';
              constructor(private http: HttpClient) {}
              run(term: string) { return this.http.get(this.base + this.searchUrl + term); }
            }""", encoding="utf-8")
        g = CodeGraph.empty("p")
        for node_id, name in (("supplier.component", "SupplierComponent"),
                              ("search-dropdown.component", "SearchDropdownComponent")):
            g.add_node(GraphNode(id=node_id, name=name, type="component", language="typescript",
                                 package="", file=f"{node_id}.ts"))
        g.add_node(GraphNode(id="c.CategoryEndpoint", name="CategoryEndpoint", type="controller",
                             language="java", package="c", file="CategoryEndpoint.java",
                             metadata={"routes": ["/api/v1/product/category/search"]}))
        enrich_graph_with_api_calls(g, tmp_path)
        create_cross_layer_edges(g)
        return g

    def test_the_component_that_owns_the_template_is_linked(self, tmp_path: Path) -> None:
        g = self._project(tmp_path)
        assert g.nodes["supplier.component"].metadata["api_calls_via_template"] == [
            "/product/category/search"]
        links = [(e.source, e.target, e.meta["via"]) for e in g.edges if e.kind == "cross_layer"]
        assert links == [("supplier.component", "c.CategoryEndpoint", "template_input")]

    def test_a_component_that_takes_its_url_from_a_caller_is_flagged(self, tmp_path: Path) -> None:
        g = self._project(tmp_path)
        assert g.nodes["search-dropdown.component"].metadata.get("http_url_from_caller") is True
        assert not g.nodes["supplier.component"].metadata.get("http_url_from_caller")

    def test_results_say_how_a_caller_is_linked_and_that_the_list_may_be_incomplete(
        self, tmp_path: Path,
    ) -> None:
        from codemind.mcp.tools import tool_get_connections, tool_trace_request

        g = self._project(tmp_path)
        result = tool_get_connections(g, "CategoryEndpoint")
        assert result.data["called_by_frontend"][0]["name"] == "SupplierComponent"
        assert result.data["called_by_frontend"][0]["via"] == "template_input"
        assert "SearchDropdownComponent" in result.data["frontend_callers_note"]
        assert "passes the URL to a child component" in result and "may be incomplete" in result
        trace = tool_trace_request(g, "/api/v1/product/category/search")
        assert "SearchDropdownComponent" in trace.data["frontend_callers_note"]

    def test_no_note_without_such_components(self, tmp_path: Path) -> None:
        from codemind.mcp.tools import tool_get_connections

        g = self._project(tmp_path)
        g.nodes["search-dropdown.component"].metadata.pop("http_url_from_caller")
        assert "frontend_callers_note" not in tool_get_connections(g, "CategoryEndpoint").data


class TestNoBorrowedCalls:
    """Found through the graph page: services linked to controllers they never call."""

    def test_a_service_does_not_inherit_the_calls_of_a_service_it_imports(self, tmp_path: Path) -> None:
        from codemind.router.linker import route_first_link

        (tmp_path / "auth.service.ts").write_text("""
            export class AuthService {
              constructor(private http: HttpClient) {}
              login() { return this.http.post('/api/auth/login', {}); }
              headers() { return new HttpHeaders(); }
            }""", encoding="utf-8")
        (tmp_path / "dataset.service.ts").write_text("""
            import { AuthService } from './auth.service';
            export class DatasetService {
              constructor(private http: HttpClient, private auth: AuthService) {}
              all() { return this.http.get('/api/datasets', { headers: this.auth.headers() }); }
            }""", encoding="utf-8")
        g = CodeGraph.empty("p")
        for node_id, name in (("auth.service", "AuthService"), ("dataset.service", "DatasetService")):
            g.add_node(GraphNode(id=node_id, name=name, type="service", language="typescript",
                                 package="", file=f"{node_id}.ts"))
        g.add_node(GraphNode(id="c.AuthController", name="AuthController", type="controller",
                             language="java", package="c", file="AuthController.java",
                             metadata={"routes": ["/api/auth/login"]}))
        g.add_node(GraphNode(id="c.DatasetController", name="DatasetController", type="controller",
                             language="java", package="c", file="DatasetController.java",
                             metadata={"routes": ["/api/datasets"]}))
        enrich_graph_with_api_calls(g, tmp_path)
        create_cross_layer_edges(g)
        route_first_link(g, tmp_path)
        links = {(e.source, e.target) for e in g.edges if e.kind == "cross_layer"}
        assert links == {("auth.service", "c.AuthController"), ("dataset.service", "c.DatasetController")}

    def test_a_vaguer_reading_of_a_known_call_is_dropped(self, tmp_path: Path) -> None:
        (tmp_path / "environments").mkdir()
        (tmp_path / "environments" / "environment.ts").write_text(
            "export const environment = { api: { baseUrl: 'http://h:8080/api/v1' } };", encoding="utf-8")
        (tmp_path / "account.service.ts").write_text("""
            export class AccountService {
              private url = environment.api.baseUrl + '/auth/account';
              search() { return this.http.post(`${this.url}/search`, {}); }
            }""", encoding="utf-8")
        g = CodeGraph.empty("p")
        g.add_node(GraphNode(id="account.service", name="AccountService", type="service",
                             language="typescript", package="", file="account.service.ts"))
        enrich_graph_with_api_calls(g, tmp_path)
        calls = g.nodes["account.service"].metadata["api_calls"]
        assert "/search" not in calls
        assert any(c.endswith("/auth/account/search") for c in calls)


def test_a_call_links_only_to_the_most_specific_route() -> None:
    g = CodeGraph.empty("p")
    g.add_node(GraphNode(id="c.ProductEndpoint", name="ProductEndpoint", type="controller", language="java",
                         package="c", file="P.java", metadata={"routes": ["/product", "/product/create"]}))
    g.add_node(GraphNode(id="c.CategoryEndpoint", name="CategoryEndpoint", type="controller",
                         language="java", package="c", file="C.java",
                         metadata={"routes": ["/product/category/search"]}))
    g.add_node(GraphNode(id="w.CategoryService", name="CategoryService", type="service",
                         language="typescript", package="", file="c.ts",
                         metadata={"api_calls": ["/api/v1/product/category/search"]}))
    create_cross_layer_edges(g)
    links = {(e.source, e.target) for e in g.edges if e.kind == "cross_layer"}
    assert links == {("w.CategoryService", "c.CategoryEndpoint")}


def test_a_variable_in_the_call_prefers_a_variable_in_the_route() -> None:
    g = CodeGraph.empty("p")
    g.add_node(GraphNode(id="c.Dashboards", name="Dashboards", type="controller", language="java", package="c",
                         file="D.java", metadata={"routes": ["/api/dashboard", "/api/dashboard/{*}"]}))
    g.add_node(GraphNode(id="c.Widgets", name="Widgets", type="controller", language="java", package="c",
                         file="W.java", metadata={"routes": ["/api/dashboard/widgets"]}))
    g.add_node(GraphNode(id="w.DashboardService", name="DashboardService", type="service", language="typescript",
                         package="", file="d.ts", metadata={"api_calls": ["/backend/api/dashboard/{*}"]}))
    create_cross_layer_edges(g)
    assert {(e.source, e.target) for e in g.edges if e.kind == "cross_layer"} == {
        ("w.DashboardService", "c.Dashboards")}


class TestEvidence:
    """Every frontend-to-backend link says which call matched which route, with lines."""

    JAVA = """package c;
/**
 * Orders. This class has a comment
 * spanning lines.
 */
@RestController
@RequestMapping("/api/orders")
public class OrderController {
    // a comment
    @GetMapping("/{id}")
    public Order one(@PathVariable Long id) { return null; }

    @PostMapping
    public Order create(@RequestBody Order o) { return null; }
}
"""
    TS = """import { HttpClient } from '@angular/common/http';
export class OrderService {
  private url = '/api/orders';
  constructor(private http: HttpClient) {}
  // get one
  one(id: number) {
    return this.http.get<Order>(`${this.url}/${id}`);
  }
  create(o: Order) { return this.http.post<Order>(this.url, o); }
}
"""

    def _graph(self, tmp_path: Path) -> CodeGraph:
        (tmp_path / "OrderController.java").write_text(self.JAVA, encoding="utf-8")
        (tmp_path / "order.service.ts").write_text(self.TS, encoding="utf-8")
        g = CodeGraph.empty("p")
        g.add_node(GraphNode(id="c.OrderController", name="OrderController", type="controller",
                             language="java", package="c", file="OrderController.java"))
        g.add_node(GraphNode(id="order.service", name="OrderService", type="service",
                             language="typescript", package="", file="order.service.ts"))
        enrich_graph_with_routes(g, tmp_path)
        enrich_graph_with_api_calls(g, tmp_path)
        create_cross_layer_edges(g)
        return g

    def test_routes_and_calls_know_their_lines(self, tmp_path: Path) -> None:
        g = self._graph(tmp_path)
        routes = {(d["path"], d["method"]): d["line"] for d in g.nodes["c.OrderController"].metadata["route_details"]}
        assert routes[("/api/orders/{*}", "GET")] == 10
        assert routes[("/api/orders", "POST")] == 13
        calls = {(d["path"], d["method"]): d["line"] for d in g.nodes["order.service"].metadata["call_details"]}
        assert calls[("/api/orders/{*}", "GET")] == 7
        assert calls[("/api/orders", "POST")] == 9

    def test_the_link_carries_its_evidence(self, tmp_path: Path) -> None:
        g = self._graph(tmp_path)
        [edge] = [e for e in g.edges if e.kind == "cross_layer"]
        evidence = {(ev["call"], ev["call_line"], ev["route"], ev["route_line"]) for ev in edge.meta["evidence"]}
        assert ("/api/orders/{*}", 7, "/api/orders/{*}", 10) in evidence
        assert ("/api/orders", 9, "/api/orders", 13) in evidence
        assert all(ev["code"] for ev in edge.meta["evidence"])

    def test_evidence_survives_an_incremental_rebuild(self, tmp_path: Path) -> None:
        from codemind.graph.builder import GraphBuilder
        from codemind.graph.store import GraphStore

        (tmp_path / "OrderController.java").write_text(self.JAVA, encoding="utf-8")
        (tmp_path / "order.service.ts").write_text(self.TS, encoding="utf-8")
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        builder = GraphBuilder()
        graph = builder.build_with_routing(tmp_path, codemind_dir, "p")
        assert any(e.meta.get("evidence") for e in graph.edges if e.kind == "cross_layer")
        # Save the frontend file again with one more line above the call: lines move.
        (tmp_path / "order.service.ts").write_text(self.TS.replace("// get one", "// get one\n  // more"),
                                                  encoding="utf-8")
        graph = builder.rebuild_file(tmp_path / "order.service.ts", tmp_path, graph, codemind_dir)
        GraphStore().save(graph, codemind_dir)
        [edge] = [e for e in graph.edges if e.kind == "cross_layer"]
        lines = {ev["call"]: ev["call_line"] for ev in edge.meta["evidence"]}
        assert lines["/api/orders/{*}"] == 8



def test_page_links_in_a_template_are_not_requests(tmp_path) -> None:
    """Found on a real project: <a href="/terms"> was read as an API call."""
    from codemind.router.call_extractor import _template_passed_urls

    comp = tmp_path / "reg.component.ts"
    comp.write_text("@Component({ templateUrl: './reg.html' }) export class RegComponent {}", encoding="utf-8")
    (tmp_path / "reg.html").write_text(
        '<a href="/terms" target="_blank">Terms</a><img src="/assets/x.png">'
        '<app-table apiUrl="/api/offers"></app-table>', encoding="utf-8")
    assert _template_passed_urls(comp.read_text(), comp) == ["/api/offers"]
