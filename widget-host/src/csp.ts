/** Shared by nginx and the sandbox server. The argument must be a trusted origin. */
export function widgetHostCsp(appOrigin: string): string {
  if (appOrigin !== "${APP_ORIGIN}") {
    const parsed = new URL(appOrigin);
    if (!["http:", "https:"].includes(parsed.protocol) || parsed.origin !== appOrigin) {
      throw new Error("APP_ORIGIN must be an HTTP(S) origin");
    }
  }
  return `default-src 'none'; script-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src data: blob:; connect-src 'none'; frame-ancestors ${appOrigin}; base-uri 'none'; form-action 'none'`;
}

export function nginxConfig(): string {
  return `server {
    listen 80;
    root /usr/share/nginx/html;
    location = /host.html {
        add_header Content-Security-Policy "${widgetHostCsp("${APP_ORIGIN}")}" always;
        add_header X-Content-Type-Options "nosniff" always;
        add_header Referrer-Policy "no-referrer" always;
        add_header Cache-Control "no-cache" always;
    }
    location = /assets/config.js {
        add_header Access-Control-Allow-Origin "*" always;
        add_header X-Content-Type-Options "nosniff" always;
        add_header Cache-Control "no-store" always;
    }
    location /assets/ {
        add_header Access-Control-Allow-Origin "*" always;
        add_header X-Content-Type-Options "nosniff" always;
        add_header Cache-Control "public, max-age=31536000, immutable" always;
    }
    location / { return 404; }
}
`;
}
