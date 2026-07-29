"""
MCP Database Server - Exposes database tools for AI agents via MCP protocol.
Connects to a PostgreSQL database using individual env vars for host, port,
user, password, name, and schema.
Provides: list_tables, describe_table, run_select_query.
"""

import asyncpg
import os
import re
import asyncio

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

DB_NAME = os.environ.get("DATABASE_POSTGRESQL_NAME", "")
DB_HOST = os.environ.get("DATABASE_POSTGRESQL_HOST", "")
DB_PORT = os.environ.get("DATABASE_POSTGRESQL_PORT", "")
DB_USER = os.environ.get("DATABASE_POSTGRESQL_USERNAME", "")
DB_PASS = os.environ.get("DATABASE_POSTGRESQL_PASSWORD", "")
DB_SCHEMA = os.environ.get("DATABASE_POSTGRESQL_SCHEMA", "public")

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

server = Server("mcp-db")

_pool: asyncpg.Pool | None = None


def _is_safe_identifier(name: str) -> bool:
    return bool(_IDENTIFIER_RE.match(name))


def _build_dsn() -> str:
    if DB_PASS:
        return f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    return f"postgresql://{DB_USER}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


async def _ensure_pool() -> TextContent | None:
    global _pool
    missing = []
    if not DB_NAME:
        missing.append("DATABASE_POSTGRESQL_NAME")
    if not DB_HOST:
        missing.append("DATABASE_POSTGRESQL_HOST")
    if not DB_PORT:
        missing.append("DATABASE_POSTGRESQL_PORT")
    if not DB_USER:
        missing.append("DATABASE_POSTGRESQL_USERNAME")
    if missing:
        return TextContent(
            type="text",
            text=f"Error: Missing required environment variables: {', '.join(missing)}. "
            f"The database is not available.",
        )
    if not _is_safe_identifier(DB_SCHEMA):
        return TextContent(
            type="text",
            text=f"Error: Invalid schema name '{DB_SCHEMA}'. "
            f"Schema name must contain only alphanumeric characters and underscores.",
        )
    if _pool is None:
        try:
            _pool = await asyncpg.create_pool(_build_dsn())
        except Exception as e:
            return TextContent(
                type="text",
                text=f"Error: Failed to connect to database: {str(e)}",
            )
    return None


async def _release_pool():
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="list_tables",
            description="List all tables in the database. Returns table names and row counts.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="describe_table",
            description="Get the schema of a specific table. Returns column names, types, nullable, and default values.",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "The name of the table to describe.",
                    },
                },
                "required": ["table_name"],
            },
        ),
        Tool(
            name="run_select_query",
            description="Execute a read-only SELECT query against the database. Only SELECT statements are allowed for safety.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The SELECT SQL query to execute.",
                    },
                },
                "required": ["query"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "list_tables":
        return await _list_tables()
    elif name == "describe_table":
        return await _describe_table(arguments["table_name"])
    elif name == "run_select_query":
        return await _run_select_query(arguments["query"])
    else:
        raise ValueError(f"Unknown tool: {name}")


async def _list_tables() -> list[TextContent]:
    error = await _ensure_pool()
    if error:
        return [error]

    pool = _pool
    assert pool is not None

    schema = DB_SCHEMA
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT table_name FROM information_schema.tables "
            f"WHERE table_schema = '{schema}' AND table_type = 'BASE TABLE' "
            f"ORDER BY table_name"
        )

        if not rows:
            return [TextContent(type="text", text="No tables found in the database.")]

        lines = []
        for row in rows:
            table_name = row["table_name"]
            count = await conn.fetchval(
                f'SELECT COUNT(*) FROM "{schema}"."{table_name}"'
            )
            lines.append(f"{table_name} ({count} rows)")

        return [TextContent(type="text", text="\n".join(lines))]


async def _describe_table(table_name: str) -> list[TextContent]:
    if not _is_safe_identifier(table_name):
        return [
            TextContent(
                type="text",
                text=f"Error: Invalid table name '{table_name}'. "
                f"Table name must contain only alphanumeric characters and underscores.",
            )
        ]

    error = await _ensure_pool()
    if error:
        return [error]

    pool = _pool
    assert pool is not None

    schema = DB_SCHEMA
    async with pool.acquire() as conn:
        exists = await conn.fetchval(
            f"SELECT COUNT(*) FROM information_schema.tables "
            f"WHERE table_schema = '{schema}' AND table_name = $1",
            table_name,
        )

        if not exists:
            return [
                TextContent(
                    type="text",
                    text=f"Table '{table_name}' does not exist.",
                )
            ]

        columns = await conn.fetch(
            f"""
            SELECT
                c.column_name,
                c.data_type,
                c.is_nullable,
                c.column_default,
                CASE WHEN pk.column_name IS NOT NULL THEN true ELSE false END AS is_pk
            FROM information_schema.columns c
            LEFT JOIN (
                SELECT kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                    ON tc.constraint_name = kcu.constraint_name
                    AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema = '{schema}'
                    AND tc.table_name = $1
                    AND tc.constraint_type = 'PRIMARY KEY'
            ) pk ON c.column_name = pk.column_name
            WHERE c.table_schema = '{schema}'
                AND c.table_name = $1
            ORDER BY c.ordinal_position
            """,
            table_name,
        )

        fks = await conn.fetch(
            f"""
            SELECT
                kcu.column_name,
                ccu.table_name AS foreign_table_name,
                ccu.column_name AS foreign_column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
                ON tc.constraint_name = ccu.constraint_name
                AND tc.table_schema = ccu.table_schema
            WHERE tc.table_schema = '{schema}'
                AND tc.table_name = $1
                AND tc.constraint_type = 'FOREIGN KEY'
            """,
            table_name,
        )

        indexes = await conn.fetch(
            f"SELECT indexname, indexdef FROM pg_indexes "
            f"WHERE schemaname = '{schema}' AND tablename = $1",
            table_name,
        )

        lines = [f"Table: {table_name}", "", "Columns:"]
        for col in columns:
            pk = " PRIMARY KEY" if col["is_pk"] else ""
            notnull = " NOT NULL" if col["is_nullable"] == "NO" else ""
            default = (
                f" DEFAULT {col['column_default']}" if col["column_default"] else ""
            )
            lines.append(
                f"  {col['column_name']} {col['data_type']}{pk}{notnull}{default}"
            )

        if fks:
            lines.append("")
            lines.append("Foreign Keys:")
            for fk in fks:
                lines.append(
                    f"  {fk['column_name']} -> {fk['foreign_table_name']}.{fk['foreign_column_name']}"
                )

        if indexes:
            lines.append("")
            lines.append("Indexes:")
            for idx in indexes:
                unique = "UNIQUE" in (idx["indexdef"] or "")
                lines.append(f"  {idx['indexname']} (unique: {unique})")

        return [TextContent(type="text", text="\n".join(lines))]


async def _run_select_query(query: str) -> list[TextContent]:
    stripped = query.strip().upper()
    if not stripped.startswith("SELECT"):
        return [
            TextContent(
                type="text",
                text="Error: Only SELECT queries are allowed for safety.",
            )
        ]

    error = await _ensure_pool()
    if error:
        return [error]

    pool = _pool
    assert pool is not None

    async with pool.acquire() as conn:
        try:
            rows = await conn.fetch(query)
        except Exception as e:
            return [TextContent(type="text", text=f"Error executing query: {str(e)}")]

        if not rows:
            return [TextContent(type="text", text="Query returned no rows.")]

        headers = list(rows[0].keys())
        lines = ["| " + " | ".join(headers) + " |"]
        lines.append("|" + "|".join(["---" for _ in headers]) + "|")
        for row in rows:
            values = [str(v) if v is not None else "NULL" for v in row.values()]
            lines.append("| " + " | ".join(values) + " |")

        output = "\n".join(lines)
        if len(rows) > 100:
            output += f"\n\n({len(rows)} rows returned, showing all)"

        return [TextContent(type="text", text=output)]


async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def cli():
    """Entry point for the console script."""
    asyncio.run(main())
