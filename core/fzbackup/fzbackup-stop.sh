#! /bin/bash
# fzbackup-stop.sh
# Randal A. Koene, 20261128
#
# Stop a running web backup (fzbackup-mirror-to-github.sh). Used by the Stop
# button of the backup page (fzbackup-from-web-cgi.py?action=stop), which runs
# it as the Formalizer user through fzserverpq (CGIbg_run_as_user). It also
# works from a terminal.
#
# Only the backup script and the processes it started are stopped, deepest
# first (bash runs the script's stop handler only once its current child has
# ended). The script then prints "RESULT: STOPPED in step n" and writes its
# done signal, so the page shows the outcome.

pidfile=/var/www/webdata/formalizer/fzbackup-web.pid
outfile=/var/www/webdata/formalizer/fzbackup-mirror-to-github.out

if [ ! -f $pidfile ]; then
	echo "No web backup is running (no $pidfile)."
	exit 0
fi

pid=$(cut -d' ' -f1 $pidfile)
if ! [[ "$pid" =~ ^[0-9]+$ ]] || ! grep -q "fzbackup-mirror-to-github" /proc/$pid/cmdline 2>/dev/null; then
	echo "The web backup recorded in $pidfile (PID $pid) is not running."
	rm -f $pidfile
	exit 0
fi

# stop_tree <pid>: stop the children of <pid> (recursively, deepest first), then <pid>.
stop_tree() {
	local child
	for child in $(pgrep -P $1); do
		stop_tree $child
	done
	kill -TERM $1 2>/dev/null
}

echo "Stopping the web backup (PID $pid) and the processes it started."
for child in $(pgrep -P $pid); do
	stop_tree $child
done
kill -TERM $pid 2>/dev/null

clean_up() {
	# A database dump that was interrupted is left under its hidden temporary name.
	rm -f $HOME/.formalizer/archive/postgres/.partial-formalizer-postgres-backup-*.gz
	# fzdaily.sh writes its "done today" stamp before it runs the daily operations.
	# If those were interrupted (step 1), remove the stamp so that the next cron run
	# (fzdaily.sh at 7:31, 13:31, 19:31) carries them out again today.
	laststep=$(grep -o '^=== STEP [0-9]*' $outfile 2>/dev/null | tail -1 | grep -o '[0-9]*$')
	if [ "$laststep" = "1" ]; then
		rm -f $HOME/.formalizer/fzdaily.stamp
		echo "The daily operations were interrupted; they will run again at the next cron run."
	fi
}

# Give it up to 10 seconds to print its result and write its done signal.
for i in $(seq 10); do
	sleep 1
	if [ ! -d /proc/$pid ]; then
		clean_up
		echo "Stopped."
		exit 0
	fi
done

echo "The backup script did not end within 10 seconds; stopping it with KILL."
kill -KILL $pid 2>/dev/null
rm -f $pidfile
clean_up
exit 1
