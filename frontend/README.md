# React + TypeScript + Vite

## Authenticated workspace and saved analysis history

The protected workspace includes `/dashboard`, `/analyze`, `/results`,
`/recommendations`, `/interview`, `/history`, and `/history/:analysisId`.
The dashboard and history screens read only the signed-in user's paginated
analysis API. Saving is optional and unchecked by default on the analysis form.
Saved reports display the versioned result snapshot returned by the backend;
opening one does not upload a resume or run matching again. Recommendations and
interview generation from a saved report remain unavailable because the API
does not retain the source resume or job description.

History uses the API's server pagination and offers deletion only after an
accessible confirmation. The backend owns authentication, CSRF validation,
ownership checks, and deletion cascades. The browser only removes a row after
the server confirms deletion.

## CareerLens AI browser authentication

The login and registration forms use the FastAPI authentication routes. The
backend holds the session in an HttpOnly cookie. The frontend keeps the CSRF
token in JavaScript memory only; it does not store credentials, user records,
or session tokens in browser storage.

The existing `.env.example` sets `VITE_API_BASE_URL=http://localhost:8000` and
documents `VITE_CSRF_HEADER_NAME=X-CSRF-Token`. Open the frontend at
`http://localhost:5173` so its hostname matches the API URL. `localhost` and
`127.0.0.1` do not share browser cookies. Vite variables are public to browser
code; never put backend passwords, signing keys, or other secrets in them.

Start the API from `backend` with
`python -m uvicorn app.main:app --reload`, then start Vite from `frontend` with
`npm run dev`. Use a synthetic account to check registration, login, refresh
session restoration, and logout. Successful registration returns to sign-in;
it does not sign the user in automatically.

Workspace routes check the current authenticated session, while every private
analysis API independently enforces authentication and ownership. These UI
guards do not replace backend authorization.

## Downloadable analysis reports

The Results page and each saved analysis detail page offer a **Download PDF**
action. The small export dialog previews the report contents and lets the user
explicitly opt in to one available recommendation result. Saved analyses with
multiple recommendation versions allow choosing which version to include.

PDFs are rendered locally in the browser with `@react-pdf/renderer`. The
renderer and report document are dynamically imported only when a download is
requested, so the initial application bundle does not load the PDF engine. The
report uses A4 portrait pages, searchable text, page numbers and embedded static
Inter fonts. The bundled Inter TTF files are licensed under SIL Open Font
License 1.1; see `src/assets/fonts/OFL-Inter.txt`.

Exports use only the selected analysis response and, when chosen, its own
recommendation data. They include available scores, skill classifications,
skill-gap notes, scoring metadata and recommendations. They never include a
resume file, extracted resume text, job description, interview answers, session
tokens or database identifiers. PDF contents are not uploaded or stored in
browser storage. A temporary browser object URL is revoked after download.

Semantic similarity is labeled as raw cosine similarity on the -1 to 1 scale,
not as a probability or percentage. Missing values are shown as unavailable;
zero remains zero. The report explains that its score is an alignment estimate,
not an official ATS score or hiring prediction.

The embedded Inter font covers common Latin and Latin-extended text and the
expected technical punctuation. Like any single font, its glyph coverage is not
universal; emoji and unsupported scripts may not render as intended. Long
reports automatically flow across pages, but the visual appearance can vary
slightly with browser and PDF-reader behavior.

Vite reads `VITE_API_BASE_URL`, `VITE_CSRF_HEADER_NAME`, `VITE_API_TIMEOUT_MS`,
and the optional `VITE_INTERVIEW_TIMEOUT_MS` documented in `.env.example`.
These variables are public frontend configuration; never place secrets in
them. For local development, keep the frontend and API on the same hostname
alias (`localhost` or `127.0.0.1`) so browser cookies are sent consistently.

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend updating the configuration to enable type-aware lint rules:

```js
export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...

      // Remove tseslint.configs.recommended and replace with this
      tseslint.configs.recommendedTypeChecked,
      // Alternatively, use this for stricter rules
      tseslint.configs.strictTypeChecked,
      // Optionally, add this for stylistic rules
      tseslint.configs.stylisticTypeChecked,

      // Other configs...
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])

```

You can also install [eslint-plugin-react-x](https://npmx.dev/package/eslint-plugin-react-x) and [eslint-plugin-react-dom](https://npmx.dev/package/eslint-plugin-react-dom) for React-specific lint rules:

```js
// eslint.config.js
import reactX from 'eslint-plugin-react-x'
import reactDom from 'eslint-plugin-react-dom'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...
      // Enable lint rules for React
      reactX.configs['recommended-typescript'],
      // Enable lint rules for React DOM
      reactDom.configs.recommended,
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])

```
