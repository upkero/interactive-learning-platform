# Production deployment

## Shared VPS with portfolio Caddy

The portfolio stack owns ports 80 and 443 and provides the private Docker
network `upkero_grasp_edge`. Point `ilp.upkero.com`, `files.ilp.upkero.com` and
`widgets.ilp.upkero.com` at that VPS. Caddy terminates HTTPS and forwards these
names to the Grasp Nginx gateway at `grasp-gateway:80`. Grafana stays on the
Grasp network.

### Automatic production deployment

The CI job `deploy-production` runs for pushes to `main` after the four
images have been published and the end-to-end checks pass. The `production`
GitHub environment is restricted to `main`. It supplies `ILP_DEPLOY_HOST`,
`ILP_DEPLOY_KEY` and `ILP_DEPLOY_KNOWN_HOSTS`.

The VPS uses a dedicated forced-command SSH key and
`/home/deploy/upkero/ilp/deploy-from-ci`, installed from
`infra/deploy-from-ci.sh` outside the checkout. The command accepts only
`deploy <main-sha>`. It serializes deployments and checks the XFS mount before
pulling and starting containers. PostgreSQL backups from upgrades are stored
in `/home/deploy/upkero/ilp/backups/`. The `active-sha` file is written only
after the API, worker and public routes pass their checks. A failed migration
or health check needs operator review before retrying or rolling back.

The VPS checkout links its ignored `backend/.env` and
`infra/license/minio.license` to protected files kept outside the checkout.
Production uses `SOLVER_PIPELINE=real`, secure cookies, and external LLM
credentials. Follow the staged JSON v2 instructions below when enabling
generated widgets.

### Manual deployment and checks

Prepare GHCR access, the MinIO license and its [XFS data directory](../docs/minio-xfs.md).
Use these domain settings in the existing `backend/.env`:

```dotenv
PUBLIC_APP_URL=https://ilp.upkero.com
AUTH_COOKIE_SECURE=true
S3_PUBLIC_ENDPOINT_URL=https://files.ilp.upkero.com
WIDGET_APP_ORIGIN=https://ilp.upkero.com
WIDGET_PARENT_ORIGINS=https://ilp.upkero.com
GF_SERVER_ROOT_URL=http://grafana:3000/
```

Confirm the portfolio network exists and choose the SHA of the four images
published by CI. From the repository root, run:

```bash
docker network inspect upkero_grasp_edge >/dev/null
export IMAGE_TAG='<commit-sha>'
./infra/deploy.sh --vps
```

Use the same three files for follow-up Compose commands. Recreate Nginx to
load an updated bind-mounted gateway config.

```bash
compose=(docker compose --env-file backend/.env -f infra/compose.yml -f infra/compose.prod.yml -f infra/compose.vps.yml)
"${compose[@]}" up -d --no-deps --force-recreate nginx
"${compose[@]}" ps
"${compose[@]}" exec -T api python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/health/ready", timeout=5).read().decode())'
curl -fsS -o /dev/null https://ilp.upkero.com/en/login
curl -fsS -o /dev/null https://widgets.ilp.upkero.com/host.html
```

Verify a real document upload and follow one signed file URL on
`files.ilp.upkero.com`. For the staged JSON v2 rollout below, keep using these
three files and set `WIDGET_HOST_ORIGIN=https://widgets.ilp.upkero.com`. The VPS
gateway already permits this exact origin in `frame-src`. After the browser
smoke test, set `SOLVER_SYNTH_ENABLED=true` before restarting the worker.

## Preparing standalone production configuration

1. Add both settings to the VPS's existing `backend/.env` before running
   `infra/deploy.sh`. Replace `app.grasp.example` with the HTTPS app origin
   configured in DNS, the Nginx app server, and its TLS certificate.

   ```dotenv
   WIDGET_APP_ORIGIN=https://app.grasp.example
   WIDGET_PARENT_ORIGINS=https://app.grasp.example
   ```

   Use lowercase hostnames and omit default ports, paths, trailing slashes,
   queries, fragments, and spaces. Include the port for non-default HTTPS
   ports, for example `https://app.grasp.example:8443`. Compose passes these
   values to widget-host as `APP_ORIGIN` and `VITE_PARENT_ORIGINS`. The host's
   CSP permits only `APP_ORIGIN` in `frame-ancestors`, so the comma-separated
   message allowlist must include it.

2. Set `IMAGE_TAG` to the commit SHA published by CI. From the repository root,
   check the merged Compose configuration with the existing environment file.
   `config --quiet` validates Compose without printing resolved secrets.

   ```bash
   export IMAGE_TAG='<commit-sha>'
   docker compose --env-file backend/.env \
     -f infra/compose.yml -f infra/compose.prod.yml config --quiet
   ```

3. For an update that keeps the current rollout format, run `./infra/deploy.sh`
   after the check succeeds. For the first JSON v2 rollout, follow the staged
   procedure below. If the bind-mounted proxy
   config changed during the upgrade, recreate the Nginx container to load
   the updated file.

   ```bash
   docker compose --env-file backend/.env \
     -f infra/compose.yml -f infra/compose.prod.yml \
     up -d --no-deps --force-recreate nginx
   ```

## Production iframe policy

The production app server in `infra/nginx/grasp.conf` sends
`Content-Security-Policy: frame-src 'none'`, including on error responses.
Keep this directive until the JSON v2 rollout is ready. With framing disabled,
check that the live app responds with the header on `/`, app document routes
served by the release, and the proxy's `/metrics` 404.

```bash
curl -sS -D - -o /dev/null https://app.grasp.example/
curl -sS -D - -o /dev/null https://app.grasp.example/metrics
```

The widget-host origin settings prepare the static host while the production
app continues to block all frames. During the staged rollout, review the
effective headers and the widget origin's routes and redirects through the
real proxy before starting generation. Verify that a normal code widget renders and
that the network and frame navigation restrictions hold in Chromium, Firefox,
and WebKit, including transitions and redirects on the trusted widget origin.
Use the reviewed configuration on that app page for widget-render acceptance.

## First JSON v2 rollout

Run these commands from the repository root in Bash. Prepare the production
environment, certificates, and XFS storage as described above. Set
`WIDGET_APP_ORIGIN` and `WIDGET_PARENT_ORIGINS` before invoking Compose.
Keep the optional `seed` profile disabled so the widget library starts empty.

1. Select the image tag published by CI. Pause any existing generation worker
   and scheduler before changing the rollout configuration.

   ```bash
   export IMAGE_TAG='<commit-sha>'
   compose=(docker compose --env-file backend/.env -f infra/compose.yml -f infra/compose.prod.yml)
   "${compose[@]}" stop worker beat
   ```

2. Set both variables in `backend/.env` and replace the example origin with the
   widget host’s exact HTTPS origin.

   ```dotenv
   WIDGET_ROLLOUT_FORMAT=grasp-json
   WIDGET_HOST_ORIGIN=https://widgets.grasp.example
   ```

   Update the existing directive in the HTTPS app server block in
   `infra/nginx/grasp.conf` with that same widget origin.

   ```nginx
   add_header Content-Security-Policy "frame-src https://widgets.grasp.example" always;
   ```

3. Bring up the services used by the smoke check. The API dependency chain
   applies migration `0012`. Recreate Nginx to apply the mounted configuration.

   ```bash
   "${compose[@]}" config --quiet
   "${compose[@]}" pull
   "${compose[@]}" up -d api frontend widget-host sandbox grafana
   "${compose[@]}" up -d --no-deps --force-recreate nginx
   ```

4. With generation still stopped, verify that the API is live and that the
   public endpoints use the expected TLS certificates and CSP headers. Use
   your actual origins in the commands.

   ```bash
   "${compose[@]}" exec -T api python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/health/live", timeout=5).read().decode())'
   curl -fsS -D - -o /dev/null https://app.grasp.example/en/login
   curl -fsS -D - -o /dev/null https://widgets.grasp.example/host.html
   ```

   Check that the app's `frame-src` permits only the widget host and the host's
   `frame-ancestors` permits only the app. For the browser smoke on an empty
   first deployment, use a separate acceptance database with a published JSON
   v2 material and the same release and origin policy. The [CI simulation
   below](#nginx-acceptance-simulation) shows how the fixture is provisioned
   without starting generation or adding demo data to the production library.
   Check rendering, interaction, the deadline, and blocking of navigation or
   redirects to other origins in Chromium, Firefox, and WebKit. Where an
   older ESM material exists, check its static representation. Record the
   image SHA, widget-host artifact digest, and screenshots from `/run` and Э6.

5. Start generation and the remaining monitoring services with the verified
   configuration after the smoke checks pass.

   ```bash
   "${compose[@]}" up -d worker beat prometheus loki promtail
   ```

   Compose passes the same rollout format to Э6 and Celery codegen.
   `deploy.sh` starts the whole stack, including generation. Use the staged
   commands above when enabling the format for the first time.

### Rollback

Stop the worker and scheduler first. Set `WIDGET_ROLLOUT_FORMAT=react-esm`,
restore `frame-src 'none'`, and keep migration `0012` applied so published JSON
artifacts retain their data and can show a static fallback.

```bash
"${compose[@]}" stop worker beat
# Apply the environment and Nginx changes above, then recreate the viewers.
"${compose[@]}" up -d --no-deps frontend
"${compose[@]}" up -d --no-deps --force-recreate nginx
```

Leave generation paused until the team explicitly chooses a supported format.
Starting the worker with `react-esm` creates ESM entries in the library.
Migration `0012` refuses to downgrade while any JSON v2 program exists.
Validate any full database restore against the pre-release backup in a
separate environment.

## Nginx acceptance simulation

The `widget-isolation` CI job runs the built material page through an
Nginx simulation. It loads the production app and widget virtual servers
with loopback upstreams, its own TLS certificate and the exact loopback
widget origin in `frame-src`. The app and host headers, widget deadlines and
redirects are checked on that simulation. Record the real DNS, TLS
terminator and headers when a deployment becomes available.

The simulated stage runs `tests.support.seed_widget_stage` with
`frontend/tests/integration/fixtures/widget-stage.json` against its isolated
PostgreSQL database and reads it through the real API and Nginx after logging in. The
deadline tests run a bounded workload on the selected Worker and check the
visible fallback while the page and its neighboring widget still respond.
The sandbox job captures a reference PNG through the real `/run` endpoint.
Browser CI compares the fixed-size vector scene and the immutable host
assets against that reference.
