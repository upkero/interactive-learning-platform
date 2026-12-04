# Production widget host

## Updating an existing deployment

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

3. If the check succeeds, run `./infra/deploy.sh`. If the bind-mounted proxy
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
Keep this directive when adapting the proxy to your domains. After deployment,
check that the live app responds with the header on `/`, app document routes
served by the release, and the proxy's `/metrics` 404.

```bash
curl -sS -D - -o /dev/null https://app.grasp.example/
curl -sS -D - -o /dev/null https://app.grasp.example/metrics
```

The widget-host origin settings prepare the static host while the production
app continues to block all frames. Before lifting the block, review the
effective headers and the widget origin's routes and redirects on the real app
behind a production-like proxy. Verify that a normal code widget renders and
that the network and frame navigation restrictions hold in Chromium, Firefox,
and WebKit, including transitions and redirects on the trusted widget origin.
Use the reviewed configuration on that app page for widget-render acceptance.

## Enable declarative widgets after acceptance

Stage the release with migration `0012` and the default
`WIDGET_ROLLOUT_FORMAT=react-esm`. Existing ESM widgets have a static
representation on production material pages. Use a staged JSON v2 fixture for
browser acceptance before enabling the generator.

Once the deadline checks pass on the target stage in all three engines, add
only the exact host origin to the app proxy's `frame-src`. Verify the public
GET responses for a published material and the widget's `host.html` through the
TLS terminator. Check that the host allows only the intended parent and reject
navigation and redirects to other origins in the acceptance run.

For the first production deployment with an empty widget library, copy the
following settings from `backend/.env.example` into `backend/.env` and leave
the optional Compose `seed` profile disabled. It installs ESM demos.

```dotenv
WIDGET_ROLLOUT_FORMAT=grasp-json
WIDGET_HOST_ORIGIN=https://widgets.grasp.example
```

In the HTTPS app server block in `infra/nginx/grasp.conf`, set the directive below
using the same exact HTTPS origin as `WIDGET_HOST_ORIGIN`.

```nginx
add_header Content-Security-Policy "frame-src https://widgets.grasp.example" always;
```

Compose uses the format for both the material viewer and Celery codegen. Stop
the generation worker for the switch, apply the proxy configuration and
start the frontend and widget host. Verify a staged JSON v2 widget and a
previously published ESM material, then start the worker with the same
configuration. Record the deployed image SHA, the widget-host artifact
digest and the screenshot evidence from `/run` and the material page.

For rollback after JSON widgets have been written, set the format to
`react-esm`, restore the restrictive frame policy and keep migration
`0012` applied. Published JSON artifacts remain stored and can use the
static material fallback while the viewer is disabled. A schema downgrade
refuses to proceed while any JSON v2 artifact exists. Validate any full
database restore against the pre-release backup in a separate environment.

The `widget-isolation` CI job also runs the built material page through an
Nginx simulation. It loads the production app and widget virtual servers
with loopback upstreams, its own TLS certificate and the exact loopback
widget origin in `frame-src`. The app and host headers, widget deadlines and
redirects are checked on that simulation. Record the real DNS, TLS
terminator and headers when a deployment becomes available.

The simulated stage seeds a published material in an isolated PostgreSQL
database and reads it through the real API and Nginx after logging in. The
deadline tests run a bounded workload on the selected Worker and check the
visible fallback while the page and its neighboring widget still respond.
The sandbox job captures a reference PNG through the real `/run` endpoint.
Browser CI compares the fixed-size vector scene and the immutable host
assets against that reference.
