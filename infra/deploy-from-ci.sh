#!/usr/bin/env bash
# Install next to the server's checkout as deploy-from-ci, outside the Git tree.
set -euo pipefail
umask 077

if [[ ! "${SSH_ORIGINAL_COMMAND:-}" =~ ^deploy\ ([0-9a-f]{40})$ ]]; then
    echo 'Expected deploy followed by a full Git SHA.' >&2
    exit 2
fi
sha=${BASH_REMATCH[1]}

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$root/repo"
exec 9>"$root/deploy.lock"
flock -w 120 9

git fetch --no-tags https://github.com/upkero/interactive-learning-platform.git refs/heads/main
main=$(git rev-parse FETCH_HEAD)
if [[ "$sha" != "$main" ]]; then
    echo "Skipping obsolete deployment for $sha. Current main is $main."
    exit 0
fi
git cat-file -e "$sha:infra/compose.vps.yml"
git cat-file -e "$sha:infra/deploy.sh"
if git cat-file -e "$sha:backend/.env" 2>/dev/null ||
   git cat-file -e "$sha:infra/license/minio.license" 2>/dev/null; then
    echo 'Release contains paths reserved for server secrets.' >&2
    exit 1
fi

[[ -s backend/.env && -s infra/license/minio.license ]]
if [[ $(findmnt -rn --mountpoint /srv/ilp/minio-data -o FSTYPE) != xfs ]]; then
    echo 'The ILP MinIO XFS image is not mounted; stopping before Compose.' >&2
    exit 1
fi
export IMAGE_TAG=$sha
export MINIO_DATA_DIR=/srv/ilp/minio-data
unset COMPOSE_FILE COMPOSE_PROJECT_NAME

previous=''
if [[ -f "$root/active-sha" ]]; then
    read -r previous < "$root/active-sha"
fi
# Configs bind-mounted into non-root containers must be readable there.
(umask 022; git checkout --detach "$sha")
compose=(docker compose --env-file backend/.env -f infra/compose.yml -f infra/compose.prod.yml -f infra/compose.vps.yml)

# Pull first. A registry error should never interrupt a running release.
"${compose[@]}" config --quiet
"${compose[@]}" pull

database=$(docker ps --all --filter label=com.docker.compose.project=grasp \
    --filter label=com.docker.compose.service=db --format '{{.ID}}')
if [[ -z "$database" ]] && { [[ -n "$previous" ]] || docker volume inspect grasp_pgdata >/dev/null 2>&1; }; then
    echo 'Existing PostgreSQL data has no database container. Restore the database service before deployment.' >&2
    exit 1
fi
if [[ -n "$database" && "$previous" != "$sha" ]]; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$database") != true ]]; then
        # Start the existing image so its data is backed up before Compose can replace it.
        docker start "$database" >/dev/null
    fi
    for attempt in {1..20}; do
        if timeout 4 docker exec "$database" sh -ec 'exec pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"'; then
            break
        fi
        if (( attempt == 20 )); then
            echo 'PostgreSQL did not come up for the pre-deployment backup.' >&2
            exit 1
        fi
        sleep 2
    done
    backup=$(mktemp --suffix=.dump "$root/backups/pre-deploy.XXXXXXXX")
    if ! timeout 300 docker exec "$database" sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$backup" ||
       [[ ! -s "$backup" ]]; then
        rm -f -- "$backup"
        echo 'PostgreSQL backup failed; stopping before migrations.' >&2
        exit 1
    fi
fi

gateway=$(docker ps --filter label=com.docker.compose.project=grasp \
    --filter label=com.docker.compose.service=nginx --format '{{.ID}}')
"${compose[@]}" up -d --no-build --pull never --remove-orphans
if [[ -n "$gateway" ]] &&
   { [[ -z "$previous" ]] || ! git diff --quiet "$previous" "$sha" -- infra/nginx/grasp.vps.conf; }; then
    "${compose[@]}" up -d --no-deps --force-recreate nginx
fi

for attempt in {1..30}; do
    if "${compose[@]}" exec -T api python -c \
        'from urllib.request import urlopen; urlopen("http://127.0.0.1:8000/health/ready", timeout=4).close()' \
        >/dev/null 2>&1 &&
       [[ -n $(docker ps --filter label=com.docker.compose.project=grasp \
            --filter label=com.docker.compose.service=worker --filter health=healthy --format '{{.ID}}') ]]; then
        break
    fi
    if (( attempt == 30 )); then
        echo 'The API or worker did not become healthy.' >&2
        "${compose[@]}" ps --all
        exit 1
    fi
    sleep 4
done

for url in https://ilp.upkero.com/en/login https://files.ilp.upkero.com/minio/health/ready \
           https://widgets.ilp.upkero.com/host.html; do
    curl --fail --silent --show-error --location --retry 5 --retry-all-errors \
        --retry-delay 4 --max-time 10 --output /dev/null "$url"
done

api_status=$(curl --silent --show-error --retry 5 --retry-all-errors --retry-delay 4 \
    --max-time 10 --output /dev/null --write-out '%{http_code}' https://ilp.upkero.com/api/v1/me)
if [[ "$api_status" != 401 ]]; then
    echo "Expected HTTP 401 from the public API without a session, got $api_status." >&2
    exit 1
fi

printf '%s\n' "$sha" > "$root/active-sha.new"
mv -f -- "$root/active-sha.new" "$root/active-sha"
echo "Deployed and verified Grasp $sha."
