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
