"""Apache AGE graph database client.

Adapted from ResultAI POC pattern: async context manager with connection pooling and retry logic.
"""

from __future__ import annotations

import asyncio
import json
import random
from typing import Any

import asyncpg
import structlog

from launchpad.graphdb.cypher_utils import _escape_cypher_string, validate_cypher_identifier
from launchpad.settings import get_settings

logger = structlog.get_logger()

# AGE concurrent modification detection
_AGE_CONCURRENT_ERROR = "could not serialize access"


def is_age_concurrent_modification_error(error: Exception) -> bool:
    """Check if an error is an AGE concurrent modification error."""
    return _AGE_CONCURRENT_ERROR in str(error)


class AgeClient:
    """Async client for Apache AGE graph database operations.

    Usage:
        async with AgeClient() as client:
            result = await client.execute_cypher("launchpad", "MATCH (n) RETURN n LIMIT 10")
    """

    def __init__(
        self,
        connection: asyncpg.Connection | None = None,
        pool: asyncpg.Pool | None = None,
        graph_name: str = "launchpad",
    ):
        self._connection = connection
        self._pool = pool
        self._own_connection = connection is None and pool is None
        self._own_pool = pool is None and connection is None
        self._graph_name = graph_name

    async def __aenter__(self) -> AgeClient:
        if self._own_pool and not self._pool:
            await self._ensure_pool()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._own_pool and self._pool:
            await self._pool.close()
        if self._own_connection and self._connection:
            await self._connection.close()

    async def _ensure_pool(self) -> None:
        """Lazily initialize the connection pool."""
        if self._pool is None and self._own_pool:
            settings = get_settings()
            self._pool = await asyncpg.create_pool(
                host=settings.postgres_host,
                port=settings.postgres_port,
                database=settings.postgres_db,
                user=settings.postgres_user,
                password=settings.postgres_password,
                min_size=1,
                max_size=20,
            )
            logger.info("age_pool_created", host=settings.postgres_host, port=settings.postgres_port)

    async def _acquire_connection(self) -> asyncpg.Connection:
        """Acquire a connection from the pool or return the single connection."""
        if self._pool:
            return await self._pool.acquire()
        if self._connection:
            return self._connection
        raise RuntimeError("No connection or pool available")

    async def _release_connection(self, conn: asyncpg.Connection) -> None:
        """Release a connection back to the pool."""
        if self._pool and conn != self._connection:
            await self._pool.release(conn)

    async def execute_cypher(
        self,
        cypher: str,
        params: dict[str, Any] | None = None,
        graph_name: str | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a Cypher query against the AGE graph.

        Args:
            cypher: Cypher query string.
            params: Optional query parameters.
            graph_name: Override the default graph name.

        Returns:
            List of result rows as dictionaries.
        """
        gname = graph_name or self._graph_name
        validate_cypher_identifier(gname)
        conn = await self._acquire_connection()
        try:
            # AGE requires setting the search path and loading the extension
            await conn.execute("LOAD 'age';")
            await conn.execute('SET search_path = ag_catalog, "$user", public;')

            # Build the SQL wrapper for Cypher
            sql = f"SELECT * FROM cypher('{gname}', $$ {cypher} $$) AS (result agtype);"

            rows = await conn.fetch(sql)
            results = [_parse_agtype(row["result"]) for row in rows]
            logger.debug("cypher_executed", graph=gname, rows=len(results))
            return results
        finally:
            await self._release_connection(conn)

    async def execute_cypher_with_retry(
        self,
        cypher: str,
        params: dict[str, Any] | None = None,
        max_retries: int = 3,
        base_delay: float = 0.1,
    ) -> list[dict[str, Any]]:
        """Execute Cypher with retry logic for concurrent modification errors."""
        for attempt in range(max_retries):
            try:
                return await self.execute_cypher(cypher, params)
            except Exception as e:
                if is_age_concurrent_modification_error(e) and attempt < max_retries - 1:
                    delay = base_delay * (2**attempt) + random.uniform(0, 0.1)
                    logger.warning("age_concurrent_modification_retry", delay=delay, attempt=attempt + 1)
                    await asyncio.sleep(delay)
                else:
                    raise

        raise RuntimeError("Unreachable")  # pragma: no cover

    async def create_vertex(
        self,
        label: str,
        properties: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a vertex (node) in the graph."""
        validate_cypher_identifier(label)
        props_str = _props_to_cypher(properties)
        cypher = f"CREATE (n:{label} {props_str}) RETURN n"
        results = await self.execute_cypher(cypher)
        return results[0] if results else {}

    async def upsert_vertex(
        self,
        label: str,
        match_key: str,
        match_value: Any,
        properties: dict[str, Any],
    ) -> dict[str, Any]:
        """Create or update a vertex by a match key."""
        validate_cypher_identifier(label)
        validate_cypher_identifier(match_key)
        for k in properties:
            validate_cypher_identifier(k)
        set_clauses = ", ".join(f"n.{k} = {_value_to_cypher(v)}" for k, v in properties.items())
        cypher = (
            f"MERGE (n:{label} {{{match_key}: {_value_to_cypher(match_value)}}})"
            f" ON CREATE SET {set_clauses}"
            f" ON MATCH SET {set_clauses}"
            f" RETURN n"
        )
        results = await self.execute_cypher(cypher)
        return results[0] if results else {}

    async def create_edge(
        self,
        from_label: str,
        from_key: str,
        from_value: Any,
        to_label: str,
        to_key: str,
        to_value: Any,
        edge_label: str,
        properties: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create an edge (relationship) between two vertices."""
        validate_cypher_identifier(from_label)
        validate_cypher_identifier(from_key)
        validate_cypher_identifier(to_label)
        validate_cypher_identifier(to_key)
        validate_cypher_identifier(edge_label)
        props = _props_to_cypher(properties) if properties else ""
        cypher = (
            f"MATCH (a:{from_label} {{{from_key}: {_value_to_cypher(from_value)}}})"
            f", (b:{to_label} {{{to_key}: {_value_to_cypher(to_value)}}})"
            f" CREATE (a)-[r:{edge_label} {props}]->(b)"
            f" RETURN r"
        )
        results = await self.execute_cypher(cypher)
        return results[0] if results else {}

    async def get_graph_schema(self) -> dict[str, list[str]]:
        """Discover vertex and edge labels in the graph."""
        vertex_rows = await self.execute_cypher("MATCH (n) RETURN DISTINCT label(n) AS lbl")
        edge_rows = await self.execute_cypher("MATCH ()-[r]->() RETURN DISTINCT type(r) AS lbl")
        return {
            "vertex_labels": [r.get("lbl", "") for r in vertex_rows if isinstance(r, dict)],
            "edge_labels": [r.get("lbl", "") for r in edge_rows if isinstance(r, dict)],
        }


def _value_to_cypher(value: Any) -> str:
    """Convert a Python value to Cypher literal."""
    if isinstance(value, str):
        escaped = _escape_cypher_string(value)
        return f"'{escaped}'"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    return str(value)


def _props_to_cypher(properties: dict[str, Any] | None) -> str:
    """Convert properties dict to Cypher property map."""
    if not properties:
        return ""
    pairs = []
    for k, v in properties.items():
        validate_cypher_identifier(k)
        pairs.append(f"{k}: {_value_to_cypher(v)}")
    return "{" + ", ".join(pairs) + "}"


def _parse_agtype(value: Any) -> dict[str, Any]:
    """Parse an AGE agtype result into a Python dict."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        # AGE returns results with ::vertex or ::edge suffix
        cleaned = value.split("::")[0] if "::" in value else value
        try:
            return json.loads(cleaned)
        except (json.JSONDecodeError, TypeError):
            return {"value": value}
    return {"value": value}
