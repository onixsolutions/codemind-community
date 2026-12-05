"""HTTP call extraction from frontend source files.

Detects outgoing API calls from:
- Angular:    this.http.get('/api/...'), this.http.post('/api/...')
- React:      fetch('/api/...'), axios.get('/api/...'), useQuery('/api/...')
- GraphQL:    gql`` tagged template literals → virtual ``gql:/<field>`` paths
              (Apollo Client, urql, graphql-tag)
- Axios inst: const api = axios.create({ baseURL: '/api' }); api.get('/users')

All calls are stored as ``metadata["api_calls"]`` on the frontend GraphNode, and
are used by the cross-layer linker to create EDGE_CROSS_LAYER edges.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from codemind.core.graph import CodeGraph


@dataclass
class ApiCall:
    """An outgoing HTTP (or virtual GraphQL) call detected in frontend source code."""

    node_id: str      # graph node that makes the call
    method: str       # GET | POST | PUT | DELETE | PATCH | QUERY | MUTATION | *
    path: str         # normalised path, e.g. "/api/offers" or "gql:/cars"
    raw: str = ""     # original string
    line: int = 0     # 1-based line of the call in the source file; 0 when unknown


# ── Angular HttpClient ────────────────────────────────────────────────────────

# Matches: this.http.get<T>('/api/...') and this.http.post('/api/...')
_ANGULAR_HTTP_RE = re.compile(
    r'(?:this\.)?\bhttp\s*\.\s*(get|post|put|delete|patch|request)'
    r'(?:<[^(]*>)?\s*\(\s*[`"\'](.*?)[`"\']',
    re.MULTILINE | re.IGNORECASE,
)
# Matches: this.http.get(this.fieldName, ...) — direct field reference (no quotes)
# Also handles method chaining across lines: this.http\n  .get(this.field, ...)
_ANGULAR_HTTP_FIELD_RE = re.compile(
    r'(?:this\.)?\bhttp\s*\.\s*(get|post|put|delete|patch|request)'
    r'(?:<[^(]*>)?\s*\(\s*this\.(\w+)',
    re.MULTILINE | re.IGNORECASE,
)

# ── Angular environment URL parsing ──────────────────────────────────────────

_ENV_API_URL_RE = re.compile(
    r'\bapiUrl\s*:\s*["\']([^"\']+)["\']',
    re.MULTILINE,
)


def _angular_env_api_path(project_root: Path) -> str:
    """Extract the path component of ``apiUrl`` from Angular environment files.

    For example, ``apiUrl: 'http://localhost:8081/api'`` → ``/api``.
    Returns ``""`` if not found.
    """
    from codemind.router.project_files import find_project_files

    for env_file in find_project_files(project_root).env_files:
        try:
            content = env_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = _ENV_API_URL_RE.search(content)
        if m:
            url = m.group(1)
            # Strip protocol+host, keep only path portion
            if "://" in url:
                url = url.split("://", 1)[1]  # remove http://
                url = url[url.find("/"):]      # remove host:port, keep /path
            return url.rstrip("/")
    return ""


# ── Angular class-field URL base detection ───────────────────────────────────

# Detect class field URL bases, e.g.:
#   private readonly baseUrl = buildApiUrl('/api/action-plans')
#   private apiUrl = `${environment.apiUrl}/api/users`
#   private URL = environment.apiUrl + '/api/kpis'
#   private baseUrl = `${this.env.apiUrl}/api/kpis`
#   private baseUrl = `${environment.apiUrl}/offers`   (env already has /api)
_ANGULAR_FIELD_BUILD_URL_RE = re.compile(
    r'(?:private|protected|public)\s+(?:readonly\s+)?(\w+)\s*=\s*'
    r'\w+\s*\(\s*["\']([^"\']+)["\']',   # anyHelper('/api/path')
    re.MULTILINE,
)
_ANGULAR_FIELD_TEMPLATE_RE = re.compile(
    r'(?:private|protected|public)\s+(?:readonly\s+)?(\w+)\s*=\s*'
    r'`[^`]*?(/api/[^`${}]+)[^`]*`',     # `${env.url}/api/path`
    re.MULTILINE,
)
_ANGULAR_FIELD_CONCAT_RE = re.compile(
    r'(?:private|protected|public)\s+(?:readonly\s+)?(\w+)\s*=\s*'
    r'[^"\'`\n]+\+\s*["\']([^"\']+)["\']',  # env.url + '/api/path'
    re.MULTILINE,
)
# `${environment.xxx}/endpoint` where env var already contains /api
_ANGULAR_FIELD_ENV_SUFFIX_RE = re.compile(
    r'(?:private|protected|public)\s+(?:readonly\s+)?(\w+)\s*=\s*'
    r'`\$\{(?:environment|this\.env|\w+)\.\w+\}(/[^`{$\n]+)`',
    re.MULTILINE,
)


def _extract_angular_base_urls(source: str, env_api_path: str = "") -> dict[str, str]:
    """Extract Angular service field → base API path mappings.

    Resolves common patterns where the HTTP call URL is built from a class field:

        private baseUrl = buildApiUrl('/api/action-plans')   → {baseUrl: '/api/action-plans'}
        private apiUrl = `${environment.apiUrl}/api/auth`    → {apiUrl: '/api/auth'}
        private url    = environment.apiUrl + '/api/kpis'    → {url: '/api/kpis'}
        private baseUrl = `${environment.apiUrl}/offers`     → {baseUrl: '/api/offers'}
          (when env_api_path='/api', combines to '/api/offers')

    ``env_api_path`` is the path segment of the environment ``apiUrl`` (e.g.
    ``/api`` from ``http://localhost:8081/api``), used to resolve the last
    pattern above.
    """
    mapping: dict[str, str] = {}

    for m in _ANGULAR_FIELD_BUILD_URL_RE.finditer(source):
        path = m.group(2)
        if path.startswith("/"):
            mapping[m.group(1)] = path

    for m in _ANGULAR_FIELD_TEMPLATE_RE.finditer(source):
        path = m.group(2).rstrip()
        if path.startswith("/api"):
            mapping[m.group(1)] = path

    for m in _ANGULAR_FIELD_CONCAT_RE.finditer(source):
        path = m.group(2)
        if path.startswith("/"):
            mapping[m.group(1)] = path

    # `${environment.apiUrl}/endpoint` — combine env path with suffix
    for m in _ANGULAR_FIELD_ENV_SUFFIX_RE.finditer(source):
        field = m.group(1)
        suffix = m.group(2).rstrip()
        if field in mapping:
            continue  # Already resolved by a more specific pattern
        if env_api_path:
            # env_api_path already ends with e.g. /api → combine
            combined = env_api_path.rstrip("/") + suffix
            if combined.startswith("/"):
                mapping[field] = combined
        elif suffix.startswith("/api"):
            # No env hint but suffix already has /api
            mapping[field] = suffix

    return mapping


def _resolve_angular_path(raw_path: str, base_urls: dict[str, str]) -> str:
    """Replace ``${this.fieldName}`` or ``${fieldName}`` placeholders with known base paths."""
    resolved = raw_path
    for field_name, base_path in base_urls.items():
        resolved = resolved.replace(f"${{{field_name}}}", base_path)
        resolved = resolved.replace(f"${{this.{field_name}}}", base_path)
    return resolved


def _extract_angular_calls(source: str, node_id: str, env_api_path: str = "") -> list[ApiCall]:
    base_urls = _extract_angular_base_urls(source, env_api_path)
    calls: list[ApiCall] = []
    for m in _ANGULAR_HTTP_RE.finditer(source):
        method = m.group(1).upper()
        raw_path = m.group(2)
        # Resolve class-field URL variables to their embedded API paths
        resolved = _resolve_angular_path(raw_path, base_urls) if base_urls else raw_path
        if resolved.startswith(("/", "${", "this.", "env")):
            calls.append(ApiCall(
                node_id=node_id,
                method=method,
                path=_normalise_path(resolved),
                raw=raw_path,
                line=source.count("\n", 0, m.start()) + 1,
            ))
    # Handle: this.http.get(this.fieldName, ...) — direct field reference without quotes
    for m in _ANGULAR_HTTP_FIELD_RE.finditer(source):
        field = m.group(2)
        if field in base_urls:
            calls.append(ApiCall(
                node_id=node_id,
                method=m.group(1).upper(),
                path=_normalise_path(base_urls[field]),
                raw=f"this.{field}",
                line=source.count("\n", 0, m.start()) + 1,
            ))
    return calls


# ── General URL-expression resolution (any field name, any base variable) ────
#
# The patterns above grew from projects that write `/api/...` literally. Real projects also write
#   entityUrl = environment.REST_API_URL + 'owners';
#   protected readonly resourceUrl = `${serverApiUrl}api/bank-accounts`;
#   private resourceUrl = this.applicationConfigService.getEndpointFor('api/users');
# and then call `this.http.get(this.entityUrl)` or `` this.http.get(`${this.resourceUrl}/${id}`) ``.
# The functions below evaluate such expressions: literals are kept, known fields and environment
# values are substituted, and anything else becomes the wildcard ``{*}``.

_BASE = "\x00"  # stands for "a base URL we could not read": host, context path, or both

_ENV_VALUE_RE = re.compile(r'\b(\w+)\s*:\s*[`"\']([^`"\'\n]*)[`"\']')
_FIELD_DECL_RE = re.compile(
    r'^[ \t]*(?:(?:private|protected|public|readonly|static|const|let|var|export)\s+)*'
    r'(\w+)\s*(?::\s*[\w<>\[\], |]+?)?\s*=\s*([^;\n]*[`"\'][^;\n]*)',
    re.MULTILINE,
)
_WORD_CONST_RE = re.compile(
    r'^[ \t]*(?:export\s+)?const\s+([A-Z][A-Z0-9_]*)\s*(?::\s*string)?\s*=\s*[`"\']([\w\-./]+)[`"\']\s*;?\s*$',
    re.MULTILINE,
)
_GETTER_RE = re.compile(
    r'\bget\s+(\w+)\s*\(\s*\)\s*(?::\s*[\w<>\[\]| ]+)?\s*\{\s*return\s+((?:`[^`]*`|[^;}`])+);?\s*\}'
)
_LOCAL_DECL_RE = r'\b(?:const|let|var)\s+%s\s*(?::\s*[\w<>\[\]]+)?\s*=\s*([^;]+);'
_EXPR_PART_RE = re.compile(r'`[^`]*`|"[^"]*"|\'[^\']*\'|[^+`"\']+')
_QUOTED_RE = re.compile(r'`([^`]*)`|"([^"]*)"|\'([^\']*)\'')
_TEMPLATE_VAR_RE = re.compile(r'\$\{([^}]*)\}')
_HTTP_CALL_RE = re.compile(
    r'\b(?:http|httpClient|_http|client)\s*\.\s*(get|post|put|delete|patch|request)'
    r'\s*(?:<[^(;]*?>)?\s*\(',
    re.IGNORECASE,
)


_TS_COMMENT_OR_STRING = re.compile(
    r'`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|/\*.*?\*/|(?<!:)//[^\n]*',
    re.DOTALL,
)


def _strip_ts_comments(source: str) -> str:
    """Remove comments, keep strings and templates (a URL contains ``//``; a commented-out field is not a field)."""
    return _TS_COMMENT_OR_STRING.sub(
        lambda m: m.group(0) if m.group(0)[0] in "`\"'" else ("\n" * m.group(0).count("\n") or " "),
        source,
    )


def _url_path(url: str) -> str:
    """The path part of a URL or path string: ``http://h:1/app/api/`` → ``/app/api/``."""
    if "://" in url:
        rest = url.split("://", 1)[1]
        slash = rest.find("/")
        return rest[slash:] if slash != -1 else ""
    return url


def _angular_env_paths(project_root: Path) -> dict[str, str]:
    """String values in Angular environment files, as paths: ``{REST_API_URL: '/petclinic/api/'}``."""
    from codemind.router.project_files import find_project_files

    values: dict[str, str] = {}
    for env_file in find_project_files(project_root).env_files:
        try:
            content = env_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in _ENV_VALUE_RE.finditer(content):
            value = m.group(2)
            if value.startswith(("http://", "https://", "/")):
                values.setdefault(m.group(1), _url_path(value))
    return values


def _resolve_name(name: str, fields: dict[str, str], env: dict[str, str]) -> str:
    """What an identifier inside a URL expression stands for; ``{*}`` when unknown."""
    name = name.strip()
    bare = name[5:] if name.startswith("this.") else name
    if bare in fields:
        return fields[bare]
    last = name.rsplit(".", 1)[-1]
    if "." in name and last in env and "environment" in name.lower():
        return env[last]
    return "{*}"


def _eval_url_expr(expr: str, fields: dict[str, str], env: dict[str, str]) -> str | None:
    """Evaluate a TypeScript URL expression to a path pattern. None if it holds no literal text.

    A leading unknown (a base URL variable) is returned as the ``_BASE`` marker, so the caller
    can tell ``${base}api/users`` from a path whose first segment is a real variable.
    """
    pieces: list[str] = []
    for part in _EXPR_PART_RE.findall(expr):
        part = part.strip()
        if part[:1] not in "`\"'":
            part = part.strip("() \n\t")  # grouping parentheses are not names
        if not part:
            continue
        if part[0] == "`":
            pieces.append(_TEMPLATE_VAR_RE.sub(lambda m: _resolve_name(m.group(1), fields, env), part[1:-1]))
        elif part[0] in "\"'":
            pieces.append(part[1:-1])
        else:
            pieces.append(_resolve_name(part, fields, env))
    # A helper call wrapping one literal: buildApiUrl('/api/x'), getEndpointFor('api/x').
    if len(pieces) >= 2 and pieces[0] == "{*}" and re.match(r"^\s*[\w.]+\s*\(\s*[`\"']", expr):
        pieces = pieces[1:]
        if pieces and pieces[-1] == "{*}":
            pieces = pieces[:-1]
        return "".join(pieces) if pieces else None
    text = "".join(pieces)
    if not re.search(r"[A-Za-z]", text.replace("{*}", "")):
        return None
    if text.startswith("{*}"):
        text = _BASE + text[3:]
    return text


def _extract_url_fields(
    source: str, env: dict[str, str], imported: dict[str, str] | None = None,
) -> dict[str, str]:
    """Fields and constants whose value is a URL expression: ``{entityUrl: '/petclinic/api/owners'}``.

    *imported* holds one-word constants defined in files this one imports.
    """
    fields: dict[str, str] = dict(imported or {})
    # Plain one-word constants, e.g. ``const URL_ITEMS = 'persons'``: usable as a path segment.
    for m in _WORD_CONST_RE.finditer(source):
        fields[m.group(1)] = m.group(2)
    for _ in range(2):  # a second pass resolves fields built from other fields
        for m in _FIELD_DECL_RE.finditer(source):
            value = _eval_url_expr(m.group(2), fields, env)
            if value and ("/" in value or value.startswith(_BASE)):
                fields[m.group(1)] = value
        # Getters used like fields: get usersPath() { return this.base + '/users'; }
        for m in _GETTER_RE.finditer(source):
            value = _eval_url_expr(m.group(2), fields, env)
            if value and ("/" in value or value.startswith(_BASE)):
                fields[m.group(1)] = value
    return fields


def _first_argument(source: str, start: int) -> str:
    """The text of the first call argument, starting just after the opening parenthesis."""
    depth = 0
    quote = ""
    for i in range(start, min(len(source), start + 600)):
        ch = source[i]
        if quote:
            if ch == quote and source[i - 1] != "\\":
                quote = ""
            continue
        if ch in "`\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return source[start:i]
            depth -= 1
        elif ch == "," and depth == 0:
            return source[start:i]
    return ""


def _finish_path(value: str) -> str | None:
    """Turn an evaluated expression into a stored path, or None if it says nothing useful."""
    value = value.strip()
    value = _url_path(value.replace(_BASE, "{*}", 1) if value.startswith(_BASE) else value)
    value = value.replace(_BASE, "{*}")  # an unknown part anywhere else is just unknown
    if value.startswith("{*}") and not value.startswith("{*}/"):
        value = "/" + value[3:]          # ${base}api/users → /api/users
    if not value.startswith(("/", "{*}/")):
        value = "/" + value
    path = _normalise_path(value)
    segments = [s for s in path.split("/") if s]
    if any("{*}" in s and s != "{*}" for s in segments) or any(" " in s for s in segments):
        return None  # text glued to a variable ("stop{*}"): the URL was not really read
    literal = [s for s in segments if s != "{*}"]
    return path if literal else None


def _local_value(source: str, name: str, before: int, fields: dict[str, str],
                 env: dict[str, str]) -> str | None:
    """The value of local variable *name* from its nearest declaration above position *before*."""
    window = source[max(0, before - 2000):before]
    found = list(re.finditer(_LOCAL_DECL_RE % re.escape(name), window))
    return _eval_url_expr(found[-1].group(1), fields, env) if found else None


def http_wrapper_fields(source: str, wrapper_names: set[str]) -> list[str]:
    """Fields of this class whose type is one of the project's own HTTP wrapper services."""
    if not wrapper_names:
        return []
    names = "|".join(re.escape(n) for n in sorted(wrapper_names))
    typed = re.findall(rf'\b(\w+)\s*:\s*(?:{names})\b', source)
    injected = re.findall(rf'\b(\w+)\s*=\s*inject\(\s*(?:{names})\s*\)', source)
    return list(dict.fromkeys(typed + injected))


def _extract_angular_calls_general(
    source: str, node_id: str, env: dict[str, str], wrapper_fields: list[str] | None = None,
    imported: dict[str, str] | None = None,
) -> list[ApiCall]:
    """HTTP calls whose URL is any expression: a field, a concatenation, a template, a helper.

    *wrapper_fields* names fields holding the project's own HTTP wrapper service; calls such as
    ``this.apiRequest.get('api/orders')`` are then read like ``this.http.get``.
    """
    source = _strip_ts_comments(source)
    fields = _extract_url_fields(source, env, imported)
    call_sites = list(_HTTP_CALL_RE.finditer(source))
    if wrapper_fields:
        receivers = "|".join(re.escape(f) for f in wrapper_fields)
        call_sites += re.finditer(
            rf'\b(?:{receivers})\s*\.\s*(get|post|put|delete|patch)\s*(?:<[^(;]*?>)?\s*\(',
            source,
        )
    calls: list[ApiCall] = []
    for m in call_sites:
        argument = _first_argument(source, m.end())
        method = m.group(1).upper()
        if method == "REQUEST":
            # http.request('POST', url, ...): the method comes first, the URL second.
            verb = re.fullmatch(r"\s*[`'\"](\w+)[`'\"]\s*", argument)
            rest = source[m.end() + len(argument) + 1:]
            argument = _first_argument(source, m.end() + len(argument) + 1) if rest else ""
            method = verb.group(1).upper() if verb else "*"
        if not argument.strip():
            continue
        bare = argument.strip()
        value = None
        if re.fullmatch(r"\w+", bare):
            # A local variable: its nearest declaration above the call, not a same-named one
            # in another method.
            value = _local_value(source, bare, m.start(), fields, env)
        if value is None:
            value = _eval_url_expr(argument, fields, env)
        if value is None:
            value = fields.get(bare[5:] if bare.startswith("this.") else bare)
        if not value:
            continue
        path = _finish_path(value)
        if path:
            calls.append(ApiCall(node_id=node_id, method=method, path=path,
                                 raw=argument.strip()[:120],
                                 line=source.count("\n", 0, m.start()) + 1))
    return calls


# ── React / fetch / axios ─────────────────────────────────────────────────────

# fetch('/api/offers')
_FETCH_RE = re.compile(
    r'\bfetch\s*\(\s*[`"\'](.*?)[`"\']',
    re.MULTILINE,
)
# axios.get('/api/...'), axios.post(...), axios({ url: '/api/...' })
_AXIOS_RE = re.compile(
    r'\baxios\.(get|post|put|delete|patch)\s*\(\s*[`"\'](.*?)[`"\']'
    r'|\baxios\s*\(\s*\{[^}]*url\s*:\s*[`"\'](.*?)[`"\']',
    re.MULTILINE | re.IGNORECASE,
)
# useQuery('/api/...'), useSWR('/api/...'), useFetch('/api/...')
_QUERY_HOOK_RE = re.compile(
    r'\buse(?:Query|SWR|Fetch)\s*\(\s*[`"\'](.*?)[`"\']',
    re.MULTILINE | re.IGNORECASE,
)


def _extract_react_calls(source: str, node_id: str) -> list[ApiCall]:
    calls: list[ApiCall] = []
    for m in _FETCH_RE.finditer(source):
        raw = m.group(1)
        if _is_api_path(raw):
            calls.append(ApiCall(node_id=node_id, method="*", path=_normalise_path(raw), raw=raw))
    for m in _AXIOS_RE.finditer(source):
        if m.group(2):       # axios.get('/...')
            method = m.group(1).upper()
            raw = m.group(2)
        elif m.group(3):     # axios({ url: '/...' })
            method = "*"
            raw = m.group(3)
        else:
            continue
        if _is_api_path(raw):
            calls.append(ApiCall(node_id=node_id, method=method, path=_normalise_path(raw), raw=raw))
    for m in _QUERY_HOOK_RE.finditer(source):
        raw = m.group(1)
        if _is_api_path(raw):
            calls.append(ApiCall(node_id=node_id, method="GET", path=_normalise_path(raw), raw=raw))
    return calls


def _trim_query_suffix(path: str) -> str:
    """``/pipelines/{*}/stop{*}``: an unknown glued to the end is a query string; drop it."""
    path = path.replace(_BASE, "{*}").strip()
    head, _, last = path.rpartition("/")
    if last.endswith("{*}") and last != "{*}":
        last = last.replace("{*}", "")
        path = f"{head}/{last}" if last else (head or "/")
    return path


def _garbled(path: str) -> bool:
    """Text glued to a variable ("stop{*}") or a space: the URL was not really read."""
    return any(("{*}" in s and s != "{*}") or " " in s for s in path.split("/"))


def _has_literal_segment(path: str) -> bool:
    return any(s and s != "{*}" for s in path.split("/"))


def _is_api_path(path: str) -> bool:
    """Accept paths that look like real API endpoints (not protocol-relative)."""
    return path.startswith("/") and not path.startswith("//")


def _normalise_path(path: str) -> str:
    """Normalise an API path: lowercase, replace variables, strip query string.

    Also strips a leading ``{*}`` segment that represents a dynamic base URL
    such as ``${this.apiUrl}`` (common in Angular services), so that
    ``${this.apiUrl}/api/users`` normalises to ``/api/users`` for matching.
    """
    # gql: scheme — pass through
    if path.startswith("gql:"):
        return path.lower()
    p = path.split("?")[0].split("#")[0]   # strip query / fragment
    p = re.sub(r"\$\{[^}]+\}", "{*}", p)   # ${varName} → {*}
    p = re.sub(r"\{[^}]+\}", "{*}", p)      # {id} → {*}
    p = re.sub(r":[A-Za-z_][A-Za-z0-9_]*", "{*}", p)  # :id → {*}
    # Strip leading {*} that represents a dynamic base URL (e.g. Angular apiUrl)
    # e.g. "{*}/api/users" → "/api/users"
    if p.startswith("{*}/"):
        p = p[3:]   # Remove "{*}" prefix, keep "/" and the rest
    elif p.startswith("{*}") and len(p) > 3:
        p = "/" + p[3:]   # "{*}api/users" (base URL ends with a slash) → "/api/users"
    p = re.sub(r"/{2,}", "/", p)
    p = p.rstrip("/") or "/"
    return p.lower()


# ── GraphQL (Apollo / urql / graphql-tag) ─────────────────────────────────────

# gql`query GetCars { cars { id name } }`
_GQL_TAG_RE = re.compile(r"\bgql\s*`(.*?)`", re.DOTALL)

# Find the *first* root field inside a named or anonymous operation:
#   query GetCars { cars { ... } }
#   mutation CreateCar { createCar { ... } }
#   { cars { ... } }   (shorthand anonymous query)
_GQL_OP_FIELD_RE = re.compile(
    r"(?:query|mutation|subscription)\s*(?:\w+\s*)?(?:\([^)]*\)\s*)?\{\s*(\w+)",
    re.IGNORECASE | re.MULTILINE,
)
_GQL_SHORTHAND_RE = re.compile(r"^\s*\{\s*(\w+)", re.MULTILINE)


def _gql_root_fields(query_text: str) -> list[str]:
    """Extract root selection field names from a GraphQL document string."""
    fields = []
    for m in _GQL_OP_FIELD_RE.finditer(query_text):
        fields.append(m.group(1))
    if not fields:
        # Shorthand anonymous query: { fieldName { ... } }
        for m in _GQL_SHORTHAND_RE.finditer(query_text):
            fields.append(m.group(1))
    return fields


def _extract_graphql_calls(source: str, node_id: str) -> list[ApiCall]:
    """Detect outgoing GraphQL calls via ``gql`` tagged template literals.

    Each ``gql`` tag is parsed for its root selection field(s).  Each field
    becomes a virtual call path ``gql:/<fieldName>`` that can be matched against
    NestJS Resolver routes of the form ``gql:/<methodName>``.

    Example::

        const GET_CARS = gql`query GetCars { cars { id } }`;
        → ApiCall(method="QUERY", path="gql:/cars")
    """
    calls: list[ApiCall] = []
    seen: set[str] = set()
    for gql_m in _GQL_TAG_RE.finditer(source):
        for field in _gql_root_fields(gql_m.group(1)):
            path = _normalise_path(f"gql:/{field}")
            if path not in seen:
                seen.add(path)
                calls.append(ApiCall(
                    node_id=node_id,
                    method="QUERY",
                    path=path,
                    raw=field,
                ))
    return calls


# ── Axios instance calls ──────────────────────────────────────────────────────

# const api = axios.create({ baseURL: '/api', ... })
_AXIOS_CREATE_RE = re.compile(
    r'(?:const|let|var)\s+(\w+)\s*=\s*axios\.create\s*\(\s*\{[^}]*'
    r'baseURL\s*:\s*["\']([^"\']+)["\']',
    re.MULTILINE | re.DOTALL,
)


def _extract_axios_instance_calls(source: str, node_id: str) -> list[ApiCall]:
    """Detect HTTP calls made via a named Axios instance created with ``axios.create``.

    Example::

        const api = axios.create({ baseURL: '/api' });
        api.get('/users')   →  ApiCall(path="/api/users")
    """
    calls: list[ApiCall] = []

    # Collect all named Axios instances
    instances: dict[str, str] = {}
    for m in _AXIOS_CREATE_RE.finditer(source):
        instances[m.group(1)] = m.group(2).rstrip("/")

    for var_name, base_url in instances.items():
        pattern = re.compile(
            r"\b" + re.escape(var_name) +
            r"\.(get|post|put|delete|patch)\s*\(\s*[`\"\'](.*?)[`\"\']",
            re.MULTILINE,
        )
        for m in pattern.finditer(source):
            method = m.group(1).upper()
            raw_path = m.group(2)
            full_path = _normalise_path(base_url + "/" + raw_path.lstrip("/"))
            calls.append(ApiCall(
                node_id=node_id,
                method=method,
                path=full_path,
                raw=raw_path,
            ))
    return calls


# ── Unified extractor ─────────────────────────────────────────────────────────


def extract_api_calls_from_source(source: str, node_id: str, language: str) -> list[ApiCall]:
    """Extract outgoing HTTP and GraphQL calls from frontend source code."""
    calls: list[ApiCall] = []
    if language == "typescript":
        calls.extend(_extract_angular_calls(source, node_id))
        calls.extend(_extract_react_calls(source, node_id))
        calls.extend(_extract_graphql_calls(source, node_id))
        calls.extend(_extract_axios_instance_calls(source, node_id))
    return calls


# ── TypeScript import resolution ─────────────────────────────────────────────

_TS_IMPORT_RE = re.compile(
    r'import\s+.*?from\s+["\'](\.[^"\']+)["\']',
    re.MULTILINE,
)
_TS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx")


def _resolve_ts_import(source_file: Path, import_path: str) -> Path | None:
    """Resolve a relative TypeScript import path to an actual file on disk.

    Tries extensions and ``/index.ts`` fallbacks in order.
    """
    parent = source_file.parent
    base = (parent / import_path).resolve()
    # Try direct with extensions
    for ext in _TS_EXTENSIONS:
        candidate = Path(str(base) + ext)
        if candidate.exists():
            return candidate
    # Try as directory with index file
    for ext in _TS_EXTENSIONS:
        candidate = base / f"index{ext}"
        if candidate.exists():
            return candidate
    # Already has extension?
    if base.exists() and base.is_file():
        return base
    return None


def _read_imported_gql_calls(source: str, src_path: Path, node_id: str) -> list[ApiCall]:
    """Follow one level of relative imports to find ``gql`` tags in imported files.

    This handles the common pattern where gql query constants are defined in a
    separate ``queries.ts`` file and imported by the service/component file.
    """
    calls: list[ApiCall] = []
    for m in _TS_IMPORT_RE.finditer(source):
        imported_path = _resolve_ts_import(src_path, m.group(1))
        if imported_path is None:
            continue
        try:
            imported_source = imported_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        calls.extend(_extract_graphql_calls(imported_source, node_id))
    return calls


# ── Graph-level API call enrichment ──────────────────────────────────────────


_HTTP_VERBS = {"get", "post", "put", "delete", "patch"}


def _imported_word_constants(source: str, src_path: Path) -> dict[str, str]:
    """One-word string constants from the files *source* imports with a relative path.

    ``import { URL_ITEMS } from './item.constants'`` with ``export const URL_ITEMS = 'persons'``
    there gives ``{URL_ITEMS: 'persons'}``.
    """
    from codemind.router.project_files import parsed_once

    constants: dict[str, str] = {}
    for m in _TS_IMPORT_RE.finditer(source):
        imported_file = _resolve_ts_import(src_path, m.group(1))
        if imported_file is None:
            continue
        constants.update(parsed_once("word-constants", imported_file, _word_constants_in))
    return constants


# ── URLs handed to another component in a template ──────────────────────────
#
#   <app-search-dropdown [searchUrl]="ROUTES.CATEGORY_SEARCH"></app-search-dropdown>
#
# The component that owns this template decides which endpoint is called; the generic child
# that performs the request only sees an ``@Input()``. Static analysis of the child alone finds
# nothing, so the owner is given the call, marked as passed through its template.

_URLISH_NAME = r"\w*(?:url|uri|endpoint|api|path|href)\w*"
_TEMPLATE_BINDING_RE = re.compile(
    rf'\[({_URLISH_NAME})\]\s*=\s*"([^"]+)"|\s({_URLISH_NAME})\s*=\s*"(/[^"]*)"', re.IGNORECASE
)
_PAGE_LINK_ATTRS = {"href", "xlink:href", "routerlink", "src", "srcset", "action"}
_TEMPLATE_URL_RE = re.compile(r'templateUrl\s*:\s*[`"\']([^`"\']+)[`"\']')
_INLINE_TEMPLATE_RE = re.compile(r'\btemplate\s*:\s*`([^`]*)`', re.DOTALL)
_PATH_CONST_RE = re.compile(
    r'\b([A-Z][A-Z0-9_]*)\s*(?::\s*string)?\s*[:=]\s*[`"\']([^`"\'\n]*/[^`"\'\n]*)[`"\']'
)
_URL_INPUT_RE = re.compile(
    rf'@Input\([^)]*\)\s*(?:(?:public|protected|private|readonly)\s+)*({_URLISH_NAME})\b',
    re.IGNORECASE,
)


def _path_constants_in(path: Path) -> dict[str, str]:
    """Upper-case constants whose value looks like a path: ``{CATEGORY_SEARCH: '/category/search'}``."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return {m.group(1): m.group(2) for m in _PATH_CONST_RE.finditer(text)}


def _template_passed_urls(source: str, src_path: Path) -> list[str]:
    """Paths this component hands to child components through URL-like template inputs."""
    from codemind.router.project_files import parsed_once

    template = ""
    m = _TEMPLATE_URL_RE.search(source)
    if m:
        try:
            template = (src_path.parent / m.group(1)).read_text(encoding="utf-8", errors="replace")
        except OSError:
            template = ""
    else:
        inline = _INLINE_TEMPLATE_RE.search(source)
        template = inline.group(1) if inline else ""
    if not template:
        return []

    constants: dict[str, str] = dict(_PATH_CONST_RE.findall(source))
    for imp in _TS_IMPORT_RE.finditer(source):
        imported_file = _resolve_ts_import(src_path, imp.group(1))
        if imported_file is not None:
            constants.update(parsed_once("path-constants", imported_file, _path_constants_in))

    paths: list[str] = []
    for bound_name, expr, plain_name, literal in _TEMPLATE_BINDING_RE.findall(template):
        if (bound_name or plain_name).lower() in _PAGE_LINK_ATTRS:
            continue  # <a href="/terms">: a page link, not a request this code makes
        value: str | None = literal or None
        if bound_name:
            expr = expr.strip()
            quoted = re.fullmatch(r"'([^']*)'", expr)
            if quoted:
                value = quoted.group(1)
            else:
                value = constants.get(expr.rsplit(".", 1)[-1])
        if value and "/" in value:
            path = _finish_path(value)
            if path and path not in paths:
                paths.append(path)
    return paths


def takes_url_from_caller(source: str) -> bool:
    """True for a class that makes HTTP requests to a URL it receives through an ``@Input()``."""
    return bool(_HTTP_CALL_RE.search(source) and _URL_INPUT_RE.search(source))


def _word_constants_in(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return {m.group(1): m.group(2) for m in _WORD_CONST_RE.finditer(text)}


def _http_wrapper_services(graph: CodeGraph, project_root: Path) -> set[str]:
    """Names of the project's own HTTP wrapper services.

    A wrapper is a TypeScript service that uses ``HttpClient`` and has methods named after HTTP
    verbs taking the URL from the caller (``get(url, params)``). Other services call the wrapper,
    not ``HttpClient``, so their calls are only visible once the wrapper is known.
    """
    names: set[str] = set()
    for node in graph.nodes.values():
        if node.language != "typescript" or node.type != "service" or not node.file:
            continue
        if len(_HTTP_VERBS & {m.lower() for m in node.methods}) < 2:
            continue
        try:
            source = (project_root / node.file).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "HttpClient" in source:
            names.add(node.name)
    return names


def enrich_graph_with_api_calls(graph: CodeGraph, project_root: Path) -> int:
    """Scan frontend nodes for outgoing HTTP / GraphQL calls and store in metadata.

    REST calls (Angular/React) are extracted only from ``component`` and
    ``service`` nodes to avoid noise from backend files.

    GraphQL (``gql`` tag) calls are extracted from *all* TypeScript nodes.
    Additionally, one level of relative imports is followed so that ``gql``
    constants defined in a separate ``queries.ts`` file are attributed to the
    importing service/component node.

    Returns the number of unique call paths added.
    """
    count = 0
    # Resolve Angular environment apiUrl once for the whole project
    env_api_path = _angular_env_api_path(project_root)
    env_paths = _angular_env_paths(project_root)
    wrappers = _http_wrapper_services(graph, project_root)

    for node in graph.nodes.values():
        if not node.file or node.language != "typescript":
            continue
        src_path = project_root / node.file
        if not src_path.exists():
            continue
        try:
            source = src_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        calls: list[ApiCall] = []

        # REST + Axios: only from recognised frontend node types
        if node.type in {"component", "service"}:
            calls.extend(_extract_angular_calls(source, node.id, env_api_path))
            calls.extend(_extract_angular_calls_general(
                source, node.id, env_paths, http_wrapper_fields(source, wrappers - {node.name}),
                _imported_word_constants(source, src_path),
            ))
            calls.extend(_extract_react_calls(source, node.id))
            calls.extend(_extract_axios_instance_calls(source, node.id))

        if node.type == "component":
            via_template = _template_passed_urls(source, src_path)
            if node.metadata is None:
                node.metadata = {}
            if via_template:
                node.metadata["api_calls_via_template"] = via_template
                calls.extend(ApiCall(node_id=node.id, method="*", path=p, raw="template input")
                             for p in via_template)
            else:
                node.metadata.pop("api_calls_via_template", None)
            if takes_url_from_caller(source):
                node.metadata["http_url_from_caller"] = True
            else:
                node.metadata.pop("http_url_from_caller", None)

        # GraphQL: scan node's own source AND 1-level imported files
        calls.extend(_extract_graphql_calls(source, node.id))
        calls.extend(_read_imported_gql_calls(source, src_path, node.id))

        # A path with no literal segment ("/{*}") says nothing and would match everything.
        for c in calls:
            c.path = _trim_query_suffix(c.path)
        calls = [c for c in calls if c.path.startswith("gql:") or (
            _has_literal_segment(c.path) and not _garbled(c.path))]
        # Keep the most specific form of each call. When the base URL is known for one reading
        # ("/api/v1/auth/account/search") a reading without it ("/search") adds only a vaguer
        # duplicate that can match unrelated routes.
        full = [c.path for c in calls]
        calls = [c for c in calls if not any(
            other != c.path and other.endswith(c.path) and other[: -len(c.path)].count("/") >= 1
            for other in full
        )]

        if calls:
            if node.metadata is None:
                node.metadata = {}
            details: dict[tuple[str, str], dict] = {}
            for c in calls:
                details.setdefault((c.path, c.method), {
                    "path": c.path, "method": c.method, "line": c.line, "code": c.raw[:120],
                })
            node.metadata["call_details"] = list(details.values())
            existing = set(node.metadata.get("api_calls", []))
            new_paths = list(dict.fromkeys(c.path for c in calls if c.path not in existing))
            if new_paths:
                node.metadata["api_calls"] = list(existing) + new_paths
                count += len(new_paths)

    return count
