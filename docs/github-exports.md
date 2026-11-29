# GitHub Exports

Projects can be kept in a GitHub repository: every export is **one commit** of plain text files,
and a project can be restored (or copied to another installation) from the repository. The
software talks to GitHub through the REST API only. No local clone and no Git program are
needed.

## What you need

1. **A repository**, created by you beforehand. Make it **private**: items can hold confidential
   text, and the exporter refuses a public repository unless you allow it.
2. **A token** with read and write access to the repository contents. A fine-grained personal
   access token limited to that one repository (permission *Contents: read and write*) is the
   safest choice. Any other authentication that the REST API accepts as a bearer token works,
   for example a GitHub App installation token.
3. **An environment variable** on the machine that runs the server (or the command) holding the
   token. The default name is `GITHUB_PAT`; the name is a setting.

```powershell
setx GITHUB_PAT "<your token>"      # then restart the server / open a new terminal
```

The token is read from the variable when it is needed. It is never stored in a file or in the
database, never written to a log or to the settings audit log, never shown in the dashboard and
never part of an error message.

## Settings

Settings page, section **GitHub exports**. Every setting has a default, can be reset, and every
change is recorded in the settings audit log.

| Setting | Allowed values | Default |
|---|---|---|
| Repository | `owner/name`, or a `https://github.com/owner/name` URL (with or without `.git`) | `https://github.com/EmbedFan/MyIssueDeckExports.git` |
| Branch | an existing branch | `main` |
| Folder in the repository | a relative path such as `exports/issuedeck`; empty = top level | empty |
| Name of the token environment variable | an environment variable name | `GITHUB_PAT` |
| Allow a public repository | on / off | off |
| Minutes between background checks (project list and export check) | 0 (off) or 5 to 1440 | 60 |
| Name and e-mail of the commit author | text | `MyIssueDeck`, `issuedeck@users.noreply.github.com` |

**Test connection** checks, without writing anything: the token variable is set, the repository
exists, the token can write, whether the repository is private, and the branch exists. It names
every check that fails and why.

## Layout in the repository

Each project gets its own folder, named with the project key, inside the configured folder:

```
<folder>/<project-key>/manifest.json
                       project.json
                       project.toml
                       items.json
                       relationships.json
                       work_sessions.json
                       import_batches.json
                       images.json            (only when the project has images)
                       item_images.json       (the same)
                       images/IMG-0001.svg    (one file per image, as stored)
                       documents.json         (only when the project has documents: ids, next_id)
                       documents/DOC-0001.json (one file per document, as stored)
                       item_documents.json    (the links between items and documents)
                       searches.json          (only when the project has saved searches)
```

These are the files of a snapshot (an audit bundle, see [Audit Bundles](audit-bundles.md)),
stored **unpacked** so that GitHub shows readable differences between two exports. The files
are written in a stable order and format, so the same data always gives the same files.

Image files are uploaded only when they changed, like every other file. An image that is deleted
in the project stays in the repository folder (an export only adds and changes files), but
`images.json` no longer lists it, so an import ignores it. The same holds for documents:
`documents.json` lists the ids that exist, and an import takes only those, so a deleted document
whose file is still in the folder does not come back.

**What makes them stable (IS-0010).** The files never carry the numeric row ids of the database
a project lives in (events, relationships, work sessions and their updates, import batches,
external links): an import cannot restore such ids, so a project that was imported would
otherwise export different files than the one it came from. Everything is ordered by its
content instead (for example events by time, type, actor and text), never by id. The text of
`project.toml` is written with one fixed line ending (LF, no byte order mark), so an export
made on Windows equals one made on Linux, and an importer writes the configuration exactly as
it received it. The one thing that always differs between two exports is the export time in
`manifest.json`; it alone is never a change, so a project that was exported and then imported
elsewhere, with nothing edited, is reported as **up to date** by *Check what would change*.

**Projects that are already in a repository.** Files exported by 0.10.1 and earlier still carry
the ids and, from a Windows machine, CR LF or even CR CR LF line ends in `project.toml` (an earlier
importer doubled every carriage return when it wrote the configuration, and the next export copied
that file). They are still imported: the importer brings `project.toml` to one form (LF, no byte
order mark) before it reads it, writes the configuration in that form and says so in the preview and
in the result (*the line endings of project.toml were normalised*). A configuration that is really
invalid is refused with the file, the line and the text of the line named, and nothing is written.
The first export of such a project after this change rewrites `items.json`, `relationships.json`,
`work_sessions.json`, `import_batches.json` and `project.toml` once, without any change of
content; after that the files stay equal until the data really changes.

## The dashboard page

The GitHub page does **not reload**. Every action (*Check what would change*, *Export now*,
*Load projects from the repository*, *Check the snapshot*, *Import now*) runs as a background
job and shows its progress in place: a busy indicator, the step it is on in words (connecting,
reading the repository, comparing files, uploading file 2 of 7, creating the commit, updating the
branch, downloading, checking the content, writing the project), the elapsed time, and finally
the result or the reason it stopped. The buttons are disabled while an action runs, so it
cannot be started twice, and the same project cannot be exported twice at the same time. Without
JavaScript the forms are ordinary posts and do the same work inside the request, without the
progress display.

### The first start, with no project

On a new installation the start page offers **Import from GitHub** next to *New project*, whatever
the *Navigation* setting is (that setting only hides the menu entry), and names the repository the
import reads from. The GitHub page works with no project: *Load projects from the repository*
lists what was exported earlier, the import creates the chosen project (with the preview before
anything is written), and the result offers *Open project*; the new project is served at once,
without restarting the server. With no project the export section only says that an export needs a
project, and the import form offers only *create*.

If the token variable is not set on the server the page says so at the top, before anything is
pressed: it names the variable, says that the server reads its environment only when it starts (so
stop and start it again after setting the variable) and links to *Settings, GitHub exports*, where
the repository and the variable name are chosen. *Test connection* is on the page too. Nothing is
sent to GitHub when the page opens by the page itself; see *The project list* below for what
the page's script and the server do afterwards.

### The project list (IS-0018)

The *Import a project* section shows the projects found in the repository **without anybody
pressing a button**. The server keeps the last list of the configured repository, branch and
folder in memory (nothing is written to the database or to the project data) and keeps it
fresh in the background:

- **At start** (after about 20 seconds, and only if the token variable is set) and then every
  *Minutes between refreshes of the project list* (default 60) the server asks GitHub which
  commit the branch points at. That is one request. Only if the commit is not the one the list
  was read from does it read the file list and the manifests again, so an unchanged repository
  costs one request per interval and a changed one is picked up at the next check.
- **An export from this instance** marks the list as out of date; it is read again at the next
  check (within a minute).
- **When the page is opened** and the list was last checked more than 5 minutes ago, the page
  shows the cached list at once and the server checks in the background; if there is no list
  yet (just after a start), the page's script starts the listing by itself, with the usual
  progress display.
- **A failure** (offline, rate limit, a wrong token) keeps the old list, is shown under the list
  with its time, and delays the next try (1, 2, 4 ... minutes, at most one hour); it is logged
  once per change, not once per try.
- **The button** is now *Refresh the list now* and reads the repository again at once. A
  *Revision* (branch, tag or commit) other than the branch is read on demand as before and is
  neither taken from nor put into the cache. The list shows when it was read and how often it
  is checked.
- Setting the minutes to **0** switches the automatic refresh and the export check below off (the list is then read when
  the page is opened with no list yet, or when you press the button). The change takes effect
  without a restart.

### The export check (IS-0019)

The *Export a project* section shows **what an export would change** for the selected project
without pressing *Check what would change*, and keeps it fresh. Nothing is ever exported by
itself: only the check (a dry run) runs automatically; *Export now* stays a click.

- **On opening the page** the stored result of the selected project is shown at once, with when
  it was checked. With no stored result (just after a server start) the page's script starts the
  check by itself, with the usual progress display. Choosing another project in the list shows
  its check in place, without reloading the page.
- **What a check costs:** it first takes a *fingerprint* of the project (counts and the largest
  ids and times of the items, events, relationships, ship records, work sessions, document and
  image links, plus the size and time of the document, image, saved-search and project files;
  about 5 ms) and asks GitHub which commit the branch points at (one request). If both are the
  same as at the last check, nothing else is done. Only a changed commit or fingerprint makes a
  real dry run, which builds the whole snapshot (measured: about 30 to 55 ms for projects of
  50 to 100 items, about 0.3 s for 1,000 items) and compares it with the repository.
- **When it runs:** for every project whose export section was opened in the last 24 hours, one
  at a time, a background check every *Minutes between background checks* (default 60); when the
  project was edited, after it has been quiet for 30 seconds (a burst of edits makes one check);
  when the repository changed; after an export from this instance (the stored result is marked as
  out of date and compared again within 30 seconds); and as a safety net a real dry run at least
  every six intervals (at least every 6 hours) even if nothing seems to have changed. A page that
  is opened while the stored result is older than 5 minutes, or is about an older state of the
  project, checks in the background and says "the project has changed since ...".
- **Failures** (offline, rate limit, wrong token, a public repository that is not allowed) keep
  the old result, are shown under it with their time, and delay the next try 1, 2, 4 ... minutes,
  at most one hour. Nothing runs without the token variable.
- **The button** is now *Check again now* (always builds a new check). The results are kept in
  memory only (the small report, never the snapshot) and nothing is written to the database or
  the project data. The check never subscribes to the live-update events, so it does not keep the
  live-update watcher busy.

## Exporting

- **Dashboard:** open **GitHub** (link on the project overview or on the Settings page), choose
  the project, *Check what would change*, then *Export now*.
- **Command line:**

```bash
uv run issuedeck github-test                         # check the settings and the connection
uv run issuedeck github-export --project-key myproject --dry-run
uv run issuedeck github-export --project-key myproject
```

Rules:

- One export is **one commit** with all changed files (blobs, tree, commit and a fast-forward
  update of the branch). Either everything is published or nothing is.
- When nothing changed since the last export, **no commit** is made ("up to date"). The export
  time in `manifest.json` alone is not a change.
- The branch is **never forced**. If somebody pushed to it while the export was running, the
  export stops with a message and nothing is published; run it again.
- Only the folder of the exported project is written. Other projects' folders and any other
  file in the repository are never changed or deleted.
- The commit message names the project, the number of items, the time and the software version.
- Every real export is recorded in the settings audit log (project, repository, branch, commit,
  number of files), without the token.

## Importing

- **Dashboard:** *GitHub*; the projects of the repository are already listed (key, items, time
  of the last export; *Refresh the list now* reads them again, and you can enter a branch, tag
  or commit first), choose one, then *Check the snapshot*. The
  preview is the one of [snapshot import](audit-bundles.md#importing-a-snapshot); nothing is
  written until you apply.
- **Command line:**

```bash
uv run issuedeck github-list [--revision v1]
uv run issuedeck github-import --project-key myproject --mode create --target-key copy --dry-run
uv run issuedeck github-import --project-key myproject --mode create --target-key copy
uv run issuedeck github-import --project-key myproject --mode update --conflict newer
```

The content is read from the folder and handed to the snapshot importer, so the same rules
apply: *create* or *update* a project, conflict policies *newer* (the default for GitHub imports), *keep* and
*overwrite*, all or nothing, and nothing is ever deleted from an existing project. Content that
is not a valid snapshot (missing files, unknown format, counts that do not match, unknown kinds
or statuses) is rejected before anything is written, with the reasons. With *keep*, items that are newer in the repository are not taken; the preview and the result
say how many were kept and list the first ones. A command-line import
that creates a project needs a restart of a running server; the dashboard import does not.
Every applied import is recorded in the settings audit log.

## When something goes wrong

| Message | What to do |
|---|---|
| `the environment variable GITHUB_PAT is not set` | Set the variable in the environment of the server or command, or change the variable name in the settings. A running server reads its environment only when it starts: stop and start it again. |
| `GitHub did not accept the token` | The token is wrong, expired or revoked. Create a new one. |
| `GitHub refused this (Resource not accessible by personal access token)` | The token lacks write access. For a fine-grained token open it in GitHub (Settings, Developer settings), choose the repository and set *Repository permissions: Contents* to *Read and write*. The *Test connection* result "your account can push" only shows your own right, not the token's: GitHub reveals the token's permission only when something is written. |
| `GitHub cannot find repository ..., or the token has no access to it` | Check the repository setting, and that the token may see that repository. GitHub answers "not found" for repositories a token cannot access. |
| `GitHub cannot find branch ...` | Create the branch, or change the branch setting. |
| `... is a public repository ... the export was refused` | Make the repository private, or switch on *Allow a public repository*. |
| `branch ... changed while the export was running` | Someone pushed at the same moment. Run the export again. |
| `the GitHub rate limit is reached; try again after ...` | Wait for the time shown. Short limits are waited out once automatically. |
| `the repository is too large to list through the API` | The repository tree is too big for one listing; use a smaller repository for exports. |

## Limits

- The repository tree is listed in one API call, so a repository with a very large number of
  files cannot be used. Use a repository dedicated to exports.
- Work sessions, deleted items and the import history are part of every export.
- Exports run on request. There is no schedule.
- Certificate verification is always on and cannot be switched off. Certificates are checked
  against the operating system's certificate store, so a company network that re-signs TLS
  traffic with a certificate your system trusts works. If the message says the connection
  could not be made (`ConnectError`), check that the system trusts that certificate.
