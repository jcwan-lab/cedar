#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

usage() {
    echo "Usage: ./dev/start.sh [--with-jobs | api | web | worker | scheduler]"
    echo "Default: API + Web. Add --with-jobs to include Worker + Scheduler."
}

if [[ $# -gt 1 ]]; then
    usage >&2
    exit 2
fi

# Only backend processes receive the local development configuration.
run_backend() {
    local env_option=--no-env-file
    if [[ -f .env.local ]]; then
        env_option=--env-file=.env.local
    fi
    exec uv run --locked "$env_option" "$@"
}

case "${1-}" in
    ""|--with-jobs)
        services=(api web)
        if [[ ${1-} == --with-jobs ]]; then
            services+=(worker scheduler)
        fi
        runner=apps/web/node_modules/.bin/concurrently
        if [[ ! -x $runner ]]; then
            echo "Install the development dependencies first: npm --prefix apps/web ci" >&2
            exit 1
        fi
        commands=()
        for service in "${services[@]}"; do
            commands+=("./dev/start.sh $service")
        done
        IFS=,
        exec "$runner" --kill-others --names "${services[*]}" "${commands[@]}"
        ;;
    api)
        run_backend uvicorn dev.navigator_api:application --factory --timeout-graceful-shutdown 5 --host 127.0.0.1 --port 8000 --reload \
            --reload-dir apps/api --reload-dir apps/mcp --reload-dir packages
        ;;
    web)
        exec npm --prefix apps/web run dev -- --host 127.0.0.1 --port 5173 --strictPort
        ;;
    worker|scheduler)
        if [[ $1 == worker ]]; then
            target='taskiq worker apps.api.workers.runtime:broker --workers 1 --ack-type when_executed'
        else
            target='taskiq scheduler apps.api.workers.runtime:scheduler'
        fi
        run_backend sh -c '
            if [ -z "${CEDAR_BROKER_URL:-}" ]; then
                echo "Set CEDAR_BROKER_URL in .env.local to your development RabbitMQ URL." >&2
                exit 2
            fi
            exec watchfiles --filter python --target-type command "$1" apps/api packages
        ' sh "$target"
        ;;
    --help|-h) usage ;;
    *) usage >&2; exit 2 ;;
esac
