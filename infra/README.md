
### Code widgets and the app CSP

The production app proxy sends `Content-Security-Policy: frame-src 'none'` on
all responses, including errors. The current frontend is a stub; code widgets
must not be enabled on a real app page until its parent-page CSP and navigation
threat model have been reviewed in the frontend story. A policy allowing the
widget origin alone is not sufficient evidence that a sandboxed frame cannot
navigate itself to an attacker-controlled destination. Production hosts replacing
`grasp.example` must keep this policy in place. Local test fixtures do not make
this deployment protection available to other development servers.
