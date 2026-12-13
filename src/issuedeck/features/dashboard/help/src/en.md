MyIssueDeck is a local issue tracker for people and AI coding agents. This page explains the dashboard. Use the contents to jump to a topic; the search of your browser (Ctrl+F) finds words on this page.

## Getting started {#start}

- **Sign in** with an access token on the login page. Tokens are created on the Settings page (see [Settings](#settings)).
- The **left panel** has the views of the current project (Overview, Kanban, List, Search), the *New item* button, Settings, the list of projects and, at the very bottom, this Help.
- The **top bar** has the search box (press `/`), a connection indicator for live updates, the **language** list and the Settings link.
- The default language and the light or dark theme are set on the Settings page; each person can change the language at any time with the language list.

## Projects {#projects}

- A project is a separate tracker with its own kinds, statuses, branches and extra fields. Switch projects in the *Projects* list at the bottom of the left panel.
- **New project** creates a project from a template (basic, agent workflow, software team). A project can also be created from a snapshot (see [Importing and exporting](#import-export)).
- **Export snapshot** on the Overview downloads the whole project as a ZIP. **Delete project** asks you to type the project key; a backup snapshot is saved first, and deleting is refused while an agent work session is active.

## Items, kinds and statuses {#items}

- An item has an identifier such as `FEAT-0001`, a kind (feature, bug, task, issue, ... as the project defines them), a status, a title, content written in **Markdown**, tags, extra fields, links, relationships and an activity timeline.
- Create an item with *New item* (shortcut `n`). The form shows a preview of the Markdown. Open an item to edit it, comment on it, and see its work sessions.
- **Statuses** move an item from idea to finished (for example Proposed, In Progress, Blocked, Ready to Ship, Done). A status that requires shipping, usually *Done*, is reached by **shipping** the item: a branch and a version (for example a commit) are recorded. Agents do this through the API or MCP (`ship_item`).
- **Time:** *Estimated time* and *Time spent* are in hours and are summed on the Overview.
- **Relationships** link items: *blocks* / *blocked by*, and *related to*.
- A deleted item is only hidden and can be restored.

## Kanban board {#board}

- Each column is a status. **Drag a card** to another column to change its status. A message confirms the change; if it is refused, the card goes back.
- The board follows changes made by other people and by AI agents without a reload. A card you are dragging is never replaced.
- The optional *Active agent sessions* widget above the board is switched on in Settings.

## List, search and filters {#list-search}

- The **List** shows items in a table. Press `f` for the filters (status, kind, tag, extra fields). Filters can be saved per project.
- **Search** finds words in titles and contents. Press `/` to jump to the search box.
- **Advanced search** (button on the Search page) builds a search from blocks: words or a regular expression, kinds and statuses, joined by AND or OR, with groups. AND binds tighter than OR; use a group to change that. Words match by stem (`import` finds `importing`), and all words must occur. A *Document* block finds items that have a linked document that matches (words as written, no stemming; optionally only some kinds of document). A regular expression that takes too long is stopped and the page says the result is incomplete. The search is in the address, so you can bookmark it. The latest search is kept for each project and comes back when you open the Search page; in the dialog you can also save a search under a name, run, rename and delete saved searches. Saved searches are part of the project's snapshot and GitHub export.
- **Documents** keeps Markdown documents: prompts, descriptions, requests, reports and guides (user guides, usage descriptions, MCP service descriptions). Each has a priority from 1 to 10000, 30 for a new guide and 100 for any other, which you can change when you edit it. The list shows the lower numbers first; clear *Order by priority* to list by document ID.
- Select several items in the list to change their status, tags or branches, or to delete or restore them in one step.

## Overview, time and charts {#overview}

- The Overview shows counters per status, the total estimated and spent time, a status chart, a chart that compares estimated and spent time, recent items and, if enabled, the active agent sessions.

## AI agents, work sessions and live updates {#agents}

- An agent starts a **work session** on an item with a goal, adds progress notes and finishes it with a summary. Sessions are shown on the Overview, on the item and in the board widget.
- **Live updates:** open pages follow changes made elsewhere. The indicator in the top bar shows whether the page is up to date. A form you are editing is never overwritten; a notice offers the change instead. The behaviour is set in Settings. More in [Live updates](#live-updates).

## Live updates {#live-updates}

Open pages follow changes made by agents, the API, imports or another browser tab, without a reload.

- **How it works:** the page keeps a connection to the server. When something changes, the server says so and the page refreshes the changed part; changed entries are highlighted for a few seconds. If the connection is not possible or drops, the page refreshes itself at a fixed interval instead and the browser reconnects by itself.
- **The indicator** in the top bar shows *Connecting...*, *Live* or *Offline: refreshing periodically*. Point at it for the text.
- **Editing is safe:** a form you are editing is never overwritten. By default a notice offers the change; you can ask for the change to be applied after you have saved instead.

Where to set it: **Settings**, section **Live updates**. **Reset these settings to the defaults** puts everything back as in the table.

| Setting | Values | Default | What it does |
| --- | --- | --- | --- |
| Follow changes live | on / off | on | The main switch. Off: no page follows changes; reload to see them. |
| Views that follow live updates | Kanban board, List, Overview, Item page (each on / off) | all on | Only the views that are on refresh by themselves. |
| Events followed | Item changes, Work sessions, Activity entries (each on / off) | all on | Only these kinds of change cause a refresh. |
| Fallback refresh interval | 5 to 300 seconds | 30 | How often a page refreshes when the live connection is not available. |
| Highlight changed entries for | 0 to 30 seconds (0 = no highlight) | 3 | How long a changed entry stays marked. |
| When the view being edited changes | Show a notice / Apply after saving | Show a notice | *Show a notice*: a message offers the change and your text stays as it is. *Apply after saving*: the change is applied once you have saved. |
| Show the connection indicator | on / off | on | Shows or hides the indicator in the top bar. |

Example: on a slow network, raise the fallback interval to 120 seconds; to watch an agent work on the board only, switch off every view except *Kanban board*.

## Settings {#settings}

- **Appearance:** colours for the light and the dark theme, with a reset to the default colours.
- **Display** and **Tracking defaults:** the default language and theme, and the default estimated time of new items.
- **Agent sessions widget** and **Live updates:** what is shown and how pages follow changes.
- **Navigation:** which import tools (*Import GitHub*, *Import History*, *Import Files*) appear in the left panel. They are off by default; the pages stay reachable by their address.
- **GitHub exports:** the repository, branch, folder and the name of the environment variable that holds the token (see [Importing and exporting](#import-export)).
- **Project:** name and description of a project.
- **Access tokens:** create, rename, change the scopes (`read`, `agent`, `admin`), regenerate and delete tokens; the tokens of the server configuration can be shown and regenerated too. After a token is regenerated, update every client that uses it.
- **Audit log:** every change of the settings, without any secret value.

## Importing and exporting {#import-export}

- **Import Files** reads CSV, JSON and Markdown task lists. **Import GitHub** imports the issues of a GitHub repository. **Import History** lists earlier imports. These three entries are shown in the left panel when they are switched on in Settings.
- **Snapshots:** *Export snapshot* writes a ZIP. *Import snapshot* creates a project from a snapshot or updates one, after an exact preview; for items present in both you choose to keep the project's version, take the snapshot's when it is newer, or always take the snapshot's. Nothing is ever deleted from the project.
- **GitHub repository:** the *GitHub* page exports a project to a repository as plain files, one commit per export, and imports a project from it again. Create a private repository first and put a token with read and write access to its contents into the environment variable named in Settings (default `GITHUB_PAT`). The page shows each step while it works and does not reload. The list of projects in the repository is already there when you open the import part: the server keeps it up to date in the background (every 60 minutes by default, set in Settings; it only reads the files again when the repository has changed), and *Refresh the list now* reads it at once. In the same way the export part already shows what an export would change for the selected project and keeps that check fresh (only the check, never an export; *Check again now* repeats it at once).
- The same functions exist on the command line: `issuedeck export-audit-bundle`, `import-audit-bundle`, `github-test`, `github-list`, `github-export`, `github-import`.

## Updating MyIssueDeck {#updating}

An **installed copy** (a folder made by the installer, with `install.json`) can look for a newer release and install it from the dashboard. It **never updates by itself**. A development instance, a Docker or a pip install is never offered an update.

- **Looking:** at start and then every few hours (and when you press **Check now** in Settings > Updates) the server reads the latest release of the repository from GitHub. Read only. Offline is not an error: the result is shown in Settings.
- **The version box** at the top of the left panel shows the version; point at it to see when the last check was made and what it found.
- **A newer release** is offered when its installer files are attached to the release. Administrators then see a banner with **Update** (and **Release notes**, and **Dismiss** for that version).
- **Update now:** after you confirm, the installer is downloaded while the old version keeps running, its SHA-256 checksum is checked, a backup of the data and configuration is made, and the new version is installed and started. If anything fails, the old version is restored. Going back to an older version is a manual step; the backups are listed in Settings.

Where to set it: **Settings**, section **Updates**.

| Setting | Values | Default | What it does |
| --- | --- | --- | --- |
| Repository | `owner/name` | `EmbedFan/MyIssueDeck` | Where releases are read from. |
| Check automatically | on / off | on | Off: it only checks when you press **Check now**. |
| Hours between checks | 1 to 168 | 24 | How often the automatic check runs. |
| Token variable | name of an environment variable, or empty | empty | Only needed to read the releases of a private repository. The token itself is never shown or stored here. |
| Libraries of the installer | Download only when the installer lacks them / Always download / Never download | Download only when the installer lacks them | Whether the installer fetches the libraries from the package index. Needed for a Python that the installer bundle does not cover. |
| Installer environment | lines `NAME=value` | empty | Variables passed to the installer, for example where Windows application control blocks a native library. Only `PIP_*`, `UV_*`, `DISABLE_SQLALCHEMY_CEXT*`, proxy and certificate variables are allowed. |

## Keyboard shortcuts {#shortcuts}

Shortcuts work when the focus is not in a text field. **F1** works everywhere.

| Shortcut | Action |
| --- | --- |
| `F1` | Open this help in its own tab (a second press uses the same tab); the browser's own help does not open |
| `/` | Focus the search |
| `n` | New item in the current project |
| `f` | Show or hide the filters on the list |
| `j` / `k` | Next / previous item |
| `g` then `h` | Go to the overview |
| `g` then `l` | Go to the list |
| `g` then `k` | Go to the Kanban board |
| `g` then `s` | Go to the search page |

## Connecting an AI agent {#mcp}

- An AI agent works with MyIssueDeck through the **MCP server**: `python -m issuedeck.mcp` with the environment variables `ISSUEDECK_BASE_URL` (for example `http://127.0.0.1:8766`) and `ISSUEDECK_TOKEN` (a token with the `agent` scope).
- Register it in your agent's configuration (for example `.mcp.json`) as a stdio server named `issuedeck`, restart the agent, and check that the tools appear.
- A good routine: look up the project, create or find the item, start a work session, record progress and time spent, and ship the item when it is done.
- The server must be running. The `docs` folder (MCP Client Setup, Agent Work Sessions) has the details.
- Step-by-step guides, each with a prompt that teaches the agent how to work with this tracker: [Claude](#claude) and [Codex](#codex).

## Using MyIssueDeck with Claude {#claude}

Claude Code (the command line and the editor extensions) and Claude Desktop can work with this tracker through the MCP server. This section shows how to connect them, which tools they get, how Claude should work, and a prompt that teaches Claude the working method.

### Connect Claude {#claude-connect}

- Before you start: the server is running, and you have a token with the `agent` scope (Settings). With that scope Claude can read and write items but cannot sign in to the dashboard. You also need the command that runs the MCP server: for the installed copy `<install folder>\.venv\Scripts\python.exe -m issuedeck.mcp`, for a source checkout `uv --directory <folder> run python -m issuedeck.mcp`.
- Claude Code: in your project folder run `claude mcp add --env ISSUEDECK_BASE_URL=http://127.0.0.1:8765 --env ISSUEDECK_TOKEN=<your-token> --transport stdio issuedeck -- <the command above>`. Keep `--transport stdio` between the last `--env` and the name, otherwise the name is read as a variable. `--scope project` writes the server to `.mcp.json`, a file that is shared through version control: do not write the token there, write `"ISSUEDECK_TOKEN": "${ISSUEDECK_TOKEN}"` and set that variable in your environment. `--scope user` makes the server available in all your projects.
- Check it: `claude mcp list` shows `Connected` for a working server, and `/mcp` inside Claude Code shows the same. A server from `.mcp.json` first waits for your approval: run `claude` in the folder and approve it. If the tools do not appear, start a new Claude Code session.
- Claude Desktop: open Settings, Developer, Edit Config. The file is `claude_desktop_config.json` (Windows: `%APPDATA%\Claude`, macOS: `~/Library/Application Support/Claude`, Linux: `~/.config/Claude`). Add the server under `mcpServers` with `command`, `args` and `env`, save, then quit Claude Desktop completely and start it again. An example is in `docs/mcp-clients.md`.
- Where the teaching prompt goes: Claude Code reads `CLAUDE.md` in the project folder at the start of every session (`~/.claude/CLAUDE.md` applies to all projects, `CLAUDE.local.md` only to you). Keep it short, about 200 lines at most. Claude Desktop has no such file: paste the prompt at the start of a conversation.
- These steps follow the documentation of the tools, checked on 2026-11-27. Tools change: if a command is refused, look at the tool's own documentation.

### What Claude can do {#claude-tools}

Claude gets 32 tools from the MCP server:

| Group | Tools |
|---|---|
| Projects | `list_projects`, `get_project_config` |
| Items | `create_item`, `get_item`, `update_item`, `bulk_update_items`, `delete_item`, `list_items`, `search_items`, `append_item_event`, `ship_item` |
| Relationships | `add_relationship`, `remove_relationship` |
| Work sessions | `start_work_session`, `update_work_session`, `finish_work_session`, `get_work_session`, `list_work_sessions` |
| Images (SVG) | `upload_image`, `upload_image_data`, `list_images`, `get_image`, `delete_image` |
| Documents (Markdown) | `create_document`, `get_document`, `list_documents`, `update_document`, `delete_document`, `list_document_revisions`, `link_document`, `unlink_document`, `list_item_documents` |

### How Claude should work {#claude-method}

Claude should follow the life cycle of an item, so that the board and the item page always show the true state:

1. Start: `start_work_session` with a goal, then set the item to `in_progress`.
2. During: `update_work_session` for each step that matters. If it has to wait for you, set the item to `blocked` and write why.
3. End of every phase: `finish_work_session` with a summary, then update the item with the total `time_spent` and a progress note at the end of its text.
4. End of the last phase: set the item to `ready_to_ship`.
5. After the change is committed and released: `ship_item`; the item becomes `done`.

Also: look before creating an item, set `estimated_time` on every new item, link the items you mention as related, and never leave a work session active (an unfinished session keeps showing in the board widget).

### Example prompt for Claude {#claude-prompt}

Copy this text into the `CLAUDE.md` of your project (or paste it at the start of a conversation) and replace `<project-key>` with the key of your project. It works in any language you talk to Claude in. The same text is in `docs/agent-prompts/claude-prompt.md`.

```text
# MyIssueDeck: how you track work in this project

The issue tracker of this project is MyIssueDeck. You reach it through the MCP server "issuedeck".
My project key is <project-key>.

## First steps
1. Call list_projects, then get_project_config for <project-key>. Use only the kinds, statuses and tags it lists.
2. If the issuedeck tools are missing, or a call fails with 401 (token) or 404 (project key), or my project key above is still the text <project-key>, stop and tell me. Do not work around it.
3. The life cycle below names the statuses proposed, in_progress, blocked, ready_to_ship and done. If the project has no status with one of these names, use the closest one it lists and tell me which.

## Finding and creating items
- Look before you create: search_items and list_items (filters: kind, status, tag). Do not create duplicates.
- create_item: pick a kind from the project config, write a short title, put the requirement in the body, and always set the custom field estimated_time (hours).
- When I mention another item, link it with add_relationship (related_to).
- Never rewrite text I wrote. Add to it with append_body in update_item.

## The life cycle of an item you work on
The status changes at the moment the event happens, never afterwards.
1. Start (of the item and of every phase): start_work_session (goal = what this phase does), then update_item with status in_progress.
2. During: update_work_session for decisions, defects found and test results. If you must wait for me: update_item with status blocked and append why to the body; set in_progress again when it is solved.
3. End of every phase: finish_work_session with a summary (what was done, the tests, what you did not verify); then update_item with the custom field time_spent (total hours so far) and a progress note appended to the body. Never leave a session active when you stop.
4. End of the last phase: update_item with status ready_to_ship and a note of what is left to check.
5. After the change is committed and released: ship_item (branch, version, commit ids). The status becomes done.

## Documents and images
- Prompts, requests and reports are kept as documents: create_document, get_document, list_documents, update_document, delete_document, list_document_revisions.
- Link every document you create to the item it belongs to: give local_id to create_document, or use link_document. list_item_documents shows the links of an item, unlink_document removes one.
- To change a document: get_document first, then update_document with the revision you read. On a conflict, read it again and merge; never overwrite another person's change. To add a line, use update_document with append_body.
- SVG diagrams are kept with upload_image, list_images, get_image and delete_image. Show an image in an item text with ![name](image:IMG-0001).

## Never, unless I ask you
- Commit, tag, push, or change configuration, tokens or other projects' items.
- Delete items, documents or images.
- Put a token or any other secret into an item, a document or a message.
```

### If it does not work {#claude-problems}

- The tools are missing: `claude mcp list` must show `issuedeck` as connected. Check the path of the command, that the server is running, and start a new Claude Code session (Claude Desktop: quit it completely and start it again).
- A call fails with 401: the token is wrong or has no `agent` scope. With 404 the project key is wrong.
- A document change fails with a conflict: someone changed it meanwhile; read it again and merge.

## Using MyIssueDeck with Codex {#codex}

Codex (the command line client and its IDE extension) can work with this tracker through the same MCP server. Codex starts that server itself, as a small program on your computer, and the server talks to the running MyIssueDeck. Codex reads how to start it from its configuration file, and it reads its standing instructions from `AGENTS.md`.

### Connect Codex {#codex-connect}

Do these steps in this order.

1. **Start MyIssueDeck** and note its address, for example `http://127.0.0.1:8765`. The MCP server only talks to a server that is running.
2. **Get a token.** Open Settings, create an access token with the `agent` scope and copy it. With that scope Codex can read and write items but cannot sign in to the dashboard; `admin` is not needed.
3. **Put the token in an environment variable** named `ISSUEDECK_TOKEN`, so that it does not have to be written in a file. On Windows, in PowerShell: `setx ISSUEDECK_TOKEN "<your-token>"`. On macOS or Linux, add `export ISSUEDECK_TOKEN="<your-token>"` to your shell profile. A variable is only seen by programs that start afterwards: quit Codex completely, and open a new terminal, before you start it again.
4. **Add the server to the Codex configuration file.** The file is `config.toml` in the Codex home folder: `~/.codex/config.toml`, on Windows `C:\Users\<you>\.codex\config.toml`. Add this (change the path of `command` to your installation; for a source checkout see below):

   ```toml
   [mcp_servers.issuedeck]
   # The program that runs the MCP server: the Python of the MyIssueDeck installation.
   # Windows: <install folder>\.venv\Scripts\python.exe   macOS/Linux: <install folder>/.venv/bin/python
   command = 'C:\Utility\MyIssueDeck\.venv\Scripts\python.exe'
   args = ["-m", "issuedeck.mcp"]
   # Codex passes this variable from your environment on to the server; the value is not stored here.
   env_vars = ["ISSUEDECK_TOKEN"]

   [mcp_servers.issuedeck.env]
   # The address of the running MyIssueDeck, from step 1.
   ISSUEDECK_BASE_URL = "http://127.0.0.1:8765"
   ```

   Never write `url = "http://.../mcp"` here. MyIssueDeck has no web address for MCP: the server is a local program, so the entry needs `command` and `args`. A `url` entry fails with a confusing 401 or 403 error. From a source checkout use `command = "uv"` and `args = ["--directory", "<folder>", "run", "python", "-m", "issuedeck.mcp"]`. You can also let Codex write the entry: `codex mcp add issuedeck --env ISSUEDECK_BASE_URL=http://127.0.0.1:8765 -- <command and arguments>`.
5. **Start Codex again and check.** `codex mcp list` must show `issuedeck`, and `/mcp` in the terminal interface lists its tools. In the IDE extension, restart the extension after you save the file. Tools are loaded when a session starts, so a session that was already open does not get them: start a new one.
6. **Teach Codex how to work.** Copy the prompt below into the `AGENTS.md` of your project, and fill in the project key. The name in the prompt (`issuedeck`) must be the name in `[mcp_servers.issuedeck]`; if you chose another name, change it in both places.

Good to know:

- Codex may ask for approval before it calls a tool. How that is set (`default_tools_approval_mode`, and `tools.<tool>.approval_mode` for one tool) is described in the Codex documentation.
- `AGENTS.md` can be in `~/.codex` (for all projects) or in a project; in a project Codex reads the files from the project root down to the current folder, one per folder, the closer ones later. The total size is limited, 32 KiB by default.
- A trusted project can have its own `.codex/config.toml`.
- These steps follow the documentation of Codex, checked on 2026-11-27. If a command or a key is refused, look at the documentation of your Codex version.

### What Codex can do {#codex-tools}

Codex gets the same 32 tools as Claude: see [What Claude can do](#claude-tools). It follows the same working method.

### Example prompt for Codex {#codex-prompt}

Copy this text into the `AGENTS.md` of your project (or paste it at the start of a session) and replace `<project-key>` with the key of your project. You find the key in the address of the project in the dashboard (`/dashboard/<key>`), or in the answer of the `list_projects` tool. It works in any language you talk to Codex in. The same text is in `docs/agent-prompts/codex-prompt.md`.

```text
# MyIssueDeck: how you track work in this project

The issue tracker of this project is MyIssueDeck. You reach it through the MCP server "issuedeck".
My project key is <project-key>.

## First steps
1. Call list_projects, then get_project_config for <project-key>. Use only the kinds, statuses and tags it lists.
2. If the issuedeck tools are missing, or a call fails with 401 (token) or 404 (project key), or my project key above is still the text <project-key>, stop and tell me. Do not work around it.
3. The life cycle below names the statuses proposed, in_progress, blocked, ready_to_ship and done. If the project has no status with one of these names, use the closest one it lists and tell me which.
4. If a tool call waits for my approval, wait. If I refuse it, do not try the same call again; tell me what you needed.

## Finding and creating items
- Look before you create: search_items and list_items (filters: kind, status, tag). Do not create duplicates.
- create_item: pick a kind from the project config, write a short title, put the requirement in the body, and always set the custom field estimated_time (hours).
- When I mention another item, link it with add_relationship (related_to).
- Never rewrite text I wrote. Add to it with append_body in update_item.

## The life cycle of an item you work on
The status changes at the moment the event happens, never afterwards.
1. Start (of the item and of every phase): start_work_session (goal = what this phase does), then update_item with status in_progress.
2. During: update_work_session for decisions, defects found and test results. If you must wait for me: update_item with status blocked and append why to the body; set in_progress again when it is solved.
3. End of every phase: finish_work_session with a summary (what was done, the tests, what you did not verify); then update_item with the custom field time_spent (total hours so far) and a progress note appended to the body. Never leave a session active when you stop.
4. End of the last phase: update_item with status ready_to_ship and a note of what is left to check.
5. After the change is committed and released: ship_item (branch, version, commit ids). The status becomes done.

## Documents and images
- Prompts, requests and reports are kept as documents: create_document, get_document, list_documents, update_document, delete_document, list_document_revisions.
- Link every document you create to the item it belongs to: give local_id to create_document, or use link_document. list_item_documents shows the links of an item, unlink_document removes one.
- To change a document: get_document first, then update_document with the revision you read. On a conflict, read it again and merge; never overwrite another person's change. To add a line, use update_document with append_body.
- SVG diagrams are kept with upload_image, list_images, get_image and delete_image. Show an image in an item text with ![name](image:IMG-0001).

## Never, unless I ask you
- Commit, tag, push, or change configuration, tokens or other projects' items.
- Delete items, documents or images.
- Put a token or any other secret into an item, a document or a message.
```

### If it does not work {#codex-problems}

| What you see | Usual cause and what to do |
| --- | --- |
| The tools are missing in a session, but `codex mcp list` shows `issuedeck` | The session started before the configuration was saved, or before the token variable was set. Start a new session; quit Codex completely if you set the variable just now. |
| The status in `/mcp` shows `failed` with `0 tools`, or `Auth: Unsupported` | The entry uses `url` instead of `command`, or the program cannot start. Use the entry of step 4 and check the path of `command`. |
| A call fails with 401 | `ISSUEDECK_TOKEN` is not set where Codex was started, or the token is wrong or was regenerated. Set it again and restart Codex. |
| A call fails with 403 | The token has no `agent` scope. Change its scopes in Settings, or make a new one. |
| A call fails with 404 | The project key is wrong. See the key in the dashboard address, or call `list_projects`. |
| Codex says the project key is still `<project-key>` | Fill in the key in `AGENTS.md`, as in step 6. |
| A call waits | Codex asks before it uses a tool; approve it, or change the approval setting in the configuration. |

To test the server by hand, with the variable set, run in a terminal: `curl -s -H "Authorization: Bearer $ISSUEDECK_TOKEN" http://127.0.0.1:8765/api/v1/projects`. It must list your projects (in PowerShell use `curl.exe` and `$env:ISSUEDECK_TOKEN`).

## Troubleshooting {#troubleshooting}

- **Cannot sign in:** use a token with the `admin` scope; check the token on the Settings page of a working session or in the server configuration.
- **A page does not update by itself:** look at the connection indicator; live updates can be switched off in Settings.
- **A GitHub export fails:** the message names the cause (token variable not set, token without write permission, public repository, branch changed meanwhile, rate limit). Use *Test connection* in Settings.
- **More documentation:** the `docs` folder of the software, and the version and project notes in the `README`.
