# Standalone Installer and Updates

MyIssueDeck can be installed on a Windows computer that has no copy of the source code, and an
installed copy can be updated without losing any data. Both are done by one installer, which the
build produces next to the wheel. (FEA-0009; replaces `install-myissuedesk.cmd` of TASK-0003.)

## What you need

- Windows, and Python 3.11 or newer (python.org).
- The installer: `myissuedeck-installer-<version>-win64.zip` and the file
  `myissuedeck-installer-<version>-win64.zip.sha256`. Compare the SHA-256 of the ZIP with the
  one in the `.sha256` file before you run anything.
- No internet connection, no administrator rights.

Unzip it to any folder and run:

```
install.cmd
```

`install.cmd` finds Python 3.11 or newer and runs `installer.py` with the same arguments.

## Install or update

Without `--target` the software goes to a **new folder named after the version**,
`C:\Utility\MyIssueDeck_<version>` (for example `C:\Utility\MyIssueDeck_0.10.1`), so a run without
options never touches an installation that already exists. To update an installation, give its folder
with `--target`. The installer looks at the target folder:

| What it finds | What it does |
|---|---|
| nothing (or an interrupted installation) | a **new installation** |
| an older version | an **update** |
| the same version | refuses; `--repair` reinstalls it |
| a newer version | refuses; `--allow-downgrade` forces it (see below) |
| other files, no MyIssueDeck | refuses; nothing is written there |

An installation made by the old `install-myissuedesk.cmd` is recognised and can be updated.

**A new version installs next to the old one by default**, as a new installation with its own
`server.toml` and administrator token and an empty database (and the default port 8765 must be free,
so the old server has to be stopped or another `--port` chosen; the message then reminds you of
`--target`). To keep the data, update the old folder (`--target <old folder>`), or start the new one
with `--import-data` (a project snapshot, or the data folder of the old installation).

### New installation

1. Checks Python, free disk space, write permission and that the port is free.
2. Creates `data`, `projects`, `project-templates`, `logs`, `run`, `backups` and a virtual
   environment `.venv`, and installs MyIssueDeck and its libraries **from the installer**.
3. Writes `server.toml` from the example with the address `127.0.0.1`, port 8765 (it must be free;
   there is no silent switch to another port) and a **new random administrator token**. The token is
   shown once at the end and is stored only in `server.toml` (the file is limited to your Windows
   account). It is never written to the log or to a command line.
4. Creates the database, copies the start and stop scripts (`start-myissuedeck.vbs`,
   `stop-myissuedeck.vbs`) and the user guide `USERGUIDE.md` into the folder, starts the server to
   prove it works (`/readyz`), and stops it again (use `--start` to leave it running).

### Update

1. Stops the server **of this folder only**. A server of another installation, or another program,
   on the same port is never stopped; if the port is still busy the update stops before changing
   anything.
2. Writes a **backup** to `backups\<time>-<old version>\`: the database (copied with SQLite's backup
   call, so it is consistent), `server.toml`, the settings and their audit log, `projects\` and
   `project-templates\`. The newest 5 backups are kept (`--keep-backups`).
3. Moves the old environment aside to `.venv.old`, builds the new one at the same place and checks
   that `issuedeck --version` reports the new version. (An environment cannot be renamed after it
   was made, because its launchers contain its path; this is why the new one is built at the final
   place and the old one is renamed back on a failure.)
4. Applies the database migrations (`issuedeck db-upgrade`).
5. Replaces the start and stop scripts and `USERGUIDE.md` (the guide belongs to the installed
   version), writes `install.json`, starts the server again when it was running, and checks that
   it reports the new version. **Scripts under an old name** (the first installer spelled them
   *myissuedesk*) are replaced by the new names, so the two never exist side by side; the report
   lists each rename and reminds you to change a shortcut or scheduled task that points to an old
   name. Before that, the backup received a copy of the scripts and the guide as they were
   (`backups\<time>-<version>\installed-files\`), so a script or guide you changed by hand
   is not lost.
6. Removes `.venv.old` (read-only files do not stop this) and reports: old and new version, the
   backup folder, the migrations applied, and options that exist in the new example configuration
   but not in your `server.toml` (**reported only, never added**).

**What is never replaced:** the database, `server.toml`, tokens, settings, projects, project
templates and logs. The installer has no step that copies a database over an installed one.

### If something fails

Every step after the first change is covered: the new environment is removed, the old one is
renamed back, the database is restored from the backup when a migration had started, the old
`install.json` is put back, the scripts and the guide are restored from `installed-files` (a file
that the update created, such as a new script name, is removed again), and the old server is started again when it was running. The message
says what failed and where the backup is. Exit code 1. A failed *new* installation says so and can
be repeated.

If the restoring itself meets a problem (a file locked by another program, for example), the
message lists it; the backup is complete and you can restore by hand from it.

## Options

| Option | Meaning |
|---|---|
| `--target FOLDER` | installation folder; give the folder of an existing installation to update it (default `C:\Utility\MyIssueDeck_<version>`, one folder per version) |
| `--host`, `--port` | address of a new installation (default `127.0.0.1`, `8765`) |
| `--check` | show what would be done, change nothing |
| `--repair` | reinstall the same version |
| `--allow-downgrade` | install an older version (see below) |
| `--keep-backups N` | backups to keep (default 5) |
| `--start` / `--no-start` | leave the server running / do not start it (an updated server that was running is still restarted) |
| `--online` | download the libraries from the package index instead of using the installer's |
| `--import-data PATH` | new installation only: a project snapshot `.zip` (FEA-0007) or the data folder of another installation |
| `--silent`, `--yes` | no questions |

Exit codes: 0 done, 1 failed and restored, 2 stopped before anything was changed, 3 the installer
itself is damaged (a file does not match the checksums in `installer-manifest.json`).

### Downgrade

The database is not changed back. If the older version does not understand the newer database it
will not start; restore the database from the backup folder, or install the newer version again.

### Other Python versions

The installer carries the libraries for Python 3.11, 3.12 and 3.13 (64-bit). With another Python it
says so; run it with `--online` and it downloads the libraries from the package index (the Windows
certificate store is used; TLS verification is never switched off).

## Updating from the dashboard (FEAT-0014)

An installed copy can find out that a newer release exists and install it from the dashboard. It
**never updates by itself**: it looks, it tells you, and it downloads and installs only after you
click **Update** and confirm in a dialog.

**Who and what.** Only an administrator (the dashboard session or an admin token) can look for a
release, download one or install one; the endpoints are under `/dashboard/updates/` for that
reason. Only an *installed* copy (a folder with `install.json` that was made by this installer and
runs that very version) is offered updates; a development instance, a Docker or a pip install is
never offered one and never asks GitHub on its own.

**Looking for a release.** At start and then every *N* hours (setting, default 24; off with the
automatic check), or when you press *Check now* on the Settings page, the server reads
`GET https://api.github.com/repos/<repository>/releases/latest` (default `EmbedFan/MyIssueDeck`;
read only, TLS verified against the Windows certificate store). A release is offered when its
version is higher (compared as numbers, `0.14.10` is higher than `0.14.9`; pre-releases and tags
that are not `vMAJOR.MINOR.PATCH` are ignored) **and** the release has both assets
`myissuedeck-installer-<version>-win64.zip` and `...zip.sha256`, with download addresses of that
very release of that repository. Administrators then see a banner (dismissible per version) and an
**Update** button; offline, rate limit and other problems are shown only on the Settings page.

**What the Update button does**, in this order, and stops at the first problem:

1. The dialog asks for confirmation and warns about active agent work sessions and about text in
   other browser tabs that is not saved (everything else is saved in the database on every write).
2. **Download and check, while the old version keeps running.** The ZIP and its checksum file go to
   `updates\<version>\`, only from `github.com` or `*.githubusercontent.com` over HTTPS, with size
   limits. The SHA-256 of the received bytes must equal the one in the checksum file. A failed
   download or a wrong hash is tried again, **3 attempts in all**; then the update is abandoned,
   every partial or wrong file is deleted, the old version keeps running, and the dialog says why.
   The last two verified downloads are kept.
3. **Install.** A helper (`updates\apply_update.py`, standard library only) is started as a
   separate process, **not a child of the server** (the installer stops the server with
   `taskkill /T`, which would kill a child), with the Python the `.venv` was made from (the `.venv`
   is replaced during the update). It checks the file hash again, unpacks the installer to a
   temporary folder and runs `installer.py --target <folder> --yes --silent --start`: the installer
   stops the server, writes the **backup**, builds the new environment, migrates, starts the new
   server, and **restores the old version if anything fails**.
4. The browser shows a blocking dialog, *Updating MyIssueDeck - please wait*, and waits for the
   result that the helper writes to `updates\status.json`: `succeeded` (the page reloads), `rolled_back`
   (the old version runs again; the dialog gives the reason) or `failed`. If nothing answers for 5
   minutes it says where to look. The outcome is shown once on the next page as well.

**Files** in `updates\`: the downloaded ZIPs, `stage.json` (the last download), `status.json` (the
last installation), `apply.log` (what the installer printed), `apply_update.py`, and the installer's
own log in `logs\install-<time>.log`. The audit log of the settings page records `update.stage` and
`update.apply` (versions, result, hash; never a token).

**Settings** (Settings page, *Updates*): the repository, the automatic check and its interval, the
name of an environment variable that holds a token (only to read the releases of a private
repository; downloads from a private repository are not supported), *Libraries of the installer*
(`auto`: download them only when the installer has none for this Python, which is the case for
Python 3.15; `always`; `never`) and *Installer environment*: lines `NAME=value` that the installer
gets, limited to `PIP_*`, `UV_*`, `DISABLE_SQLALCHEMY_CEXT*`, proxy and certificate variables. On a
PC where Windows application control blocks the native extension of SQLAlchemy use
`PIP_NO_BINARY=sqlalchemy`, `DISABLE_SQLALCHEMY_CEXT=1` and `DISABLE_SQLALCHEMY_CEXT_RUNTIME=1`;
without them the install fails and is rolled back.

**What the checksum proves.** The SHA-256 shows that the download is intact, not who published it:
the checksum file comes from the same release. Anything that fails the check is never run.

**Going back to an older version is a manual step.** Every update saves the data, the
configuration and the scripts first (`backups\<time>-<old version>\`, listed on the Settings page).
The database of a newer version may not be understood by an older one, and restoring a backup
discards what was written after it, so this is a decision for a person: stop the server, run the
installer of the older release with `--allow-downgrade` (see *Downgrade* above), and, if the old
version does not start, copy `backups\<time>-<version>\data\tracker.db` over `data\tracker.db`.

**If the dashboard cannot be used**, update by hand as described under *Install or update*.

**Not covered:** automatic or scheduled updates, silent background installs, Docker, pip and
source-tree installs, non-Windows systems, update channels, signed releases, delta updates.

## Building the installer

```
uv run python scripts/build_installer.py                  # full installer, about 100 MB
uv run python scripts/build_installer.py --no-wheelhouse  # small one for tests, needs --online
```

The result is in `dist\`. The build:

- takes the version from `pyproject.toml` and stops if `issuedeck.__version__` or the wheel differ;
- builds the wheel when `dist\` has none for this version;
- downloads exactly the libraries recorded in `uv.lock`, for Windows 64-bit and each Python, and
  checks every file against the hash and size in the lock (a cache in `dist\.wheel-cache` avoids
  repeated downloads). The environment markers are evaluated for Windows, so `pywin32` is bundled
  and `uvloop` is not, wherever the build runs;
- stops if the installer would contain a database, `server.toml`, `.mcp.json`, `.env`, logs, project
  files, a key, or text that looks like a token;
- writes `installer-manifest.json` (the SHA-256 of every file; the installer checks it when it
  starts) and a ZIP with sorted entries and fixed timestamps, so the same input gives the same bytes.

The release workflow (`.github/workflows/release-artifacts.yml`) builds it for each tag and uploads
it with the other release files. CI builds the small variant to check the generator.

## Development

`installer\installer.py` runs from the source tree too (`python installer\installer.py --check
--online`). Its tests are in `tests/unit/installer/`: new installation, update, repair, downgrade,
detection of an installation made by the old script, backups and their retention, and a failure at
every step (software installation, version check, migration, server start, readiness) restoring the
old version and the database. They use a simulated `pip`, `venv`, migration command and server, so
they need no network and run on any system.

## Not covered

An automatic check for new versions, installing Python itself, a Windows service or scheduled task
(the start and stop scripts are used), code signing of the installer, systems other than Windows,
and moving data between installations (use snapshots, FEA-0007, or GitHub exports, FEA-0008).

## Updating the installed test copy during development (TASK-0005)

After a committable change, `scripts/update_test_copy.py --target C:\Utility\MyIssueDeck_<old>`
updates the installed test copy from the current source: it stops that folder's server, renames
the folder to the new version, runs the installer (backup, migrations, restart) and checks that the
item and project counts are unchanged. `--check` shows the plan only; `--no-rename` keeps the folder
name (use it when another program has the folder open and Windows refuses the rename). The version
must be higher than the installed one. The steps are also in the project skill
`.claude/skills/install-test-copy`.
