# Session 1 — Identity & Google login

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths; decisions live in
`parallel-plan-v2/DECISIONS.md` + `parallel-plan-v2/CONTRACTS.md` — **read both first**, plus
`parallel-plan/TESTING.md`.

> **Precondition:** Session 0 is merged to `main`. Its migration added `users.google_id`,
> `users.avatar_url`, made `hashed_password` nullable, and it built `UserAvatar.vue`, `useToast`,
> `UserMenu.vue`, and `FormField`'s `error` prop. If `git log` doesn't show Session 0's work or the
> migration is missing, STOP and report. **Do not create any Alembic migration** — the columns
> already exist.

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-identity -b feat/identity-google main
```
Work exclusively in `C:\Users\pipoj\PycharmProjects\papermind-wt-identity`. `npm ci` in `frontend/`;
backend venv + DB per `parallel-plan/TESTING.md`.

## Verified facts (trust)
- Auth router `backend/app/api/v1/routers/auth.py`: `/register`(34), `/token`(49),
  `/forgot-password`(63), `/reset-password`(88). Rate limits in `backend/app/core/ratelimit.py`
  (`LOGIN_RATE_LIMIT=10/min` line 32). Routers mounted in `backend/app/api/v1/routers/__init__.py`.
- Auth service `backend/app/services/auth.py`: `authenticate_user`(42-58, calls `verify_password`
  unconditionally — must guard null hash now), `register_user`(60-86), `generate_token`(150-156).
  `_is_admin_email` sets `is_admin` from `ADMIN_EMAILS`.
- `backend/app/core/security.py`: `create_access_token(subject)`(82), `verify_password`(74).
- `backend/app/schemas/auth.py`: `Token{access_token, token_type}`. `backend/app/schemas/user.py`:
  `UserProfile`(now has `avatar_url` from S0). User model has `google_id`, `avatar_url`,
  nullable `hashed_password` (S0).
- Gemini key: `backend/app/api/v1/routers/user.py` — `PUT /users/me/gemini-key`(63, validates key
  against Gemini, 422 on bad), `DELETE`(93). `has_gemini_key` boolean only; key never returned
  today. Crypto `backend/app/core/security.py`: `encrypt_secret`(51)/`decrypt_secret`(56, returns
  None if key rotated). Column `users.gemini_api_key_encrypted`.
- Frontend auth: `LoginPage.vue` (redirect via `route.query.redirect`, 401→"Invalid email or
  password"), `RegisterPage.vue` (always `router.replace('/')` — **ignores redirect**, a bug to
  fix), `AuthShell.vue` shell, `stores/auth.ts` (`login`/`register`/`applyToken`/`fetchMe`),
  `api/services.ts` `authApi`(43-81) + `usersApi`(83-96). Settings page `ProfilePage.vue` Gemini
  section lines 138-202 (masked `type=password` input 173-180, save `saveKey` 53-69, remove 71-85).
- Frontend env reads: only `import.meta.env.VITE_API_URL`. `.env`/`.env.example` in `frontend/`.

## File ownership
**Backend:** `backend/app/api/v1/routers/auth.py` (add `/google`), `backend/app/services/auth.py`
(add `authenticate_google_user` + guard null-hash login), `backend/app/schemas/auth.py` (add
`GoogleAuthRequest`), `backend/app/api/v1/routers/user.py` (add `GET /me/gemini-key` reveal),
`backend/app/schemas/user.py` (add `GeminiKeyReveal`), `backend/app/core/config.py` (add
`google_client_id`), `backend/.env.example`, `requirements.txt` (add `google-auth`).
**Frontend:** `frontend/src/pages/LoginPage.vue`, `RegisterPage.vue` (fix redirect + Google button),
`frontend/src/components/auth/**` (a `GoogleSignInButton.vue`), `frontend/src/stores/auth.ts`
(`loginWithGoogle`), `frontend/src/api/services.ts` (`authApi.google`, `usersApi.getGeminiKey`),
`frontend/src/pages/ProfilePage.vue` (Gemini reveal eye toggle — Gemini section only), `frontend/
.env` + `.env.example` (`VITE_GOOGLE_CLIENT_ID`), `frontend/env.d.ts` (declare the env var).
**Do NOT** touch the Library/Chat/Study/upload code, `access.py`, or `documents.py`.

## Tasks

### 1. Backend `POST /auth/google` (CONTRACTS C2, DECISIONS D3)
- `requirements.txt`: add `google-auth==2.35.0` (verify the version resolves; adjust + note if not).
  `pip install` it in the venv.
- `config.py`: add `google_client_id: str` via `_env_optional("GOOGLE_CLIENT_ID") or ""`. Document
  in `.env.example`.
- `schemas/auth.py`: `GoogleAuthRequest { credential: str = Field(min_length=1) }`.
- `services/auth.py`: `authenticate_google_user(session, idinfo) -> User` implementing D3 resolution
  (by `google_id`; else link by `email`, filling `avatar_url`/`full_name` if empty and setting
  `google_id`; else create with `hashed_password=None`). Also **guard `authenticate_user`**: if
  `user.hashed_password is None`, treat as invalid credentials (don't call `verify_password(None)`).
- `auth.py` router: `POST /google` (rate limit login), verify the credential with
  `google.oauth2.id_token.verify_oauth2_token(req.credential, google.auth.transport.requests.
  Request(), settings.google_client_id)` inside a thread (`asyncio.to_thread`) — it does network I/O;
  reject if `email_verified` falsy (401); if `settings.google_client_id` empty → 503. Return `Token`
  via `generate_token`. Handle `ValueError` from verification → 401 "Invalid Google credential".
- Tests (`backend/tests/api/v1/routers/`): patch `id_token.verify_oauth2_token` to return a fake
  `idinfo`; assert new-user creation, email-linking, existing-google login, `email_verified=false`
  → 401, unset client id → 503. Follow `test_auth.py` patterns.

### 2. Gemini-key reveal (CONTRACTS C3, DECISIONS D5)
- `schemas/user.py`: `GeminiKeyReveal { api_key: str | None }`.
- `user.py` router: `GET /me/gemini-key` (auth) → decrypt `current_user.gemini_api_key_encrypted`
  via `decrypt_secret`; return `{api_key: <plaintext or None>}`. Never log the plaintext.
- Test: set an encrypted key, GET returns it; no key → null.

### 3. Frontend Google sign-in
- `.env.example` + `.env`: `VITE_GOOGLE_CLIENT_ID=` (empty default); declare in `env.d.ts`.
- `GoogleSignInButton.vue`: loads `https://accounts.google.com/gsi/client` (inject the script once),
  renders the button with `VITE_GOOGLE_CLIENT_ID`, and on credential callback emits it. If the env
  var is empty, render nothing (feature-flag off) — the app must work without Google configured.
- `authApi.google(credential)` → `POST /auth/google` → `{access_token}`; `auth.loginWithGoogle`
  applies the token + `fetchMe` (mirror `login`). Add the button to `LoginPage.vue` and
  `RegisterPage.vue` under an "or" divider; on success run the same redirect logic Login uses.
- **Fix** `RegisterPage.vue:32` to honor `?redirect=` like Login does (audit finding).
- Use `useToast` for auth errors where a toast is clearer than the inline banner (keep the inline
  banner for field/validation errors).

### 4. Avatars top-right (DECISIONS D4)
S0 already built `UserAvatar` + `UserMenu` and added `User.avatar_url`. Verify the header shows the
real avatar image when present (Google users) and initials otherwise. If S0's `UserMenu` isn't
wired, wire it. (The chat header avatar is Session 4's job — don't touch chat.)

### 5. Gemini-key eye toggle (settings page)
In `ProfilePage.vue` Gemini section: add an eye/eye-off toggle next to the key field. On reveal,
lazily call `usersApi.getGeminiKey()` and show the plaintext in a read-only text input; on hide,
clear it from view. Update the surrounding copy: remove "never shown again"; state the key is
encrypted at rest and can be revealed to you. Keep Save/Remove working (Remove gets a confirm in
Session 5 — leave a `// FUTURE(S5): confirm` note, don't build it here to avoid overlap).

## Verification
Backend `pytest` green (new auth/user tests included). Frontend `npm run build` +
`npm run test:unit` green. Manually (if feasible): with `VITE_GOOGLE_CLIENT_ID` empty the button is
absent and password login is unchanged; the settings eye toggle reveals/hides the key. If you can't
obtain a real Google client id, verify the endpoint with a patched verifier and report the manual
gap — do not block.

## Definition of done
`/auth/google` + reveal endpoint shipped with tests; frontend Google button (flag-gated), redirect
fix, and key eye toggle done; builds/tests green. Commit to `feat/identity-google`; no merge to
main; no push.

## Final report
List backend endpoints added, service/schema changes, exact shared-file edits (`services.ts`,
`types/index.ts`, `.env*`, `requirements.txt`, `config.py`) with regions for merge review, any
CONTRACTS deviation, and the manual-verification gaps (Google creds).
