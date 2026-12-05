# fzbackup - Formalizer core utility to back up the Formalizer environment

By default, the `fzbackup` core utility makes a backup of the database that contains
the Graph, Log, Named Nodes Lists, and such.

### How to provide a button on an HTML page that runs fzbackup as the right user

1. The button on the HTML page calls a CGI script in a new window (`target="_blank"`).

2. The CGI script makes a FZ API call to `fzserverpq`, which is running as the right user.

3. That call is a predefined permitted System call that launches the `fzbackup` process
   in the predefined manner, e.g. via `fzbackup-mirror-to-github.sh`, as a background
   process, so that it does not keep `fzserverpq` busy.

4. The background process writes its output to a known file.

5. The backup script first checks the Google Drive sign-in of the off-site copy
   (`fzbackup-offsite.py --check`). If it has expired, the script stops at once with
   `RESULT: SIGNIN EXPIRED` and nothing is done: the progress page explains how to renew
   the sign-in (`fzbackup-renew-gdrive.sh` in a terminal) and has a **Run the backup
   again** button. Any other problem with the check is only a warning, because the
   local steps are still useful. When the sign-in expires within a day, the page shows
   a warning.

6. The CGI script waits (up to 15 seconds) until the backup has started, i.e. until
   `fzbackup-mirror-to-github.sh` has written its PID file
   (`/var/www/webdata/formalizer/fzbackup-web.pid`), and returns the progress page.

7. The progress page reads the output file (`/formalizer/data/fzbackup-mirror-to-github.out`)
   every second and shows it live, ticks off the five steps (daily operations, fresh
   database backup, commit and push `~/.formalizer`, encrypted off-site copy, summary),
   shows the elapsed time, and ends with the script's last line: `RESULT: OK`,
   `RESULT: FAILED in step(s) ...` (a failed step does not stop the later ones) or
   `RESULT: STOPPED in step n`. There is no time limit. After a result other than OK
   the page offers **Run the backup again**.

8. If no new output appears for 2 minutes, the page says which step is in progress and
   offers **Keep waiting** or **Stop backup**. Stop (also always available as a button)
   runs `fzbackup-stop.sh` through fzserverpq in the same way. It stops only the backup
   script and the processes it started (deepest first), removes an interrupted database
   dump (`.partial-...`), and, if the daily operations were interrupted, removes
   `~/.formalizer/fzdaily.stamp` so that the next cron run of `fzdaily.sh` does them again.
   The page also notices when the backup is no longer running but gave no result.

Pressing the button while a backup is running shows that backup's progress instead of
starting a second one. `fzbackup-from-web-cgi.py?action=watch` shows the last backup again.

Both `fzbackup-mirror-to-github.sh` and `fzbackup-stop.sh` must be listed in
`predefined_CGIbg` in the fzserverpq configuration.

**Fresh database backup.** The daily operations (`fzdaily.sh`) run at most once per day.
Cron calls `fzdaily.sh` at three times of day only because the laptop may be asleep at
some of them; the once-per-day stamp makes sure there is one daily backup. A backup you
request yourself should be from that moment, so the web backup makes its own database
dump (step 2) whenever step 1 did not just make one. `fzdaily.sh` exits with code 1 when
any of its activities failed (each is reported with a line `fzdaily: FAILED ...`), so a
failure in the daily operations shows as a failed step 1.

**Interrupted dumps.** `fzbackup` writes the dump under a hidden temporary name
(`.partial-formalizer-postgres-backup-...gz`) and renames it only when `pg_dump` and
`gzip` both succeeded, so an interrupted or failed dump never looks like a backup.

## `backup-environment.py` - Backup the whole account

The regular full backup is made when the regularly scheduled Node 20201002064246.1
comes up (there is a button for it under "Backups" on the FZ Admin page). Run:

```
backup-environment -full
```

This shows the current settings (external drive mountable partition file, its mount
point, the directories to rsync, dry-run mode) and a menu of options. The two main ones
are:

- `b` = Proceed with backup. Loop-mounts the mountable partition file (an ext4 file
  system inside a file on the external drive) at the mount point (needs `sudo`), then
  runs `rsync --delete --force -avhP` for each directory in the list: `/home/randalk`,
  `/var/www` and `/usr/lib/cgi-bin`. All of `/home/randalk` is copied, including hidden
  directories such as `~/.formalizer` and `~/.claude` (Claude Code settings, memory and
  session transcripts). When rsync is done it asks whether to unmount (default yes).
  Toggle dry-run mode with `d` first to see what would be copied without copying.

- `c` = Create mountable partition. Only for setting up a new backup drive or partition
  file: the file must not exist yet and the mount point must already exist (make it with
  `M`). Creates a 180G file at the external path, formats it as ext4, mounts it to
  `chmod -R 777` it, and unmounts it. After that, use `b` as usual. If the path of the
  partition file or mount point changes, update the defaults in the `config` dictionary
  at the top of the script (or change them for one run with `e` and `m`).

- `v` = Verify the copy on the external drive (also offered right after `b`, and
  available directly as `backup-environment -verify`). It mounts the partition if
  needed and then:
  1. counts files in each rsync directory and in its copy;
  2. compares the directories in `checksumdirs` (by default `~/.formalizer` and
     `~/src/formalizer`) with their copies by checksum (an `rsync --checksum` dry run,
     leaving out `.git` folders), and reports how many files have different content,
     are new since the copy, or exist only in the copy, with a few examples of each;
  3. runs `fzbackup-verify.py` on the newest database backup in the copy.

  Small differences in counts and checksums are expected for files that changed after
  the rsync.

## `fzbackup-verify.py` - Check that a database backup can be restored

```
fzbackup-verify.py [backup.gz | directory] [--fresh] [--keep] [-d formalizer]
```

Tests a gzipped `pg_dump` backup (by default the newest in the `backuproot` of the
fzbackup config) without touching the live database: `gzip -t`, SHA-256, a restore into a
scratch database `fzverify_<timestamp>` with `ON_ERROR_STOP` in a single transaction, and
a comparison of the row count of every table with the live database. The scratch database
is dropped afterwards unless `--keep` is given. `--fresh` makes a new backup with
`fzbackup` first, so that the comparison is against the current state.

Exit codes: 0 = restored and all tables match; 1 = a check failed (damaged file, restore
error, no tables); 2 = restored, but row counts differ from the live database, which is
expected when the Formalizer changed after the backup was made.

## `fzbackup-prune.py` - Thin out database backups

```
fzbackup-prune.py [directory] [--apply] [--keep-last 4] [--daily-days 14] [--weekly-days 92] [-q]
```

Keeps the newest backup of each day for 14 days, of each ISO week for 3 months, and of
each month forever, plus the 4 most recent backups. Everything else in the backup
directory that matches `formalizer-postgres-backup-YYYYmmddHHMM.gz` is deleted. Every
month keeps at least one backup. Without `--apply` it only lists what it would keep (and
why) and what it would delete.

## `fzbackup-offsite.py` - Encrypted off-site copy

```
fzbackup-offsite.py [--no-forget] [-q] [--check] [--signed-in]
```

`--check` only checks that the repository can be reached, which needs the Google
sign-in. `--signed-in` records that the sign-in was just renewed and then makes the copy
(`fzbackup-renew-gdrive.sh` uses it). Exit codes: 0 = done, 1 = failed, 2 = the Google
Drive sign-in has expired.

Backs up `~/.formalizer/archive` with restic and thins out old snapshots by the same rule
as `fzbackup-prune.py` (`--no-forget` skips that). Runs daily from `fzdaily_do.source` and
from the DayWiz backup button. After every run it writes a status file for the Backups
page (`offsite_status_file`, by default
`/var/www/html/formalizer/fzbackup-offsite-status.json`): the time, whether it worked,
whether the Google sign-in expired, when it expires next, the snapshots, and which
database backups are in which snapshots. Settings are in the fzbackup config (see the
script header). A day before the sign-in expires, it prints a warning (also on the web
backup page and the Backups page).

## `fzbackup-renew-gdrive.sh` - Renew the Google Drive sign-in

```
fzbackup-renew-gdrive.sh [remote]
```

Run it in a terminal. It shows how to answer rclone's three questions (`y`, `y`, `n`),
runs `rclone config reconnect gdrive:` (a browser opens to sign in), checks the sign-in,
records when it was renewed (`~/.config/rclone/formalizer-signin-date`, for the expiry
warnings) and makes the off-site copy. Needed every 7 days while the Google OAuth app is
in "Testing" (setup step 2 below). Setup: "Setting up
encrypted off-site backups" below.

## The Backups page

FZ Admin page, Backups: "Database Backups and Restore" (also Database: Backups), served by
`fzbackup-cgi.py?action=show`. It shows the status of the local and off-site backups and a
table of all backups: when each was made, its size, whether it is local and in how many
off-site snapshots, and which retention rule keeps it (or that the next pruning removes
it). For each backup:

- **Verify** runs `fzbackup-verify.py` on it (scratch database, compared with the live one).
- **Fetch** (backups that are only off-site) runs `database-from-offsite.py -f NAME`.
- **Restore...** opens a dialog that explains the steps and the undo, and shows the
  `fzbackup-restore.sh` command to run in a terminal.

Verify and Fetch run as the Formalizer user through fzserverpq (`CGIbg_run_as_user`), so
both programs must be in `predefined_CGIbg` in the fzserverpq config (it is read when
fzserverpq starts). The page itself never changes the live data.

## `fzbackup-restore.sh` - Replace the live data with a backup, undoably

```
fzbackup-restore.sh [-d DATABASE] BACKUP
fzbackup-restore.sh [-d DATABASE] --undo TIMESTAMP
fzbackup-restore.sh [-d DATABASE] --drop-old TIMESTAMP
```

After a confirmation it:

1. makes a fresh backup (and off-site copy) of the current state;
2. verifies the chosen backup in a scratch database;
3. stops fzserverpq (it keeps the Graph in memory, so it must not run during a restore);
4. renames the current schema to `USER_before_restore_TIMESTAMP` (nothing is deleted);
5. loads the backup in one transaction and gives the usual roles access (`fzsetup`, as
   `fzrestore.sh` does). If loading fails, the old schema is put back;
6. checks that the restored data matches the backup exactly;
7. says to start fzserverpq again (`fzserverpqd.sh`), and how to undo.

`--undo TIMESTAMP` puts the renamed schema back (the restored data is kept as
`USER_undone_TIMESTAMP`). `--drop-old TIMESTAMP` deletes the renamed schema once you are
sure.

With `-d`, no fresh backup is made and fzserverpq is not stopped.

### `fzbackup-restore-test.sh` - Test restore and undo without touching the live data

```
fzbackup-restore-test.sh
```

Picks two local backups by itself (the newest, and the newest from an earlier month),
makes a throwaway database `fzrestoretest_TIMESTAMP` from the newest, restores the older
one into it with `fzbackup-restore.sh -d`, checks that the database then matches the older
backup exactly, undoes the restore, checks that it matches the newest backup again, and
deletes the throwaway database. It ends with a summary and PASS or FAIL. It takes several
minutes, because each check loads a backup into a scratch database.

## Setting up encrypted off-site backups (restic and rclone)

Local backups in `~/.formalizer/archive/` do not survive the loss of the machine. The
off-site copy uses [restic](https://restic.net), which encrypts everything before it
leaves the machine, removes duplicate data between backups, and applies the same kind of
retention rule as `fzbackup-prune.py`. Restic can store its repository in many places.
This guide uses Google Drive, reached through [rclone](https://rclone.org). A shorter
alternative without rclone is at the end.

Do this once per Formalizer installation. It takes about half an hour, most of it in the
Google Cloud console. Words in CAPITALS are your own choices.

### 1. Install

```
sudo apt install restic rclone
```

(`tools/system/replicate/replicate.py` installs both as essential programs.)

### 2. Make your own Google OAuth client

rclone needs permission to use your Google Drive. Do not use rclone's built-in client:
it is shared by all rclone users and is usually over Google's quota (rclone then fails
with `Error 403: Quota exceeded ... rateLimitExceeded`).

In https://console.cloud.google.com, signed in with the Google account whose Drive will
hold the backups:

1. Create a project (for example `formalizer-backup`) and select it.
2. APIs & Services, Library: enable the **Google Drive API**.
3. Google Auth Platform (older menus: OAuth consent screen): give an app name and your
   email as support and contact address, and choose audience **External**. Do not upload
   a logo: a logo makes Google require a review of the app.
4. Google Auth Platform, Clients, Create client: type **Desktop app**, any name (for
   example `rclone-HOSTNAME`), leave "AI-powered agent" unchecked. Copy the client ID and
   client secret.
5. Publishing. While the app's status is "Testing", Google ends the sign-in after
   **7 days**, so unattended backups stop working a week later. To publish (Audience,
   Publish app) Google requires a home page URL and a privacy policy URL on the Branding
   page, on a domain listed there under Authorized domains. A short page on a website you
   control is enough, for example: "This app is used only by NAME to back up NAME's own
   files to NAME's own Google Drive. It collects and shares no data." Because the app only
   asks for access to the files it creates, publishing needs no review by Google.

   Until it is published, renew the sign-in weekly with `fzbackup-renew-gdrive.sh`.
   After publishing, renew it once more and set `"signin_days" : 0` in the fzbackup
   config, which turns off the expiry warnings.
   Adding yourself as a test user is not needed to sign in, and Google may refuse it for
   some accounts.

Keep a note of the Google account, project and client name in your own records (not in
this repository).

### 3. Connect rclone to Google Drive

```
rclone config
```

| Prompt | Answer |
|---|---|
| `n/s/q>` | `n` (new remote). Skip `s`: a config password would stop unattended runs. |
| `name>` | `gdrive` |
| `Storage>` | `drive` |
| `client_id>`, `client_secret>` | the values from step 2 |
| `scope>` | "Access to files created by rclone only" (`drive.file`) |
| `root_folder_id>`, `service_account_file>` | Enter |
| `Edit advanced config?` | `n` |
| `Use auto config?` | `y`. Sign in with the right Google account. At "Google hasn't verified this app": Advanced, Go to APP NAME, Allow. |
| `Configure this as a team drive?` | `n`, then `y` to keep the remote, then `q` |

Check: `rclone lsd gdrive:` prints nothing and no error (rclone only sees files it has
made). `rclone about gdrive:` shows the free space.

### 4. Make the restic password

```
mkdir -p ~/.config/restic && chmod 700 ~/.config/restic
( umask 077; openssl rand -base64 33 > ~/.config/restic/formalizer.pass )
```

Store a copy of this password somewhere that does not depend on this machine (a password
manager, or on paper in a safe place). **Without it, the off-site backups can never be
read.** To see it: `cat ~/.config/restic/formalizer.pass`.

### 5. Create the repository and make the first backup

```
export RESTIC_REPOSITORY=rclone:gdrive:formalizer-restic
export RESTIC_PASSWORD_FILE=~/.config/restic/formalizer.pass
restic init
restic backup --tag formalizer-archive ~/.formalizer/archive
restic snapshots
```

### 6. Check that the backup can be read back

```
restic check
restic restore latest --target /tmp/fzrestore-test
fzbackup-verify.py /tmp/fzrestore-test$HOME/.formalizer/archive/postgres
rm -rf /tmp/fzrestore-test
```

`fzbackup-verify.py` restores the newest database backup from that copy into a scratch
database and compares it with the live database.

### Getting backups back on a new machine

Install restic and rclone, redo step 3 (or restore `~/.config/rclone/rclone.conf`), put
the password back into `~/.config/restic/formalizer.pass`, and run:

```
restic -r rclone:gdrive:formalizer-restic --password-file ~/.config/restic/formalizer.pass \
    restore latest --target /tmp/fzrestore
```

The database backups are then under `/tmp/fzrestore$HOME/.formalizer/archive/postgres/`.
Check one with `fzbackup-verify.py FILE` before restoring it with `fzrestore.sh`.

To fetch only the newest database backup into the local backup directory, use
`database-from-offsite.py` (this is what `tools/system/replicate/replicate.py` does).

### Moving from backups kept in Git

Earlier versions pushed `~/.formalizer` with its database backups to a Git remote. Git
keeps every backup ever committed in its history, even after the file is deleted, so the
repository grows without limit. After setting up restic, stop tracking the backups and
remove them from the history (a one-time step that needs `sudo apt install git-filter-repo`):

```
cd ~/.formalizer
echo 'archive/postgres/' >> .gitignore
git rm -r --cached archive/postgres && git commit -am "Stop tracking database backups"
git remote get-url origin                     # note the URL: filter-repo removes the remote
git filter-repo --force --invert-paths --path archive/postgres/
git remote add origin URL && git push --force -u origin main
```

The files in `archive/postgres/` stay on disk. `database-from-github.py` no longer finds
backups after this; use `database-from-offsite.py`.

### Alternative: Backblaze B2 without rclone

Restic can talk to Backblaze B2 directly: no OAuth client, no consent screen and no
expiring sign-in, only an account and an application key (the first 10 GB are free).
Make a bucket and an application key in the B2 web console, then use
`RESTIC_REPOSITORY=b2:BUCKET:formalizer-restic` with `B2_ACCOUNT_ID` and `B2_ACCOUNT_KEY`
set, and follow steps 4 to 6.



--
Randal A. Koene 2023
