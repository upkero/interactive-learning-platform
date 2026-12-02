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
