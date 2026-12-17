FROM python:3.11-slim
WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir .
# stdio MCP server (Smithery wraps stdio over its gateway)
ENTRYPOINT ["python", "-m", "khacn_mcp"]
