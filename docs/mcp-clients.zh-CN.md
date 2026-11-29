# MCP 客户端接入

IssueDeck 内置一个本地 stdio MCP server，方便 coding agent 直接操作事项。
这个 MCP 进程只是 IssueDeck REST API 的客户端：它读取 `ISSUEDECK_BASE_URL`
和 `ISSUEDECK_TOKEN`，通过 HTTP 调用正在运行的 IssueDeck server，不会直接打开
SQLite。

## 先启动 IssueDeck

本地体验可以直接启动 demo：

```bash
uv run issuedeck demo
```

这个命令会把 REST API 跑在 `http://127.0.0.1:8765`，如果它新建了
`server.toml`，默认本地 token 是 `issuedeck-local-token`。

已有服务请使用真实的 dashboard/API token。服务端读取 `ISSUEDECK_API_TOKEN`；
MCP 进程读取 `ISSUEDECK_TOKEN`。本地场景里它们通常是同一个值，但两个变量名
刻意分开，因为服务端和客户端是两个不同进程。

生产环境建议给 MCP 客户端单独配置 `scopes = ["agent"]` 的 IssueDeck token。
它可以读写 REST API，但不能登录 Dashboard。

## 通用 stdio 配置

多数 MCP 客户端都接受 `mcpServers` JSON 配置。建议使用 IssueDeck 仓库的绝对
路径，这样客户端从任何工作目录启动都不会找错项目。

```json
{
  "mcpServers": {
    "issuedeck": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/IssueDeck",
        "run",
        "python",
        "-m",
        "issuedeck.mcp"
      ],
      "env": {
        "ISSUEDECK_BASE_URL": "http://127.0.0.1:8765",
        "ISSUEDECK_TOKEN": "replace-with-your-server-token"
      }
    }
  }
}
```

如果客户端找不到 `uv`，把 `"uv"` 换成可执行文件绝对路径。macOS/Linux 可用
`which uv`，Windows 可用 `where uv`。Windows 的 JSON 路径可以使用正斜杠，
也可以使用转义后的反斜杠。

## Claude Desktop

打开 Claude Desktop 设置，在 developer 区域编辑 MCP config，把 IssueDeck
加入 `mcpServers`。

```json
{
  "mcpServers": {
    "issuedeck": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/IssueDeck",
        "run",
        "python",
        "-m",
        "issuedeck.mcp"
      ],
      "env": {
        "ISSUEDECK_BASE_URL": "http://127.0.0.1:8765",
        "ISSUEDECK_TOKEN": "replace-with-your-server-token"
      }
    }
  }
}
```

保存后重启 Claude Desktop。使用工具时，IssueDeck 的 REST server 需要保持运行。

## Claude Code

Claude Code 可以直接从 JSON 添加 stdio server：

```bash
claude mcp add-json issuedeck '{"type":"stdio","command":"uv","args":["--directory","/absolute/path/to/IssueDeck","run","python","-m","issuedeck.mcp"],"env":{"ISSUEDECK_BASE_URL":"http://127.0.0.1:8765","ISSUEDECK_TOKEN":"replace-with-your-server-token"}}'
claude mcp get issuedeck
```

如果希望在所有项目里都可用，可以加 `--scope user`。

## Codex

Codex（命令行客户端和 IDE 扩展共用同一份配置）自己把 MCP 服务器作为本地程序启动。它是 **stdio**
服务器：不要给 Codex 写 `url`；MyIssueDeck 没有用于 MCP 的网址，`url` 条目会以令人困惑的 401 或
403 错误失败。

1. 启动 IssueDeck 并记下它的地址，例如 `http://127.0.0.1:8765`。
2. 创建一个 `agent` 权限的访问令牌（仪表盘“设置”）。不需要 `admin`。
3. 把它放进环境变量 `ISSUEDECK_TOKEN`。Windows（PowerShell）：`setx ISSUEDECK_TOKEN "<您的令牌>"`；
   macOS/Linux：在 shell 配置文件中加入 `export ISSUEDECK_TOKEN="<您的令牌>"`。只有之后启动的
   程序才能看到它：请完全退出 Codex 并打开新终端。
4. 把服务器添加到 Codex 主目录中的 `config.toml`（`~/.codex`，在 Windows 上是
   `C:\Users\<您>\.codex\config.toml`），或受信任项目中的 `.codex/config.toml`：

   ```toml
   [mcp_servers.issuedeck]
   command = 'C:\Utility\MyIssueDeck\.venv\Scripts\python.exe'   # 您的安装目录里的 Python
   args = ["-m", "issuedeck.mcp"]
   env_vars = ["ISSUEDECK_TOKEN"]            # 从您的环境传递，不保存在这里

   [mcp_servers.issuedeck.env]
   ISSUEDECK_BASE_URL = "http://127.0.0.1:8765"
   ```

   从源码目录运行时，用 `command = "uv"` 和
   `args = ["--directory", "/absolute/path/to/IssueDeck", "run", "python", "-m", "issuedeck.mcp"]`。
   `codex mcp add issuedeck --env ISSUEDECK_BASE_URL=http://127.0.0.1:8765 -- <命令和参数>`
   会写入同样的条目。
5. 开始新的 Codex 会话，并用 `codex mcp list` 或 `/mcp` 检查。工具在会话开始时加载；在 IDE
   扩展中，保存后请重启扩展。
6. 把示例提示词（[`agent-prompts/codex-prompt.md`](agent-prompts/codex-prompt.md)）放入项目的
   `AGENTS.md` 并填入项目键。提示词中的服务器名称必须与 `[mcp_servers.<名称>]` 一致。

| 您看到的现象 | 通常的原因 |
| --- | --- |
| 缺少工具，但 `codex mcp list` 显示服务器 | 会话是在配置或变量设置之前开始的：请开始新会话。 |
| `failed (0 tools)` 或 `Auth: Unsupported` | 用了 `url` 条目而不是 `command`，或程序无法启动（检查路径）。 |
| 401 | 启动 Codex 的环境中没有设置 `ISSUEDECK_TOKEN`，或令牌错误。 |
| 403 | 令牌没有 `agent` 权限。 |
| 404 | 项目键错误，或 `AGENTS.md` 中仍是 `<project-key>`。 |

Codex 在调用工具前可能会请求批准，相关设置（`default_tools_approval_mode`、
`tools.<工具>.approval_mode`）见其文档。Codex 从 `AGENTS.md` 读取长期指令（`~/.codex/AGENTS.md`
适用于所有项目；在项目中从项目根目录到当前文件夹，每个文件夹一个文件，越近的越靠后；默认总大小
32 KiB）。这些步骤依据 2026-11-27 核对的 Codex 文档；请对照您所用 Codex 版本的文档核实这些键
（`env_vars`、超时和批准设置）。

## Cursor

项目级工具创建 `.cursor/mcp.json`。全局工具创建 `~/.cursor/mcp.json`。

```json
{
  "mcpServers": {
    "issuedeck": {
      "type": "stdio",
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/IssueDeck",
        "run",
        "python",
        "-m",
        "issuedeck.mcp"
      ],
      "env": {
        "ISSUEDECK_BASE_URL": "http://127.0.0.1:8765",
        "ISSUEDECK_TOKEN": "replace-with-your-server-token"
      }
    }
  }
}
```

Cursor CLI 可以这样验证：

```bash
cursor-agent mcp list
cursor-agent mcp list-tools issuedeck
```

在 Cursor 编辑器里，可以打开 Tools & MCP 设置，确认 IssueDeck 显示为可用的
stdio server。

## Agent 工作会话

当 agent 开始处理一个实质性 item 时，可以让它先调用 `start_work_session`，
过程中用 `update_work_session` 追加进展，最后用 `finish_work_session` 收尾。
Dashboard 会在项目总览展示活跃会话，也会在 item 详情页展示会话历史。

## 教智能体如何工作

连接客户端只是给了它工具。要让它按这个跟踪器期望的方式工作（先查找再创建、每个新条目都有
预估、每个阶段都有工作会话、如实记录、未经要求不提交也不删除），请给它一个示例提示词：

- [`docs/agent-prompts/claude-prompt.md`](agent-prompts/claude-prompt.md)：用于 Claude Code 和
  Claude Desktop（放入 `CLAUDE.md`，或在对话开始时粘贴）；
- [`docs/agent-prompts/codex-prompt.md`](agent-prompts/codex-prompt.md)：用于 Codex（放入
  `AGENTS.md`）。

两者也在内置帮助中（仪表盘的 Help 按钮：*在 Claude 中使用 MyIssueDeck* 和 *在 Codex 中使用
MyIssueDeck*），并附有工具列表和工作方式。

## 冒烟测试提示词

客户端能看到工具后，可以问：

```text
Use IssueDeck to list projects, then list the latest items in the example project.
```

demo server 的项目 key 是 `example`。真实项目请使用 `projects/<key>.toml`
里的 key。

## 排障

- `ISSUEDECK_TOKEN` 必须和服务端 token 一致。demo 流程默认是
  `issuedeck-local-token`。
- REST server 需要保持运行。MCP 会启动 stdio helper 进程，但不会自动启动
  IssueDeck web server。
- 如果客户端找不到 `uv`，请使用 `uv` 可执行文件的绝对路径。
- 如果工具能连接但返回鉴权错误，检查服务端 token 是否和 MCP 配置里的
  `ISSUEDECK_TOKEN` 一致。
- 如果工具能连接但返回项目错误，检查 server 的 `projects_dir` 中是否存在该
  project key。

## 参考

- [Model Context Protocol server guide](https://modelcontextprotocol.io/docs/develop/build-server)
- [Claude Code MCP guide](https://code.claude.com/docs/en/mcp)
- [Cursor MCP guide](https://docs.cursor.com/context/model-context-protocol)
- [Cursor CLI MCP guide](https://docs.cursor.com/cli/mcp)
