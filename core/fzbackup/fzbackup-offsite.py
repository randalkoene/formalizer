#!/usr/bin/python3
#
# fzbackup-offsite.py
#
# Randal A. Koene, 20261127
#
# Make an encrypted off-site copy of ~/.formalizer/archive (database backups
# and other archived data) with restic, and thin out old off-site snapshots.
#
# Called daily from fzdaily_do.source (cron) and by the "Ensure backup of the
# Formalizer database" button in DayWiz (through fzbackup-mirror-to-github.sh),
# which first runs it with --check to stop early if the Google sign-in expired.
#
# Settings come from ~/.formalizer/config/fzbackup.py/config.json, with these
# defaults:
#
#   "restic_repository":    "rclone:gdrive:formalizer-restic"
#   "restic_password_file": "~/.config/restic/formalizer.pass"
#   "offsite_source":       "~/.formalizer/archive"
#   "signin_days":          7   (how long a Google sign-in lasts; 0 = no limit,
#                                e.g. once the Google OAuth app is published)
#   "signin_date_file":     "~/.config/rclone/formalizer-signin-date"
#                               (written by fzbackup-renew-gdrive.sh)
#
# Setup is described in core/fzbackup/README.md ("Setting up encrypted
# off-site backups"). Exit code 0 on success, 1 on failure, 2 if the Google
# Drive sign-in has expired (renew it with fzbackup-renew-gdrive.sh).
#
# Plan B package 4 (Node 20261102153503.1).

import os
import sys
import json
import argparse
import subprocess
from datetime import datetime, timedelta

userhome = os.getenv('HOME') or os.path.expanduser('~')  # CGI scripts may run without HOME
fzbackupconfig = userhome + '/.formalizer/config/fzbackup.py/config.json'

DEFAULTS = {
    'restic_repository': 'rclone:gdrive:formalizer-restic',
    'restic_password_file': '~/.config/restic/formalizer.pass',
    'offsite_source': '~/.formalizer/archive',
    # Read by the Backups page (fzbackup-cgi.py), which cannot read the restic
    # password itself. Written by the user, readable by the web server.
    'offsite_status_file': '/var/www/html/formalizer/fzbackup-offsite-status.json',
    # While the Google OAuth app is in "Testing", Google ends the sign-in after
    # 7 days. Set to 0 once the app is published.
    'signin_days': 7,
    'signin_date_file': '~/.config/rclone/formalizer-signin-date',
}

EXIT_FAILED = 1
EXIT_SIGNIN_EXPIRED = 2

# Printed whenever the sign-in has expired. The web backup page looks for this
# sentence to show how to renew it.
SIGNIN_EXPIRED_SENTENCE = 'The Google Drive sign-in has expired.'

DB_BACKUP_PATTERN = 'formalizer-postgres-backup-*.gz'

# Same rule as fzbackup-prune.py: the 4 most recent snapshots, the newest per day
# for 14 days, per week for 13 weeks, per month for 100 years (restic 0.12 has no
# "unlimited" value).
FORGET_POLICY = ['--keep-last', '4', '--keep-daily', '14', '--keep-weekly', '13',
                 '--keep-monthly', '1200']

TAG = 'formalizer-archive'

# Signs in restic or rclone output that the Google sign-in needs renewing.
AUTH_SIGNS = ['invalid_grant', 'token expired', 'oauth2', 'unauthorized_client',
              'Token has been expired or revoked']


def load_settings() -> dict:
    settings = dict(DEFAULTS)
    try:
        with open(fzbackupconfig) as f:
            settings.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    for key in ('restic_password_file', 'offsite_source', 'signin_date_file'):
        settings[key] = os.path.expanduser(settings[key])
    return settings


def restic(settings: dict, args: list, timeout=None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env['RESTIC_REPOSITORY'] = settings['restic_repository']
    env['RESTIC_PASSWORD_FILE'] = settings['restic_password_file']
    try:
        return subprocess.run(['restic'] + args, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(['restic'] + args, 1, '', f'no answer within {timeout} seconds')


def rclone_remote(settings: dict) -> str:
    """'gdrive' for the repository 'rclone:gdrive:formalizer-restic', else ''."""
    parts = settings['restic_repository'].split(':')
    return parts[1] if parts[0] == 'rclone' and len(parts) > 2 else ''


def signin_times(settings: dict):
    """(renewed, expires) datetimes of the Google sign-in, or None where unknown or
    when sign-ins do not expire (signin_days 0)."""
    try:
        days = int(settings['signin_days'])
    except (TypeError, ValueError):
        days = 0
    if days <= 0 or not rclone_remote(settings):
        return (None, None)
    try:
        with open(settings['signin_date_file']) as f:
            renewed = datetime.strptime(f.read().strip(), '%Y-%m-%d %H:%M')
    except (OSError, ValueError):
        return (None, None)
    return (renewed, renewed + timedelta(days=days))


def signin_warning(settings: dict) -> str:
    """A warning when the sign-in expires within a day, else ''."""
    renewed, expires = signin_times(settings)
    if expires is None:
        return ''
    left = expires - datetime.now()
    if left > timedelta(days=1):
        return ''
    if left <= timedelta(0):
        return (f'WARNING: the Google Drive sign-in was renewed on {renewed:%Y-%m-%d %H:%M} and has probably '
                f'expired by now (it lasts {settings["signin_days"]} days). Renew it with fzbackup-renew-gdrive.sh.')
    return (f'WARNING: the Google Drive sign-in expires on {expires:%a %Y-%m-%d %H:%M} '
            f'(in {left.total_seconds()/3600:.0f} hours). Renew it soon in a terminal with fzbackup-renew-gdrive.sh.')


def is_auth_problem(res: subprocess.CompletedProcess) -> bool:
    output = (res.stderr or '') + (res.stdout or '')
    return any(sign.lower() in output.lower() for sign in AUTH_SIGNS)


def offsite_db_backups(settings: dict) -> dict:
    """Return {backup name: {'size', 'snapshots': [short ids]}} for every database
    backup in any off-site snapshot."""
    res = restic(settings, ['find', '--json', DB_BACKUP_PATTERN])
    found = {}
    if res.returncode != 0:
        return found
    for snapshot in json.loads(res.stdout or '[]'):
        for match in snapshot.get('matches', []):
            name = os.path.basename(match['path'])
            entry = found.setdefault(name, {'size': match.get('size', 0), 'path': match['path'], 'snapshots': []})
            entry['snapshots'].append(snapshot['snapshot'][:8])
    return found


def write_status(settings: dict, ok: bool, message: str, auth_expired: bool = False):
    """Write the status file for the Backups page. Never fails the backup itself."""
    status = {
        'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'ok': ok,
        'message': message,
        'auth_expired': auth_expired,
        'repository': settings['restic_repository'],
        'signin_renewed': None,
        'signin_expires': None,
        'snapshots': [],
        'backups': {},
    }
    renewed, expires = signin_times(settings)
    if expires is not None:
        status['signin_renewed'] = renewed.strftime('%Y-%m-%d %H:%M')
        status['signin_expires'] = expires.strftime('%Y-%m-%d %H:%M')
    if ok:
        res = restic(settings, ['snapshots', '--json', '--tag', TAG])
        if res.returncode == 0:
            status['snapshots'] = [{'id': s['short_id'], 'time': s['time'][:16].replace('T', ' ')}
                                   for s in json.loads(res.stdout or '[]')]
        status['backups'] = offsite_db_backups(settings)
    else:
        # Keep the last known lists, so the page still shows what is off-site.
        try:
            with open(settings['offsite_status_file']) as f:
                previous = json.load(f)
            status['snapshots'] = previous.get('snapshots', [])
            status['backups'] = previous.get('backups', {})
            status['last_ok_time'] = previous.get('time') if previous.get('ok') else previous.get('last_ok_time')
        except (OSError, ValueError):
            pass
    try:
        tmp = settings['offsite_status_file'] + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(status, f, indent=1)
        os.replace(tmp, settings['offsite_status_file'])
    except OSError as e:
        print(f'Note: could not write the status file {settings["offsite_status_file"]}: {e}')


def explain_failure(settings: dict, what: str, res: subprocess.CompletedProcess) -> int:
    """Report a failed restic call. Returns the exit code to use."""
    print(f'FAIL: {what} (exit code {res.returncode}).')
    output = (res.stderr or '') + (res.stdout or '')
    print(output.strip()[-2000:])
    write_status(settings, False, f'{what} failed', is_auth_problem(res))
    if is_auth_problem(res):
        print(f'\n{SIGNIN_EXPIRED_SENTENCE} Renew it in a terminal with:\n'
              '  fzbackup-renew-gdrive.sh\n'
              'which signs in again and then runs the off-site copy.')
        return EXIT_SIGNIN_EXPIRED
    return EXIT_FAILED


def record_signin(settings: dict):
    """Note the time of a renewed Google sign-in, for the expiry warnings."""
    try:
        os.makedirs(os.path.dirname(settings['signin_date_file']), exist_ok=True)
        with open(settings['signin_date_file'], 'w') as f:
            f.write(datetime.now().strftime('%Y-%m-%d %H:%M') + '\n')
    except OSError as e:
        print(f'Note: could not record the sign-in time in {settings["signin_date_file"]}: {e}')
        return
    renewed, expires = signin_times(settings)
    if expires is not None:
        print(f'Recorded the renewed Google sign-in. It lasts until {expires:%a %Y-%m-%d %H:%M}.')


def check_signin(settings: dict, quiet: bool) -> int:
    """Open the repository (this needs the Google sign-in). Returns the exit code."""
    if not quiet:
        print(f'Checking that {settings["restic_repository"]} can be reached...')
    res = restic(settings, ['cat', 'config'], timeout=120)
    if res.returncode != 0:
        return explain_failure(settings, 'opening the off-site repository', res)
    if not quiet:
        print('Off-site repository reachable, Google Drive sign-in OK.')
    return 0


def check_setup(settings: dict) -> bool:
    ok = True
    if not os.path.isfile(settings['restic_password_file']):
        print(f'FAIL: no restic password file at {settings["restic_password_file"]}.')
        ok = False
    if not os.path.isdir(settings['offsite_source']):
        print(f'FAIL: nothing to back up, {settings["offsite_source"]} does not exist.')
        ok = False
    if not ok:
        print('See core/fzbackup/README.md, "Setting up encrypted off-site backups".')
        write_status(settings, False, 'off-site backup is not set up (see core/fzbackup/README.md)')
    return ok


def main():
    parser = argparse.ArgumentParser(
        description='Make an encrypted off-site copy of ~/.formalizer/archive with restic.')
    parser.add_argument('--no-forget', action='store_true',
                        help='do not thin out old off-site snapshots this time')
    parser.add_argument('-q', '--quiet', action='store_true',
                        help='only print problems (for cron)')
    parser.add_argument('--signed-in', action='store_true',
                        help='record that the Google sign-in was just renewed (fzbackup-renew-gdrive.sh '
                             'does this), then make the off-site copy')
    parser.add_argument('--check', action='store_true',
                        help='only check that the repository can be reached (the Google sign-in); '
                             'exit code 2 if the sign-in has expired')
    args = parser.parse_args()

    settings = load_settings()
    if not args.quiet:
        print(f'Off-site backup of {settings["offsite_source"]} to {settings["restic_repository"]}')
    if args.signed_in:
        record_signin(settings)
    if not check_setup(settings):
        sys.exit(EXIT_FAILED)
    warning = signin_warning(settings)
    if warning:
        print(warning)

    if args.check:
        sys.exit(check_signin(settings, args.quiet))

    res = restic(settings, ['backup', '--tag', TAG, settings['offsite_source']])
    if res.returncode != 0:
        sys.exit(explain_failure(settings, 'restic backup', res))
    if not args.quiet:
        # The last lines of restic's report: files, data added, snapshot ID.
        print('\n'.join(l for l in res.stdout.splitlines()
                        if l.startswith(('Files:', 'Added to the repo', 'snapshot'))))

    if not args.no_forget:
        res = restic(settings, ['forget', '--tag', TAG, '--prune'] + FORGET_POLICY)
        if res.returncode != 0:
            sys.exit(explain_failure(settings, 'restic forget/prune', res))
        if not args.quiet:
            removed = [l for l in res.stdout.splitlines() if l.startswith('remove ')]
            print(f'Thinned out old snapshots: {removed[0] if removed else "nothing to remove"}')

    write_status(settings, True, 'off-site backup done')
    if not args.quiet:
        print(f'Off-site backup done at {datetime.now():%Y-%m-%d %H:%M}.')


if __name__ == '__main__':
    main()
