# React + TypeScript + Vite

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

Workspace route guards are not implemented yet. Hiding a navigation link is
not a security boundary; future protected APIs must enforce authorization on
the backend.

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
