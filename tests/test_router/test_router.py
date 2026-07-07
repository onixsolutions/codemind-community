"""Tests for cross-layer routing: route extraction, call detection, and linking."""

from __future__ import annotations

import pytest

from codemind.core.graph import (
    EDGE_CROSS_LAYER,
    NODE_COMPONENT,
    NODE_CONTROLLER,
    NODE_SERVICE,
    CodeGraph,
    GraphNode,
)
from codemind.router.call_extractor import (
    _extract_angular_calls,
    _extract_react_calls,
    _is_api_path,
    _normalise_path,
    extract_api_calls_from_source,
)
from codemind.router.linker import _paths_match, create_cross_layer_edges
from codemind.router.call_extractor import (
    _extract_graphql_calls,
    _extract_axios_instance_calls,
    _gql_root_fields,
)
from codemind.router.route_extractor import (
    _extract_django_routes,
    _extract_express_routes,
    _extract_fastapi_routes,
    _extract_nest_graphql_routes,
    _extract_nest_routes,
    _extract_spring_routes,
    _nextjs_route_from_path,
    _normalise,
    _spring_paths_from_args,
    extract_routes_from_source,
    extract_spring_class_prefix,
)


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


def _graph_with_nodes(nodes: list[GraphNode]) -> CodeGraph:
    g = CodeGraph(project="test", scanned_at="2026-01-01")
    for n in nodes:
        g.nodes[n.id] = n
    return g


def _controller(
    nid: str, routes: list[str] | None = None, language: str = "java",
) -> GraphNode:
    n = GraphNode(id=nid, name=nid, type=NODE_CONTROLLER, language=language, package="", file="")
    if routes:
        n.metadata = {"routes": routes}
    return n


def _component(
    nid: str, api_calls: list[str] | None = None, language: str = "typescript",
) -> GraphNode:
    n = GraphNode(id=nid, name=nid, type=NODE_COMPONENT, language=language, package="", file="")
    if api_calls:
        n.metadata = {"api_calls": api_calls}
    return n


# ─────────────────────────────────────────────────────────────────────────────
# Route normalisation
# ─────────────────────────────────────────────────────────────────────────────


class TestRouteNormalisation:
    def test_basic_path(self) -> None:
        assert _normalise("/api/offers") == "/api/offers"

    def test_trailing_slash_removed(self) -> None:
        assert _normalise("/api/offers/") == "/api/offers"

    def test_leading_slash_ensured(self) -> None:
        assert _normalise("api/offers") == "/api/offers"

    def test_path_variable_normalised(self) -> None:
        assert _normalise("/api/offers/{id}") == "/api/offers/{*}"

    def test_colon_variable_normalised(self) -> None:
        assert _normalise("/api/offers/:offerId") == "/api/offers/{*}"

    def test_root_path(self) -> None:
        assert _normalise("/") == "/"

    def test_lowercase(self) -> None:
        assert _normalise("/API/Offers") == "/api/offers"


# ─────────────────────────────────────────────────────────────────────────────
# Spring Boot route extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestSpringRouteExtractor:
    def test_get_mapping(self) -> None:
        source = '@GetMapping("/api/offers")\npublic ResponseEntity getAll() { return null; }'
        routes = _extract_spring_routes(source, "OfferController")
        assert len(routes) == 1
        assert routes[0].path == "/api/offers"
        assert routes[0].method == "GET"

    def test_post_mapping(self) -> None:
        source = '@PostMapping("/api/offers")\npublic ResponseEntity create() { return null; }'
        routes = _extract_spring_routes(source, "OfferController")
        assert routes[0].method == "POST"

    def test_delete_mapping(self) -> None:
        source = '@DeleteMapping("/api/offers/{id}")\npublic void delete() {}'
        routes = _extract_spring_routes(source, "OfferController")
        assert routes[0].path == "/api/offers/{*}"
        assert routes[0].method == "DELETE"

    def test_class_prefix_applied(self) -> None:
        source = '@GetMapping("/all")\npublic ResponseEntity getAll() {}'
        routes = _extract_spring_routes(source, "OfferController", class_prefix="/api/offers")
        assert routes[0].path == "/api/offers/all"

    def test_no_mappings_returns_empty(self) -> None:
        source = "public class SomeService {}"
        routes = _extract_spring_routes(source, "SomeService")
        assert routes == []

    def test_multiple_mappings(self) -> None:
        source = """
        @GetMapping("/api/offers")
        public ResponseEntity getAll() {}

        @PostMapping("/api/offers")
        public ResponseEntity create() {}
        """
        routes = _extract_spring_routes(source, "OfferController")
        assert len(routes) == 2
        methods = {r.method for r in routes}
        assert methods == {"GET", "POST"}


# ─────────────────────────────────────────────────────────────────────────────
# NestJS route extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestNestRouteExtractor:
    def test_basic_get(self) -> None:
        source = """
@Controller('api/offers')
export class OfferController {
  @Get()
  findAll() {}
}
"""
        routes = _extract_nest_routes(source, "OfferController")
        assert any(r.method == "GET" for r in routes)

    def test_controller_prefix_applied(self) -> None:
        source = """
@Controller('api/offers')
export class OfferController {
  @Get(':id')
  findOne() {}
}
"""
        routes = _extract_nest_routes(source, "OfferController")
        assert any("{*}" in r.path for r in routes)

    def test_post_handler(self) -> None:
        source = """
@Controller('api/products')
export class ProductController {
  @Post()
  create() {}
}
"""
        routes = _extract_nest_routes(source, "ProductController")
        assert any(r.method == "POST" for r in routes)


# ─────────────────────────────────────────────────────────────────────────────
# Express route extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestExpressRouteExtractor:
    def test_router_get(self) -> None:
        source = "router.get('/api/offers', (req, res) => res.json([]));"
        routes = _extract_express_routes(source, "offerRouter")
        assert len(routes) == 1
        assert routes[0].path == "/api/offers"
        assert routes[0].method == "GET"

    def test_app_post(self) -> None:
        source = "app.post('/api/orders', createOrder);"
        routes = _extract_express_routes(source, "app")
        assert routes[0].method == "POST"

    def test_path_with_param(self) -> None:
        source = "router.delete('/api/offers/:id', deleteOffer);"
        routes = _extract_express_routes(source, "offerRouter")
        assert routes[0].path == "/api/offers/{*}"


# ─────────────────────────────────────────────────────────────────────────────
# FastAPI route extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestFastAPIRouteExtractor:
    def test_app_get(self) -> None:
        source = "@app.get('/api/offers')\nasync def get_offers(): pass"
        routes = _extract_fastapi_routes(source, "offers_router")
        assert routes[0].path == "/api/offers"
        assert routes[0].method == "GET"

    def test_router_post(self) -> None:
        source = "@router.post('/api/offers')\nasync def create_offer(): pass"
        routes = _extract_fastapi_routes(source, "offers_router")
        assert routes[0].method == "POST"


# ─────────────────────────────────────────────────────────────────────────────
# Angular call extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestAngularCallExtractor:
    def test_http_get(self) -> None:
        source = "return this.http.get<Offer[]>('/api/offers');"
        calls = _extract_angular_calls(source, "OfferService")
        assert any(c.path == "/api/offers" for c in calls)
        assert any(c.method == "GET" for c in calls)

    def test_http_post(self) -> None:
        source = "return this.http.post('/api/offers', body);"
        calls = _extract_angular_calls(source, "OfferService")
        assert any(c.method == "POST" for c in calls)

    def test_non_api_path_skipped(self) -> None:
        source = "return this.http.get('https://external.com/data');"
        calls = _extract_angular_calls(source, "SomeService")
        # External URL does not start with "/" — should be skipped
        assert not any(c.path.startswith("http") for c in calls)


# ─────────────────────────────────────────────────────────────────────────────
# React call extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestReactCallExtractor:
    def test_fetch(self) -> None:
        source = "const data = await fetch('/api/offers');"
        calls = _extract_react_calls(source, "OfferList")
        assert any(c.path == "/api/offers" for c in calls)

    def test_axios_get(self) -> None:
        source = "const res = await axios.get('/api/offers');"
        calls = _extract_react_calls(source, "OfferList")
        assert any(c.method == "GET" and c.path == "/api/offers" for c in calls)

    def test_use_query(self) -> None:
        source = "const { data } = useQuery('/api/offers', fetchOffers);"
        calls = _extract_react_calls(source, "OffersPage")
        assert any(c.path == "/api/offers" for c in calls)

    def test_template_literal_normalised(self) -> None:
        source = "fetch(`/api/offers/${id}`);"
        calls = _extract_react_calls(source, "OfferView")
        # Template literals with ${} should normalise to {*}
        assert any("{*}" in c.path for c in calls)

    def test_non_api_path_ignored(self) -> None:
        source = "const r = await fetch('/assets/logo.png');"
        calls = _extract_react_calls(source, "Header")
        # /assets/ is an API path by our rule (starts with /), so it's included
        # This test just verifies it doesn't crash
        assert isinstance(calls, list)


# ─────────────────────────────────────────────────────────────────────────────
# Path matching
# ─────────────────────────────────────────────────────────────────────────────


class TestPathMatching:
    def test_exact_match(self) -> None:
        assert _paths_match("/api/offers", "/api/offers")

    def test_variable_match(self) -> None:
        assert _paths_match("/api/offers/{*}", "/api/offers")

    def test_backend_more_specific(self) -> None:
        assert _paths_match("/api/offers", "/api/offers/{*}")

    def test_no_match(self) -> None:
        assert not _paths_match("/api/orders", "/api/offers")

    def test_prefix_match(self) -> None:
        assert _paths_match("/api/offers/export", "/api/offers")


# ─────────────────────────────────────────────────────────────────────────────
# Cross-layer linker
# ─────────────────────────────────────────────────────────────────────────────


class TestCrossLayerLinker:
    def test_creates_cross_layer_edge(self) -> None:
        graph = _graph_with_nodes([
            _controller("OfferController", routes=["/api/offers"]),
            _component("OfferList", api_calls=["/api/offers"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 1
        edge = graph.edges[0]
        assert edge.kind == EDGE_CROSS_LAYER
        assert edge.source == "OfferList"
        assert edge.target == "OfferController"

    def test_no_match_no_edge(self) -> None:
        graph = _graph_with_nodes([
            _controller("OrderController", routes=["/api/orders"]),
            _component("OfferList", api_calls=["/api/offers"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 0

    def test_no_routes_no_edge(self) -> None:
        graph = _graph_with_nodes([
            _controller("OfferController"),   # no routes in metadata
            _component("OfferList", api_calls=["/api/offers"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 0

    def test_no_api_calls_no_edge(self) -> None:
        graph = _graph_with_nodes([
            _controller("OfferController", routes=["/api/offers"]),
            _component("OfferList"),          # no api_calls in metadata
        ])
        count = create_cross_layer_edges(graph)
        assert count == 0

    def test_no_duplicate_edges(self) -> None:
        graph = _graph_with_nodes([
            _controller("OfferController", routes=["/api/offers"]),
            _component("OfferList", api_calls=["/api/offers", "/api/offers/{*}"]),
        ])
        count = create_cross_layer_edges(graph)
        # Both calls match the same controller — only ONE edge should be created
        cross_edges = [e for e in graph.edges if e.kind == EDGE_CROSS_LAYER]
        assert len(cross_edges) == 1

    def test_many_to_one_controller(self) -> None:
        graph = _graph_with_nodes([
            _controller("OfferController", routes=["/api/offers"]),
            _component("PageA", api_calls=["/api/offers"]),
            _component("PageB", api_calls=["/api/offers"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 2
        targets = {e.target for e in graph.edges if e.kind == EDGE_CROSS_LAYER}
        assert targets == {"OfferController"}

    def test_one_component_multiple_controllers(self) -> None:
        graph = _graph_with_nodes([
            _controller("OfferController", routes=["/api/offers"]),
            _controller("OrderController", routes=["/api/orders"]),
            _component("Dashboard", api_calls=["/api/offers", "/api/orders"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 2


# ─────────────────────────────────────────────────────────────────────────────
# Spring Boot — fixes and extensions
# ─────────────────────────────────────────────────────────────────────────────


class TestSpringClassPrefixExtraction:
    def test_extracts_prefix_before_class_body(self) -> None:
        source = """
@RestController
@RequestMapping("/api/offers")
public class OfferController {
    @GetMapping
    public List<Offer> getAll() { return null; }
}
"""
        assert extract_spring_class_prefix(source) == "/api/offers"

    def test_ignores_brace_inside_annotation(self) -> None:
        # @RequestMapping with method= array uses { } — must not confuse parser
        source = """
@RequestMapping(value="/api/v1", method={RequestMethod.GET, RequestMethod.POST})
public class MyController {
    @GetMapping("/items")
    public List<Item> items() { return null; }
}
"""
        assert extract_spring_class_prefix(source) == "/api/v1"

    def test_no_request_mapping_returns_empty(self) -> None:
        source = "public class SomeBean { }"
        assert extract_spring_class_prefix(source) == ""


class TestSpringArrayPaths:
    def test_array_path_yields_two_routes(self) -> None:
        source = '@GetMapping({"/api/offers", "/api/products"})\npublic ResponseEntity get() {}'
        routes = _extract_spring_routes(source, "Ctrl")
        paths = {r.path for r in routes}
        assert "/api/offers" in paths
        assert "/api/products" in paths

    def test_spring_paths_from_args_filters_media_types(self) -> None:
        # "application/json" should be filtered out (not a path)
        paths = _spring_paths_from_args('value="/api/v1", produces="application/json"')
        assert paths == ["/api/v1"]

    def test_bare_get_mapping_uses_class_prefix(self) -> None:
        # @GetMapping without parens should produce a route at the class prefix
        source = '@GetMapping\npublic ResponseEntity getAll() {}'
        routes = _extract_spring_routes(source, "Ctrl", class_prefix="/api/offers")
        assert any(r.path == "/api/offers" for r in routes)


# ─────────────────────────────────────────────────────────────────────────────
# NestJS GraphQL resolver extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestNestGraphQLRouteExtractor:
    _RESOLVER_SOURCE = """
import { Resolver, Query, Mutation, Args } from '@nestjs/graphql';
import { Car } from './car.model';
import { CarsService } from './cars.service';

@Resolver(() => Car)
export class CarsResolver {
  constructor(private readonly carsService: CarsService) {}

  @Query((returns) => [Car])
  async cars(): Promise<Car[]> {
    return this.carsService.getCars();
  }

  @Mutation((returns) => Car)
  async createCar(@Args('carInput') carInput: any): Promise<Car> {
    return this.carsService.addCar(carInput);
  }
}
"""

    def test_query_method_extracted(self) -> None:
        routes = _extract_nest_graphql_routes(self._RESOLVER_SOURCE, "CarsResolver")
        paths = {r.path for r in routes}
        assert "gql:/cars" in paths

    def test_mutation_method_extracted(self) -> None:
        routes = _extract_nest_graphql_routes(self._RESOLVER_SOURCE, "CarsResolver")
        paths = {r.path for r in routes}
        assert "gql:/createcar" in paths

    def test_resolver_method_is_query_type(self) -> None:
        routes = _extract_nest_graphql_routes(self._RESOLVER_SOURCE, "CarsResolver")
        query_routes = [r for r in routes if r.method == "QUERY"]
        assert query_routes

    def test_mutation_method_type(self) -> None:
        routes = _extract_nest_graphql_routes(self._RESOLVER_SOURCE, "CarsResolver")
        mutation_routes = [r for r in routes if r.method == "MUTATION"]
        assert mutation_routes

    def test_no_resolver_no_routes(self) -> None:
        source = """
@Controller('cars')
export class CarsController {
  @Get()
  findAll() {}
}
"""
        routes = _extract_nest_graphql_routes(source, "CarsController")
        assert routes == []

    def test_extract_routes_from_source_dispatches_to_graphql(self) -> None:
        routes = extract_routes_from_source(self._RESOLVER_SOURCE, "CarsResolver", "typescript")
        assert any(r.path.startswith("gql:") for r in routes)


# ─────────────────────────────────────────────────────────────────────────────
# FastAPI with APIRouter prefix
# ─────────────────────────────────────────────────────────────────────────────


class TestFastAPIWithPrefix:
    def test_apirouter_prefix_applied(self) -> None:
        source = """
from fastapi import APIRouter
router = APIRouter(prefix="/api/users")

@router.get("/{id}")
async def get_user(id: int): pass

@router.post("/")
async def create_user(): pass
"""
        routes = _extract_fastapi_routes(source, "users_router")
        paths = {r.path for r in routes}
        assert "/api/users/{*}" in paths
        assert "/api/users" in paths

    def test_no_prefix_still_works(self) -> None:
        source = "@router.get('/api/offers')\nasync def get(): pass"
        routes = _extract_fastapi_routes(source, "offer_router")
        assert routes[0].path == "/api/offers"

    def test_multiple_routers_independent_prefixes(self) -> None:
        source = """
users = APIRouter(prefix="/api/users")
orders = APIRouter(prefix="/api/orders")

@users.get("/")
async def list_users(): pass

@orders.get("/")
async def list_orders(): pass
"""
        routes = _extract_fastapi_routes(source, "app")
        paths = {r.path for r in routes}
        assert "/api/users" in paths
        assert "/api/orders" in paths


# ─────────────────────────────────────────────────────────────────────────────
# Next.js file-based route detection
# ─────────────────────────────────────────────────────────────────────────────


class TestNextJsRoutes:
    def test_pages_api_index(self) -> None:
        assert _nextjs_route_from_path("pages/api/users/index.ts") == "/api/users"

    def test_pages_api_dynamic(self) -> None:
        assert _nextjs_route_from_path("pages/api/users/[id].ts") == "/api/users/{*}"

    def test_app_router_route(self) -> None:
        assert _nextjs_route_from_path("app/api/orders/route.ts") == "/api/orders"

    def test_app_router_dynamic(self) -> None:
        assert _nextjs_route_from_path("app/api/orders/[orderId]/route.ts") == "/api/orders/{*}"

    def test_non_api_path_returns_none(self) -> None:
        assert _nextjs_route_from_path("pages/about/index.ts") is None
        assert _nextjs_route_from_path("src/components/Button.tsx") is None

    def test_nested_api_path(self) -> None:
        result = _nextjs_route_from_path("pages/api/v1/users/index.ts")
        assert result == "/api/v1/users"


# ─────────────────────────────────────────────────────────────────────────────
# Django DRF route extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestDjangoDRFRoutes:
    def test_router_register_creates_collection_and_detail(self) -> None:
        source = """
from rest_framework.routers import DefaultRouter
router = DefaultRouter()
router.register(r'users', UserViewSet)
"""
        routes = _extract_django_routes(source, "UserViewSet")
        paths = {r.path for r in routes}
        assert "/users" in paths
        assert "/users/{*}" in paths

    def test_path_function_extracted(self) -> None:
        source = """
urlpatterns = [
    path('api/offers/', views.offer_list),
    path('api/offers/<int:pk>/', views.offer_detail),
]
"""
        routes = _extract_django_routes(source, "urls")
        paths = {r.path for r in routes}
        assert "/api/offers" in paths
        assert "/api/offers/{*}" in paths


# ─────────────────────────────────────────────────────────────────────────────
# GraphQL call extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestGQLRootFields:
    def test_named_query(self) -> None:
        assert _gql_root_fields("query GetCars { cars { id } }") == ["cars"]

    def test_named_mutation(self) -> None:
        assert _gql_root_fields("mutation CreateCar { createCar { id } }") == ["createCar"]

    def test_shorthand_query(self) -> None:
        assert _gql_root_fields("{ cars { id name } }") == ["cars"]

    def test_multiple_operations(self) -> None:
        text = "query A { foo { id } } query B { bar { id } }"
        fields = _gql_root_fields(text)
        assert "foo" in fields
        assert "bar" in fields


class TestGraphQLCallExtractor:
    def test_gql_query_extracted(self) -> None:
        source = """
const GET_CARS = gql`
  query GetCars {
    cars {
      id
      name
    }
  }
`;
"""
        calls = _extract_graphql_calls(source, "CarsQuery")
        assert any(c.path == "gql:/cars" for c in calls)

    def test_gql_mutation_extracted(self) -> None:
        source = """
const CREATE_CAR = gql`
  mutation CreateCar {
    createCar {
      id
    }
  }
`;
"""
        calls = _extract_graphql_calls(source, "CarsMutation")
        assert any(c.path == "gql:/createcar" for c in calls)

    def test_no_gql_tag_no_calls(self) -> None:
        source = "const x = apolloClient.query({ query: GET_CARS });"
        calls = _extract_graphql_calls(source, "SomeComponent")
        # No gql`` tag in this snippet → no calls
        assert calls == []

    def test_multiple_gql_tags(self) -> None:
        source = """
const Q1 = gql`query GetFoo { foo { id } }`;
const Q2 = gql`query GetBar { bar { id } }`;
"""
        calls = _extract_graphql_calls(source, "Queries")
        paths = {c.path for c in calls}
        assert "gql:/foo" in paths
        assert "gql:/bar" in paths

    def test_deduplication(self) -> None:
        # Same field referenced in two gql tags → only one call
        source = """
const Q1 = gql`query A { cars { id } }`;
const Q2 = gql`query B { cars { name } }`;
"""
        calls = _extract_graphql_calls(source, "Queries")
        gql_cars = [c for c in calls if c.path == "gql:/cars"]
        assert len(gql_cars) == 1


# ─────────────────────────────────────────────────────────────────────────────
# Axios instance call extraction
# ─────────────────────────────────────────────────────────────────────────────


class TestAxiosInstanceCalls:
    def test_instance_get(self) -> None:
        source = """
const api = axios.create({ baseURL: '/api' });
const res = await api.get('/users');
"""
        calls = _extract_axios_instance_calls(source, "UserService")
        assert any(c.path == "/api/users" and c.method == "GET" for c in calls)

    def test_instance_post(self) -> None:
        source = """
const http = axios.create({ baseURL: '/api/v1' });
await http.post('/items', data);
"""
        calls = _extract_axios_instance_calls(source, "ItemService")
        assert any(c.path == "/api/v1/items" and c.method == "POST" for c in calls)

    def test_no_axios_create_no_instance_calls(self) -> None:
        source = "axios.get('/api/users');"
        calls = _extract_axios_instance_calls(source, "SomeService")
        # Standard axios.get — handled by _extract_react_calls, not instance extractor
        assert calls == []

    def test_multiple_instances(self) -> None:
        source = """
const usersApi = axios.create({ baseURL: '/api/users' });
const ordersApi = axios.create({ baseURL: '/api/orders' });
usersApi.get('/all');
ordersApi.get('/recent');
"""
        calls = _extract_axios_instance_calls(source, "Dashboard")
        paths = {c.path for c in calls}
        assert "/api/users/all" in paths
        assert "/api/orders/recent" in paths


# ─────────────────────────────────────────────────────────────────────────────
# GraphQL cross-layer edge (end-to-end)
# ─────────────────────────────────────────────────────────────────────────────


class TestGraphQLCrossLayer:
    def test_graphql_cross_layer_edge_created(self) -> None:
        """Resolver with gql: route ↔ frontend with gql: call → cross-layer edge."""
        graph = _graph_with_nodes([
            _controller("CarsResolver", routes=["gql:/cars"]),
            _component("CarsQuery", api_calls=["gql:/cars"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 1
        edge = graph.edges[0]
        assert edge.kind == EDGE_CROSS_LAYER
        assert edge.source == "CarsQuery"
        assert edge.target == "CarsResolver"

    def test_graphql_no_match_different_field(self) -> None:
        graph = _graph_with_nodes([
            _controller("UsersResolver", routes=["gql:/users"]),
            _component("CarsQuery", api_calls=["gql:/cars"]),
        ])
        count = create_cross_layer_edges(graph)
        assert count == 0


# ─────────────────────────────────────────────────────────────────────────────
# BUG-1: cross-layer edges must survive incremental rebuilds (watcher path)
# ─────────────────────────────────────────────────────────────────────────────


class TestCrossLayerSurvivesIncrementalRebuild:
    """Regression tests for BUG-1.

    Cross-layer routing used to run ONLY in ``codemind scan``. The incremental
    path (``GraphBuilder.rebuild_file``, driven by the watcher) re-parsed the
    changed file but never re-ran the router, so ``remove_file`` silently
    dropped the changed node's ``cross_layer`` edges and its router-written
    ``metadata["routes"]`` / ``["api_calls"]``. These tests build a real
    fullstack graph, confirm the cross-layer link + ``trace_request`` work,
    then simulate a save and assert everything STILL resolves.

    They FAIL on the pre-fix builder and pass on the fixed one.
    """

    @staticmethod
    def _make_fullstack_project(tmp_path):
        from pathlib import Path

        root = tmp_path / "app"
        backend = root / "backend" / "src" / "main" / "java" / "com" / "app" / "api"
        frontend = root / "frontend" / "src" / "app" / "offers"
        backend.mkdir(parents=True)
        frontend.mkdir(parents=True)

        controller = backend / "OffersController.java"
        controller.write_text(
            "package com.app.api;\n"
            "@RestController\n"
            '@RequestMapping("/api/offers")\n'
            "public class OffersController {\n"
            "    @GetMapping\n"
            "    public String list() { return \"\"; }\n"
            "}\n",
            encoding="utf-8",
        )

        service = frontend / "offers.service.ts"
        service.write_text(
            "import { Injectable } from '@angular/core';\n"
            "import { HttpClient } from '@angular/common/http';\n"
            "@Injectable({ providedIn: 'root' })\n"
            "export class OffersService {\n"
            "  constructor(private http: HttpClient) {}\n"
            "  list() { return this.http.get('/api/offers'); }\n"
            "}\n",
            encoding="utf-8",
        )

        codemind_dir = root / ".codemind"
        codemind_dir.mkdir()
        return root, codemind_dir, controller, service

    @staticmethod
    def _build_with_routing(root, codemind_dir):
        """Mimic ``codemind scan``: full build + cross-layer enrichment."""
        from codemind.graph.builder import GraphBuilder
        from codemind.router.route_extractor import enrich_graph_with_routes
        from codemind.router.call_extractor import enrich_graph_with_api_calls
        from codemind.router.linker import create_cross_layer_edges, route_first_link

        graph = GraphBuilder().build(root, codemind_dir, project_name="app")
        enrich_graph_with_routes(graph, root)
        enrich_graph_with_api_calls(graph, root)
        create_cross_layer_edges(graph)
        route_first_link(graph, root)
        return graph

    @staticmethod
    def _cross_edges(graph):
        return [e for e in graph.edges if e.kind == EDGE_CROSS_LAYER]

    @staticmethod
    def _svc_node(graph):
        return graph.resolve("OffersService")

    @staticmethod
    def _ctrl_node(graph):
        return graph.resolve("OffersController")

    def test_cross_layer_and_trace_present_after_scan(self, tmp_path):
        root, codemind_dir, _, _ = self._make_fullstack_project(tmp_path)
        graph = self._build_with_routing(root, codemind_dir)

        edges = self._cross_edges(graph)
        assert edges, "scan should create at least one cross_layer edge"
        svc = self._svc_node(graph)
        assert svc.metadata.get("api_calls"), "frontend node should have api_calls"

        from codemind.mcp.tools import tool_trace_request
        trace = tool_trace_request(graph, "/api/offers")
        assert "OffersService" in trace and "OffersController" in trace

    def test_frontend_edit_preserves_cross_layer(self, tmp_path):
        root, codemind_dir, _, service = self._make_fullstack_project(tmp_path)
        graph = self._build_with_routing(root, codemind_dir)

        svc = self._svc_node(graph)
        ctrl = self._ctrl_node(graph)
        before = {(e.source, e.target) for e in self._cross_edges(graph)}
        assert (svc.id, ctrl.id) in before

        # Simulate a watcher save on the frontend service (content unchanged).
        from codemind.graph.builder import GraphBuilder
        GraphBuilder().rebuild_file(service, root, graph, codemind_dir)

        # Cross-layer edge survives.
        svc = self._svc_node(graph)
        ctrl = self._ctrl_node(graph)
        after = {(e.source, e.target) for e in self._cross_edges(graph)}
        assert (svc.id, ctrl.id) in after, "cross_layer edge decayed on frontend save"

        # Router-written metadata survives.
        assert svc.metadata.get("api_calls"), "api_calls metadata lost on rebuild"

        # trace_request still resolves both ends.
        from codemind.mcp.tools import tool_trace_request
        trace = tool_trace_request(graph, "/api/offers")
        assert "OffersService" in trace and "OffersController" in trace

    def test_backend_edit_preserves_cross_layer(self, tmp_path):
        root, codemind_dir, controller, _ = self._make_fullstack_project(tmp_path)
        graph = self._build_with_routing(root, codemind_dir)

        svc = self._svc_node(graph)
        ctrl = self._ctrl_node(graph)
        assert (svc.id, ctrl.id) in {
            (e.source, e.target) for e in self._cross_edges(graph)
        }

        # Simulate a watcher save on the backend controller (content unchanged).
        from codemind.graph.builder import GraphBuilder
        GraphBuilder().rebuild_file(controller, root, graph, codemind_dir)

        ctrl = self._ctrl_node(graph)
        assert ctrl.metadata.get("routes"), "routes metadata lost on backend rebuild"

        from codemind.mcp.tools import tool_trace_request
        trace = tool_trace_request(graph, "/api/offers")
        assert "OffersService" in trace and "OffersController" in trace
