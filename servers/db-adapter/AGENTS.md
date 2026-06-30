# MCP Database Server

MCP server that provides database access tools for AI agents.

## Tools

### `list_tables`
List all tables in the database. Returns table names and row counts.

### `describe_table`
Get the schema of a specific table. Returns column names, types, nullable, default values, foreign keys, and indexes.

Parameters:
- `table_name` (string, required): The name of the table to describe.

### `run_select_query`
Execute a read-only SELECT query against the database. Only SELECT statements are allowed for safety.

Parameters:
- `query` (string, required): The SELECT SQL query to execute.

## Usage Guidelines

When working with the database:
- Use `list_tables` first to discover available tables
- Use `describe_table` to understand a table's schema before querying it
- Use `run_select_query` to execute SELECT queries only (INSERT/UPDATE/DELETE are blocked for safety)
- Limit results with `LIMIT` clause when exploring large tables
- Query results are returned as markdown tables

## Configuration

The database connection is configured via these environment variables:

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_POSTGRESQL_HOST` | Yes | — | PostgreSQL host address |
| `DATABASE_POSTGRESQL_PORT` | Yes | — | PostgreSQL port |
| `DATABASE_POSTGRESQL_USERNAME` | Yes | — | Database user |
| `DATABASE_POSTGRESQL_PASSWORD` | No | — | Database password |
| `DATABASE_POSTGRESQL_NAME` | Yes | — | Database name |
| `DATABASE_POSTGRESQL_SCHEMA` | No | `public` | Schema to use for table discovery |

If any required variable is missing, all tool calls will return an error indicating the database is not available.
