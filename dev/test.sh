#!/usr/bin/env bash
if [[ ${BASH_SOURCE[0]} != "$0" ]]; then
    echo "Run ./dev/test.sh directly, without source." >&2
    return 2
fi
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if [[ ${1-} == --help || ${1-} == -h ]]; then
    echo "Usage: ./dev/test.sh [pytest arguments...]"
    echo "Example: ./dev/test.sh tests/test_evaluations.py -k test_e4"
    echo "Set PG_BIN to the bin directory of a local PostgreSQL installation."
    exit 0
fi

if [[ ! -x .venv/bin/python ]]; then
    echo "Run uv sync --locked first." >&2
    exit 2
fi

find_pg_bin() {
    local dir postgres
    postgres=$(command -v postgres || true)
    for dir in "${PG_BIN:-}" /opt/homebrew/opt/postgresql@16/bin /usr/local/opt/postgresql@16/bin \
        "$(pg_config --bindir 2>/dev/null || true)" "${postgres%/*}"; do
        [[ -n $dir ]] || continue
        if [[ -x $dir/postgres && -x $dir/initdb && -x $dir/pg_ctl && -x $dir/createdb ]]; then
            printf '%s\n' "$dir"
            return 0
        fi
        [[ -z ${PG_BIN:-} ]] || break
    done
    echo "Install PostgreSQL server tools or set PG_BIN to their bin directory." >&2
    return 2
}

bin=$(find_pg_bin)
# Never inherit a developer's database, storage, broker or OAuth configuration.
for name in "${!CEDAR_@}" "${!PG@}"; do
    [[ -z $name ]] || unset "$name"
done
unset ALEMBIC_CONFIG
umask 077
# Keep the Unix socket path short on macOS. Each run owns its own directory.
work=$(mktemp -d /tmp/cedar-test.XXXXXXXX)
data="$work/data"

cleanup() {
    local status=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [[ -e $data/postmaster.pid ]]; then
        if ! "$bin/pg_ctl" -D "$data" -m fast -w stop; then
            echo "Cannot confirm PostgreSQL shutdown. Preserved $work for inspection." >&2
            exit 1
        fi
    fi
    rm -rf -- "${work:?}"
    echo "Removed temporary PostgreSQL directory $work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

echo "Creating isolated PostgreSQL in $work"
"$bin/initdb" -D "$data" --auth-local=trust --auth-host=reject -E UTF8 --locale=C >/dev/null
# The port only names a socket inside the private directory. TCP is disabled.
port=56489
"$bin/pg_ctl" -D "$data" -l "$work/postgres.log" -o "-k $work -p $port -h ''" -w start
"$bin/createdb" -h "$work" -p "$port" cedar_test

export CEDAR_TEST_DATABASE_URL="postgresql+psycopg:///cedar_test?host=$work&port=$port"
export CEDAR_DATABASE_URL="$CEDAR_TEST_DATABASE_URL"
export CEDAR_CONFIG_DIR="$work/cli"
export CEDAR_LOCAL_STORAGE_ROOT="$work/storage"
echo "Applying migrations and checking the schema..."
run_alembic() {
    if ! .venv/bin/python -m alembic "$@" >"$work/alembic.log" 2>&1; then
        cat "$work/alembic.log" >&2
        exit 1
    fi
}
run_alembic upgrade head
run_alembic check
# Copy the migrated, empty database before pytest opens any connections.
"$bin/createdb" -h "$work" -p "$port" -T cedar_test cedar_other_test
export CEDAR_TEST_OTHER_DATABASE_URL="postgresql+psycopg:///cedar_other_test?host=$work&port=$port"
.venv/bin/python -m pytest -q "$@"
