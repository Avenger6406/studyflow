#!/bin/sh
# Bring the database schema up to date, then hand over to the server (PID 1 gets signals).
set -eu
alembic -c /app/alembic.ini upgrade head
exec "$@"
