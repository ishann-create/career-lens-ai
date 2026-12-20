# Vercel frontend deployment

The React/Vite frontend is configured to deploy from the `frontend/` directory.
`frontend/vercel.json` proxies browser requests under `/api/` to the Render
backend at `https://career-lens-ai-lvyb.onrender.com`, preserving the `/api/`
prefix. Other paths fall back to `/index.html` for React Router deep links.
Vercel checks the output filesystem before applying rewrites, so existing JS,
CSS, image, font and other built static files continue to be served as files.

## Vercel project settings

Create or configure the Vercel project with:

- **Root Directory:** `frontend`
- **Framework Preset:** Vite
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **Install Command:** `npm ci`

Do not set `VITE_API_BASE_URL` for the production Vercel environment. The
Axios client uses `window.location.origin` in production by default, then the
Vercel rewrite forwards `/api/...` to the Render backend. A configured
production base URL may be used for a deliberate alternate deployment, but it
must be an absolute HTTP(S) origin with no path, credentials, query or
fragment. The client rejects localhost in production and rejects path-bearing
base URLs so API paths cannot accidentally become `/api/api/...`.

`frontend/.env.example` contains the local development setting
`VITE_API_BASE_URL=http://localhost:8000`. Keep it local; it is not the Vercel
production configuration. Vite variables are public and embedded in built
assets, so never put credentials, API keys or other secrets in them.

## Backend origin and cookies

Because the browser calls the Vercel origin and Vercel proxies API requests,
the session cookie is same-origin in the browser. Keep the backend's secure
HttpOnly cookie settings, including `AUTH_COOKIE_SECURE=true` and
`AUTH_COOKIE_SAMESITE=lax`. Keep CSRF validation enabled.

Add the exact Vercel production origin (and any deliberately used preview
origin) to the Render backend's `CORS_ALLOWED_ORIGINS` and
`CSRF_TRUSTED_ORIGINS`. Use explicit HTTPS origins; do not use a wildcard.
Preview deployments should only be trusted if they are intentionally allowed
to access real accounts and data. CORS credentials remain enabled by the
backend's existing configuration.

The configured external rewrite is:

```text
/api/:path* -> https://career-lens-ai-lvyb.onrender.com/api/:path*
```

For example, browser request `/api/v1/auth/me` reaches the backend as
`/api/v1/auth/me`; Vercel does not add a second `/api` prefix. Requests for
existing assets are handled by Vercel's filesystem routing, while a direct
navigation or refresh at a client route such as `/dashboard/analyses` returns
the SPA entry point.

## Local checks before deployment

From PowerShell in `frontend/`:

```powershell
npm ci
npm run build
npm run lint
Get-Content .\vercel.json | ConvertFrom-Json | Out-Null
```

The API client preserves local development behavior: with the example
environment file it calls the local FastAPI server at port 8000 and normalizes
`localhost`/`127.0.0.1` aliases to the page hostname for cookie consistency.
In production it defaults to the current site origin and rejects an explicit
localhost URL. Axios credentials, in-memory CSRF tokens, session-expiration
handling, request deduplication and 429 cooldown behavior remain active.

After deployment, verify the deployed site's root, a React Router deep link,
static assets, `GET /api/v1/auth/csrf`, login, an authenticated API request,
logout, uploads and PDF export. Use a synthetic account. Confirm browser
requests go to the Vercel origin and that the browser receives the configured
HttpOnly, Secure, SameSite=Lax session cookie. Never test using real user
resume content in deployment diagnostics.
