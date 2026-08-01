#!/bin/sh
# Entrypoint for the bot container.
#
# Runs as root very briefly on container start so it can fix ownership
# of the persistent data paths (storage/, logs/) to the non-root
# 'appuser' the app actually runs as. This step is what makes a Railway
# Volume work correctly: Railway (like plain Docker) always mounts
# volumes owned by root, so without this step a container running as a
# non-root user would get "Permission Denied" the first time it tried
# to write the SQLite database or a downloaded file to the mounted
# path. See https://docs.railway.com/reference/volumes.
#
# After fixing ownership, privileges are dropped via `gosu` and the
# real process (the CMD passed as "$@") replaces this shell entirely
# (`exec`), so the app still ends up running as 'appuser', not root,
# and correctly receives OS signals (SIGTERM on redeploy/restart) as
# PID 1 would.
set -e

mkdir -p storage/tmp logs
chown -R appuser:appuser storage logs

exec gosu appuser "$@"
