# MCP Servers

A collection of [Model Context Protocol (MCP)](https://modelcontextprotocol.io) servers for extending AI agent capabilities.

## Servers

### db-adapter

PostgreSQL database adapter that provides read-only database access tools for AI agents.

**Tools:** `list_tables`, `describe_table`, `run_select_query`

```json
{
  "mcpServers": {
    "db": {
      "command": "uvx",
      "args": ["db-adapter"],
      "env": {
        "DATABASE_POSTGRESQL_HOST": "localhost",
        "DATABASE_POSTGRESQL_PORT": "5432",
        "DATABASE_POSTGRESQL_USERNAME": "postgres",
        "DATABASE_POSTGRESQL_PASSWORD": "postgres",
        "DATABASE_POSTGRESQL_NAME": "mydb"
      }
    }
  }
}
```

See [servers/db-adapter/README.md](servers/db-adapter/README.md) for full documentation.

## License

MIT
