#! /bin/bash
# fzbackup-mirror-to-github.sh
# Randal A. Koene, 20210526
#
# The backup behind the web backup buttons (DayWiz, Milestones page), started
# by fzbackup-from-web-cgi.py through fzserverpq (CGIbg_run_as_user), so that
# it runs as the Formalizer user. It also works from a terminal.
#
#   0. Check that the off-site repository can be reached (Google sign-in).
#      If the sign-in has expired, stop before doing anything: renew it with
#      fzbackup-renew-gdrive.sh and run the backup again. (Any other problem
#      with the check is only a warning: the local steps are still useful.)
#   1. Daily operations (fzdaily.sh; at most once per day).
#   2. Fresh database backup (fzbackup), unless step 1 just made one.
#   3. Commit and push ~/.formalizer to GitHub.
#   4. Encrypted off-site copy of ~/.formalizer/archive (restic).
#   5. Summary.
#
# For the web page, it prints a line "=== STEP n/5 HH:MM:SS <name>" at the
# start of each step and ends with "RESULT: OK", "RESULT: FAILED in step(s) ...",
# "RESULT: SIGNIN EXPIRED ..." (nothing was done) or (when stopped by
# fzbackup-stop.sh) "RESULT: STOPPED in step n". Its PID is
# in $pidfile while it runs. A failed step does not stop the later steps.
#
# Usage: fzbackup-mirror-to-github.sh [-S <signalfile>]
#   -S  write a time stamp to <signalfile> when done (also when stopped).

now_timestamp=`date +%Y%m%d%H%M%S`
echo "$now_timestamp" > /dev/shm/fzbackup-mirror-to-github.launched

signalfile=""
if [ "$1" = "-S" ]; then
	signalfile="$2"
fi

webdata=/var/www/webdata/formalizer
pidfile=$webdata/fzbackup-web.pid
dbdir=$HOME/.formalizer/archive/postgres
numsteps=5
step=0
stepname=""
failed=""

# Show Python output (e.g. the off-site step) as it happens, not only at the end.
export PYTHONUNBUFFERED=1

echo "$$ $now_timestamp" > $pidfile 2>/dev/null

signal_done() {
	rm -f $pidfile
	if [ "$signalfile" != "" ]; then
		printf `date +%Y%m%d%H%M%S` > $signalfile
	fi
}

on_stop() {
	echo ""
	echo "RESULT: STOPPED in step $step ($stepname) at `date +%H:%M:%S`."
	signal_done
	exit 143
}
trap on_stop TERM INT

start_step() {
	step=$1
	stepname="$2"
	echo ""
	echo "=== STEP $step/$numsteps `date +%H:%M:%S` $stepname"
}

# check_step <exit code>: note a failed step.
check_step() {
	if [ "$1" != "0" ]; then
		echo "FAILED: step $step ($stepname), exit code $1."
		failed="$failed $step"
	fi
}

newest_db_backup() {
	ls -1 $dbdir 2>/dev/null | sort | tail -1
}

echo "Formalizer backup started at `date '+%Y-%m-%d %H:%M:%S'`."

# Step 0: can the off-site copy (step 4) be made? Checked first, so that an
# expired Google sign-in stops the backup at once instead of at the end.
stepname="Check the off-site sign-in"
echo ""
fzbackup-offsite.py --check
check_rc=$?
if [ $check_rc -eq 2 ]; then
	echo ""
	echo "RESULT: SIGNIN EXPIRED. Nothing was backed up. Renew the Google Drive sign-in in a terminal with fzbackup-renew-gdrive.sh, then run the backup again."
	signal_done
	exit 2
elif [ $check_rc -ne 0 ]; then
	echo "WARNING: the off-site check failed (see above). The local steps run anyway, but step 4 will probably fail."
fi

start_step 1 "Daily operations (at most once per day)"
before=$(newest_db_backup)
fzdaily.sh
check_step $?
echo "Daily operations checked."

start_step 2 "Fresh database backup"
after=$(newest_db_backup)
if [ "$after" != "$before" ]; then
	echo "The daily operations just made one: $after"
else
	fzbackup
	check_step $?
	echo "Newest database backup: $(newest_db_backup)"
fi

start_step 3 "Commit and push ~/.formalizer to GitHub"
cd $HOME/.formalizer
git add .
if git diff --cached --quiet; then
	echo "Nothing new to commit."
else
	git commit -q -m "Update for `date +%F`."
	check_step $?
fi
git push 2>&1
check_step $?

# Encrypted off-site copy of ~/.formalizer/archive (restic). Old snapshots are
# thinned out by the daily cron run, so --no-forget keeps this button fast.
# Old local backups are thinned out daily by fzbackup-prune.py (cron).
start_step 4 "Encrypted off-site copy (restic)"
fzbackup-offsite.py --no-forget
check_step $?

start_step 5 "Summary"
num_daywiz=$(ls $HOME/.formalizer/archive/daywiz_data-* 2>/dev/null | wc -l)
num_db=$(ls $dbdir | wc -l)

echo "There are $num_daywiz DayWiz JSON data backup files."
echo "There are $num_db Formalizer database backup files."
echo ""

echo "List of Database backup files:"
echo "-----------------------------"
ls $dbdir

echo ""
echo "List of DayWiz JSON data backup files:"
echo "-------------------------------------"
cd $HOME/.formalizer/archive
ls daywiz_data-* 2>/dev/null

echo ""
if [ "$failed" = "" ]; then
	echo "RESULT: OK at `date +%H:%M:%S`."
else
	echo "RESULT: FAILED in step(s)$failed."
fi

signal_done
