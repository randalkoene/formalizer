#! /bin/bash
# fzbackup-renew-gdrive.sh
# Randal A. Koene, 20261205
#
# Renew the Google Drive sign-in that the encrypted off-site backup uses
# (restic through the rclone remote gdrive), record when it was renewed, and
# make the off-site copy right away. Run it in a terminal: rclone asks three
# questions and opens a browser to sign in.
#
# While the Google OAuth app is in "Testing", Google ends the sign-in after
# 7 days, so this is needed every week until the app is published (see
# core/fzbackup/README.md, "Setting up encrypted off-site backups", step 2).
# fzbackup-offsite.py warns a day ahead, and the web backup stops before
# doing anything when the sign-in has expired.
#
# Usage: fzbackup-renew-gdrive.sh [remote]     (default remote: gdrive)

remote="${1:-gdrive}"

if [ "$1" = "-h" ] || [ "$1" = "--help" ]; then
	sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'
	exit 0
fi

cat <<INFO
Renewing the Google Drive sign-in of the rclone remote "$remote:".

rclone asks three questions. Answer them like this:

  Already have a token - refresh?       y
  Use auto config?                      y
      A browser opens. Sign in with the Google account that holds the
      backups. At "Google hasn't verified this app": Advanced, Go to (app
      name), then Allow (or Continue).
  Configure this as a team drive?       n

INFO

if ! rclone config reconnect "$remote:"; then
	echo ""
	echo "FAILED: rclone could not renew the sign-in. Nothing was changed in the backups."
	exit 1
fi

echo ""
echo "Checking the sign-in..."
if ! rclone lsd "$remote:" > /dev/null; then
	echo "FAILED: rclone still cannot reach Google Drive with the remote \"$remote:\"."
	exit 1
fi
echo "Sign-in OK."
echo ""

fzbackup-offsite.py --signed-in
rc=$?

echo ""
if [ $rc -eq 0 ]; then
	echo "Done. If a web backup stopped because the sign-in had expired, run it again"
	echo "(the DayWiz button, or the \"Run the backup again\" button on its page)."
else
	echo "The sign-in was renewed, but the off-site copy failed (see above)."
fi
exit $rc
