# 01 — Web Architecture

Architecture rules for `web/`. Read before adding or changing frontend code.

> **Status:** `web/` is being **rewritten to Next.js (App Router)**. The React Router 7 + Redux + Axios code (and `web/ARCHITECTURE.md`) is **legacy**: don't extend it. New work follows this file.

---

## 1. Role: Frontend + its own BFF

```
Browser ──(same origin, httpOnly cookies)──▶ Next.js (BFF) ──(Authorization: Bearer)──▶ FastAPI
   ▲                                              │
   └──────────── SSE proxied through BFF ◀────────┘

Browser ──wss /ws/detections (same origin)──▶ Next.js rewrite ──▶ FastAPI WS /detections/ws   (live detection only, ticket auth)
```

- The browser talks **only** to Next.js. It **never** calls FastAPI and **never** sees a JWT.
- The BFF (Server Actions + Route Handlers) reads tokens from **httpOnly cookies**, adds `Authorization: Bearer <access_token>` and calls FastAPI.
- `API_URL` is **server-only**. No `NEXT_PUBLIC_*` API URL.
- **One exception: live detection.**
  - Route Handlers can't upgrade to a WebSocket, so `next.config.ts` rewrites `/ws/detections` to `${API_URL}${API_PREFIX}/detections/ws` (`beforeFiles`) and Next proxies the upgrade.
  - **No JWT reaches the browser.** The `startDetection` Server Action gets a 30 s single-use ticket from `POST /detections/tickets` through the BFF client; the client sends it as the first socket message.
  - `next.config.ts` can't import the `server-only` `lib/env.ts`, so root-`.env` parsing lives in `lib/root-env.ts`, which both import. `proxy.ts`'s matcher skips `ws/`.
  - No other WebSocket is allowed. Everything else live is SSE.
- **Docker:** `web/Dockerfile` builds Next.js `standalone`. nginx (`nginx/`) is the only published service:
  - HTTPS with a self-signed certificate for `WEB_ORIGIN`, kept in the `nginx_certs` volume (browsers allow the camera only on HTTPS or `localhost`); plain HTTP on the same port redirects to HTTPS.
  - Proxies everything to the web app, buffering off for streaming, WebSocket upgrades on.
  - Replaces `X-Forwarded-For` with the real client address, so the value the BFF forwards can't be forged.
  - The detection rewrite is fixed at build time, so `API_URL` is a build argument as well as a runtime variable.

## 2. Stack

| Concern | Choice |
|---|---|
| Framework | Next.js App Router, React 19, TypeScript (strict) |
| UI | **shadcn ecosystem only**: shadcn/ui (Radix + Tailwind CSS 4), shadcn registries (e.g. `@assistant-ui`), `sonner` toasts, `next-themes` |
| Icons | `lucide-react` only |
| Forms | `react-hook-form` + `zodResolver` (shadcn `Form`) |
| Validation | **zod** for every input and every read (§6) |
| Server state | TanStack Query (tables, reports, lists, live caches) |
| Tables | TanStack Table via the shadcn `data-table` pattern |
| Charts | Recharts via the shadcn `Chart` component |
| Client state | **zustand**: UI state and the signed-in user's non-secret profile (§7) |
| Tokens | **httpOnly cookies only**: `access_token`, `refresh_token` (§4) |
| HTTP | `fetch` inside the BFF only |
| Realtime | SSE from FastAPI, proxied by a BFF Route Handler, consumed by `events/` hooks. Only exception: the live-detection WebSocket (§1) via `partysocket` (reconnecting `WebSocket`) |
| Camera + QR | `react-webcam` (rear camera preview) + `barcode-detector`: native `BarcodeDetector` when it supports `qr_code` (Chrome on Android), else its ZXing WebAssembly ponyfill, loaded only when the camera starts (Safari/iPhone, Firefox, Mac). Reads the `video` every 500 ms |

Not allowed: Redux / redux-persist, Axios, other component kits, icon sets or chart libraries, tokens in `localStorage`, `sessionStorage` or JS-readable cookies.

## 3. Folder Structure (layered, domain-based)

Everything under `app/` is grouped by **domain**: each route group or segment is a domain with its own layers.

```
web/
├── app/
│   ├── layout.tsx                    # root: <html>, ThemeProvider, QueryProvider, Toaster
│   ├── (auth)/                       # DOMAIN (public): sign-in/, pin/; layout redirects to portal if signed in
│   ├── (protected)/                  # requires a session
│   │   ├── layout.tsx                # <Suspense> for every session read (cacheComponents)
│   │   ├── team-onboarding/          # DOMAIN: first login → reset password + set PIN; layout: <CustomSessionGate stage="onboarding">, onboarded → portal
│   │   └── (portal)/                 # layout: <CustomSessionGate stage="portal"> + app shell; needs onboarding → team-onboarding
│   │       ├── dashboard/            # briefing, live sensor tiles, alerts, growth forecast
│   │       ├── logs/                 # crab and sensor logs (tabs), export
│   │       ├── feeding/              # feeders, schedules, feed now
│   │       ├── qr-stickers/          # generate / print crab QR stickers
│   │       ├── scan/                 # scan QR → weigh/width → save crab log
│   │       ├── assistant/            # chat page (Ask AI in the top bar opens it)
│   │       ├── users/                # add users, roles, deactivate (admin)
│   │       ├── activity/             # audit trail grouped by day
│   │       └── profile/              # my profile, password, PIN, theme
│   └── api/                          # BFF Route Handlers, no UI
│       ├── [...path]/route.ts        # GET proxy for TanStack Query reads
│       ├── stream/[...path]/route.ts # SSE proxy
│       ├── assistant/chat/route.ts   # chat stream proxy
│       └── session/end/route.ts      # clears session cookies → /sign-in (render can't delete cookies)
├── components/ui/                    # shadcn-generated primitives (untouched)
├── components/custom/                # shared custom-<name>.tsx
├── api/ lib/ actions/ events/ types/ # GLOBAL versions of the domain layers (used by ≥ 2 domains)
├── hooks/                            # GLOBAL non-SSE client hooks
├── stores/                           # GLOBAL zustand UI stores
└── proxy.ts                          # Next 16 middleware: optimistic cookie check → redirect
```

### Domain layers

Every domain has `page.tsx` (plus `layout.tsx` if needed) and these folders:

| Folder / file | Holds | Rule |
|---|---|---|
| `page.tsx` | Route entry, a **Server Component**: fetches/prefetches and composes domain components | Thin, no business logic |
| `layout.tsx` | Domain shell / guard, only where needed | Guards run server-side |
| `components/` | Domain UI (`"use client"` only on interactive leaves) | Built on `@/components/ui` |
| `api/` | **Endpoint fetchers**: one `<resource>-api.ts` per FastAPI resource exporting a `<resource>Api` object, one function per endpoint (`batchApi.list(filters)`). The FastAPI path lives here and nowhere else. | `import "server-only"`; calls FastAPI through the BFF client, parses with the domain's zod schema. No UI, no cookie handling |
| `lib/` | Query keys, query options, mappers, formatters, table column defs | Pure TS; JSX only in column defs |
| `actions/` | **Server Actions** (`"use server"`) for writes | zod → domain `api/` fetcher → `ActionResult`. Never call the BFF client or write a FastAPI path directly |
| `events/` | **SSE hooks** (`use-<resource>-stream.ts`) | Open `/api/stream/...`, validate each event with zod, write into the TanStack Query cache |
| `types/` | **zod schemas** + `z.infer` types | Single source for form validation and response parsing |

- Domain layer folders never contain `page.tsx` or `route.ts`, so they're never routable.
- **"2 or more" rule:** code starts in its domain. When a second domain needs it, move it to the global folder of the same layer.
- A domain **never imports from another domain**. Promote to global first.
- Import direction: `page/layout → components → (events, lib, actions) → api → types`. Only server code (`page.tsx`, `layout.tsx`, `actions/`) imports `api/`. Global folders never import from `app/`.

## 4. Authentication (httpOnly cookies only)

| Cookie | Contents | Flags |
|---|---|---|
| `access_token` | FastAPI access JWT | `httpOnly` (always), `Secure` = `COOKIE_SECURE`, `SameSite` = `ACCESS_COOKIE_SAMESITE` (default `lax`), `Path` = `COOKIE_PATH` (default `/`), `maxAge` = `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` |
| `refresh_token` | FastAPI refresh JWT | `httpOnly` (always), `Secure` = `COOKIE_SECURE`, `SameSite` = `REFRESH_COOKIE_SAMESITE` (default `strict`), `Path` = `COOKIE_PATH`, `maxAge` = `JWT_REFRESH_TOKEN_REMEMBER_ME_DAYS` if "Keep me signed in", else `JWT_REFRESH_TOKEN_EXPIRE_DAYS` |

- Options come from the root `.env` via `lib/env.ts` (§6). `COOKIE_SECURE` defaults to `true` in production, `false` otherwise. `httpOnly` is never configurable.
- Secure cookies get the `__Host-` prefix when the path is `/`, else `__Secure-`. `SameSite=none` is rejected at startup unless `COOKIE_SECURE=true`.
- Lifetimes use the **same JWT expiry keys as FastAPI**, so a cookie never outlives or undercuts its token. The BFF never decodes JWTs.
- Tokens are written and read **only** server-side (`cookies()`) in `lib/session.ts` (`import "server-only"`).

**Flows**

1. **Sign in:** form → `signIn` Server Action → zod → `POST /auth/sign-in` → sets both cookies → returns `{ name, role, needs_onboarding }` (never tokens) → `team-onboarding` or the portal.
2. **PIN unlock:** access token missing/expired but refresh exists → `(auth)/pin`.
   - Calls `POST /auth/sign-in/pin` with the refresh token as Bearer and replaces **only the access cookie**, so the refresh cookie keeps its remember-me lifetime.
   - Greets the user from a `user_name` httpOnly cookie set at sign-in with the refresh lifetime; has a "Not you? Sign out" link.
   - A 401 without field errors (refresh rejected) clears the cookies → `/sign-in`.
   - The PIN only re-issues the access token; it is **not** a sign-in option, so `/sign-in` has no link to `/pin`.
   - Success returns to the previous page: `proxy.ts` and the BFF's 401 handling (via the `x-crabfarm-page` header the proxy sets) send users to `/pin?next=<path>`. `next` must be a same-site page, never `/api/`, `/pin` or `/sign-in`; fallback is the Dashboard.
3. **Team onboarding:** on first sign-in the user must change password and set a PIN (`PATCH /auth/change-password`, `PATCH /auth/change-pin`) before `(portal)` is reachable. The `(portal)` layout redirects un-onboarded users; the `team-onboarding` layout redirects onboarded ones away.
   *Backend:* `POST /auth/sign-in`, `POST /auth/sign-in/pin` and `GET /auth/me` return `needs_onboarding`. It turns `false` only after both password and PIN change. An admin reset (`POST /users/{user_id}/reset-credentials`) sets it back to `true`.
4. **Sign out:** global `actions/sign-out.ts` (a Server Action, so Next.js checks its Origin) calls `POST /auth/sign-out` with the refresh token (audit only; result ignored), deletes the cookies → `/sign-in`. Tokens are stateless, so nothing is revoked server-side; a copied token stays valid until expiry. Used by profile, the phone More sheet and `/pin`'s "Not you?" link. `/api/session/end` is only the internal sink for dead sessions, never user-facing sign-out.
5. **401 from FastAPI** (render, Server Action, Route Handler) is handled once, in `lib/bff/api-client.ts`: a token 401 (no field errors) on an access-token call → `/pin` if a refresh cookie exists, else `/api/session/end`. Calls with their own `bearerToken` (PIN) or unauthenticated (sign-in) handle their own 401s, because there a 401 means wrong credentials. `/api/session/end` clears cookies → `/sign-in` (render can't delete cookies; also breaks the `/sign-in` ↔ `/dashboard` loop a rejected access cookie would cause).

**Guards**
- `proxy.ts` is **optimistic only**: checks cookie existence, never decodes or trusts tokens.
  - Protected path: no access → `/pin` if refresh exists, else `/api/session/end` → `/sign-in`. `/pin` without refresh → `/api/session/end`. `/sign-in` with access → `/dashboard`, with only refresh → `/pin`.
  - So: **access expired → PIN**, **refresh expired → forced sign-out**, **`needs_onboarding` → forced onboarding** (`CustomSessionGate`). While the refresh token lives `/sign-in` is unreachable; once it expires `/pin` is.
  - `matcher` runs on **every page** except `api/`, `_next/` and static files. Only `/sign-in` and `/pin` are public, so everything under `(portal)` or `team-onboarding` is protected without being listed. A new public page must be an explicit exception in `proxy.ts`.
- Real checks are server-side: `lib/auth.ts` → `getCurrentUser()` (React `cache`, one `GET /auth/me` per request, via global `api/session-api.ts`). `CustomSessionGate` uses it in the `(portal)` and `team-onboarding` layouts for the onboarding redirect. Every FastAPI call also validates the JWT.
- With `cacheComponents`, every server read of FastAPI is per-request (the BFF client calls `connection()`), so it must sit in its own `<Suspense>`: the gate is a self-suspending **sibling** of the shell (never a wrapper), and user-dependent shell parts (sidebar user card) get their own boundary with a skeleton. This keeps layouts prerenderable and navigation instant.
- Server code that needs the user calls `getCurrentUser()`; never pass tokens or decode JWTs in the web app.
- The BFF client forwards `X-Forwarded-For`, so FastAPI's per-IP rate limit and audit see the real client.
- `app/(protected)/error.tsx` catches a FastAPI outage or 5xx during the session check (plain cause + Try again).
- Role-based UI hiding is cosmetic. FastAPI enforces permissions.

## 5. Data Flow

| Need | Path | Notes |
|---|---|---|
| **Read** | Client: TanStack Query → `GET /api/<fastapi path>` (BFF proxy) → FastAPI | Query options in domain `lib/` (`crabQueries.list(filters)`); response parsed with zod |
| **First paint** | `page.tsx` prefetches via the domain `api/` fetcher → `HydrationBoundary` | Same query keys as the client |
| **Write** | Form → domain **Server Action** → zod → `api/` fetcher → FastAPI → `ActionResult` | Then `invalidateQueries(...)` and a `sonner` toast with `message` |
| **Live** (SSE) | `events/` hook on `useEventStream` → `EventSource("/api/stream/<resource>/stream?...")` → `app/api/stream/[...path]/route.ts` → `lib/bff/stream-proxy.ts` | See SSE rules below |
| **Live detection** (Scan only) | `startDetection` → ticket; `partysocket` → `wss /ws/detections` → rewrite → FastAPI `WS /detections/ws`. Binary `[u32 frame_id][JPEG]` up, JSON `result` down | One frame in flight (next after its `result`), max 8 fps, JPEG long side ≤ 640. Each message zod-validated. Close `4001`/`4401`: new ticket + reconnect; if the action gets 401, `router.refresh()` (→ `/pin`). `1013`: back off. Nothing stored |
| **Assistant chat** | `POST /api/assistant/chat` (streaming, read with `fetch`) → `lib/bff/stream-proxy.ts` `proxyPostStream` → FastAPI SSE | `thread_id` and the visible messages in the assistant's zustand store, kept in `sessionStorage` for the tab and the signed-in user (§9). No history beyond that. A confirmed action card runs the global Feeding Server Actions with `source: 'assistant'` (§9) |

**SSE rules**
- Same origin, so cookies go automatically. The proxy accepts only paths ending in `/stream`, adds Bearer and `X-Forwarded-For`, and aborts upstream when the browser leaves.
- Failures are JSON (`401` no cookie, `404` not a stream, upstream status passed through) because `EventSource` can't follow redirects. `useEventStream` reports `closed`, calls `router.refresh()` once per outage (so the server can redirect to `/pin`), and retries after 2, 4, 8, 16, then every 30 s (reset on open), so a restarted API is picked up without a page refresh.
- Each event is validated with its zod schema. Until TanStack Query is added, hooks take an `onEvent` callback; then domain hooks write into the query cache.
- Portal-wide streams, mounted once in the portal layout (one connection for every page), feeding zustand stores:
  - `/api/stream/devices/stream` (`device.status`): the top bar's device pill treats 10 s without a `device.status` as not connected.
  - `/api/stream/dashboard/stream` (`dashboard.summary`): read by both the sidebar feeding status ("Feeding on · Next feed 1:00 AM tomorrow", "Feeding off · No feed scheduled", or "Checking schedules…" before the first event) and the Dashboard summary tiles, so they always agree.
- Water sensors at Warning or Danger: a toast on any page (again after 5 minutes, or at once on Warning → Danger), a Dashboard alert card held 30 s after the last sighting so changing readings don't flicker (**Acknowledge** with Undo hides it for that episode; a level change or new episode shows it again), and a count on the Dashboard number in the sidebar and phone tabs.

**BFF client** (`lib/bff/api-client.ts`, server-only):
- Builds `${API_URL}${API_PREFIX}${path}`, attaches the bearer token from cookies, forwards `X-Correlation-ID`.
- Parses success with `apiResponse(schema)` (zod version of `{ success, message, code, details }`).
- Parses errors into `{ detail, errors[{ field, message, type }] }`; forms map `errors[]` onto fields (`form.setError`) and show `message` as an error toast when no field matches.
- Returns `ApiResult<T>`, never throws: network failure or timeout (10 s) → `{ ok: false, status: 0, message }`; unparseable body → generic error.

**Live charts:** `events/` hooks append into the query cache (`setQueryData`) with a bounded window (last N points). Charts just read the query; components never manage socket state.

**Tables:** server-side pagination, sorting and filtering matching the API (`page`, `size`, `sort`, filters). Table state lives in **URL search params** (shareable, survives refresh).

## 6. Validation: zod on every input and every read

| Boundary | Validated by |
|---|---|
| Form input (client) | `zodResolver(schema)` |
| Server Action input | the **same** schema, `safeParse` again on the server |
| FastAPI responses | `apiResponse(DetailSchema).parse(json)` |
| SSE events | `EventSchema.safeParse(JSON.parse(e.data))`; invalid events dropped and logged |
| Search / route params | `searchParamsSchema.parse(...)` in `page.tsx` |
| Env vars | `lib/env.ts` parses at startup; code reads `env.*`, never `process.env` |

- Every env value comes from the **repo-root `.env`** (real environment variables override it), shared with FastAPI and docker compose. No `web/.env*` files. Keys: `API_URL` (FastAPI origin, e.g. `http://localhost:8000`), `API_PREFIX`, optional `WEB_ORIGIN` (its host goes into `allowedDevOrigins`, so `next dev` also answers on that LAN address), `COOKIE_SECURE`, `COOKIE_PATH`, `ACCESS_COOKIE_SAMESITE`, `REFRESH_COOKIE_SAMESITE`, and the shared JWT expiry keys (§4).
- Schemas live in domain `types/` (global once shared); types come from them (`z.infer`). Never hand-write a duplicate interface.

## 7. State Ownership

| State | Owner |
|---|---|
| Server data (anything from FastAPI) | TanStack Query cache **only** |
| Access + refresh tokens | **httpOnly cookies only**, BFF-managed |
| Signed-in profile (`name`, `email`, `role`, `needs_onboarding`) | zustand `stores/auth-store.ts`, from sign-in / `GET /auth/me`. Display only, not persisted (re-filled on load) |
| URL-worthy UI state (filters, page, tab, date range) | URL search params |
| Form state | `react-hook-form` |
| Cross-component UI state (sidebar, assistant open, live chart paused, `thread_id`) | zustand in `stores/` (domain store if used once) |
| Local UI state | `useState` |

- zustand is the only client store. It never holds tokens, passwords, PINs or FastAPI list/detail data.
- `persist` only for harmless preferences (sidebar collapsed, theme).

## 8. Rendering Rules

- Server Components by default. `"use client"` only on leaves needing state, effects, browser APIs, TanStack Query hooks or handlers.
- `cacheComponents` is on: reading `cookies()` (directly or via `getCurrentUser()`) outside `<Suspense>` is a build error. Protected routes get theirs from `(protected)/layout.tsx`; anything else that reads the session (e.g. `/pin`) wraps the reader in its own `<Suspense>` with a skeleton.
- Anything touching cookies or `API_URL` imports `"server-only"`.
- Portal domains add `loading.tsx` (skeleton) and `error.tsx` where needed. The root has `not-found.tsx`.

## 9. Mapping to the API

| Web domain | FastAPI resources and product rules |
|---|---|
| `(auth)`, `team-onboarding` | `/auth/*` |
| `dashboard` | **Growth model alert** (above the growth card; shared with `logs`, so global): `GET /forecasts/model`, then `forecast.model` events on `/api/stream/forecasts/stream`; retrain → `POST /forecasts/model-trainings`.<br>**Growth card** (own `<Suspense>`): `GET /logs/daily-summary?from=…` + `/batches`. Date range in the `growth` URL param: Last 12 months (default, per month), Last 30 days / Last 7 days (per day). Plots actual (solid) and forecast (dashed) averages weighted by log count, by batch, Weight (g) / Width (mm).<br>**Water now:** `water_sensor.reading` on `/api/stream/water-sensors/stream`; ranges and meter scales from `GET /water-sensors/thresholds` (API reads the root `.env`). Each event carries the API's Normal/Warning/Danger per sensor. After 10 s without a reading (board publishes about every 0.8 s) tiles show "No reading" with last-seen time. Sensors send no presence signal, so connection state comes from the stream and that 10 s window: Checking sensors…, Sensors connected, Sensors not connected, Live feed offline (SSE down). Lost connection → warning toast + Medium alert in Water now until it recovers, then a "reconnected" success toast. Live feed offline waits 10 s first, so the normal reconnect at access-token renewal stays silent.<br>**Water sensor updates** (own `<Suspense>`): `GET /water-sensors/logs`, latest ten 30-minute logs, one row each with its worst status, newest first, refreshed just after each :00 and :30. **See all sensor logs** opens Logs' Sensor logs tab.<br>**Summary stats:** Water in range (sensors not at Warning/Danger) from the device status stream; Crabs logged today and Next feed from `GET /dashboard/summary`, then `dashboard.summary` events (§5).<br>Briefing is preview text; the alert list shows live water alerts only. `GET /logs` fetcher and schema are global (shared with `logs`) |
| `logs` | **Crab logs tab:** `GET /logs` (`page`/`size=7`, `batch_id`, `crab_id`, `log_type` (Type: all, actual, prediction), `from`/`to` from the farm-day range, `sort=-created_at`; search takes a crab code `B1-A1`, `A1` or `B1`), `/crabs` (names), `/batches` (filter), `/users` for "Logged by" (ADMIN/DEVELOPER; STAFF see "You" or "Teammate"). Columns: crab, batch, type, width mm, weight g, logged by, when. Export CSV: Server Action paging every match (100 per call, max 5,000 rows).<br>**Table / Chart** (`view=chart`): follows **one crab** (the searched crab, else the one with the newest actual log); its **Crab** select lists only crabs with logs in the current dates and batch (`GET /logs/crab-ids`) and writes into `q`, keeping a typed batch. Weight (g) and Width (mm) each merge **Actual** (solid, filled dots) and **Forecast** (dashed, hollow dots, days after the last actual log shaded) on one axis, one point per farm day from that day's latest log (what the growth model reads), up to the crab's newest 500 logs. Type dropdown and pagination hide in chart view.<br>**Forecast 7 days** (outline, next to Export CSV; ADMIN/DEVELOPER only via `forecasts.run`, hidden for STAFF): `POST /forecasts` with `{}`. Runs in the request (milliseconds), so it only shows "Forecasting…". First reads `GET /forecasts/readiness`: only recent logs → runs at once (nothing physical; the API refuses overlaps). If crabs have only old logs, an `AlertDialog` says how old, that the forecast starts today from each crab's latest 14 logged days and saved forecasts stay, then offers Cancel, recent crabs only (if any) or all (`include_old_logs`). 201 → success toast (crabs forecast, plus how many already had one or lacked logged days) and `router.refresh()` so new rows feed the dashed line; 409 → info "Forecasts are up to date"; 400 → warning "No crab has enough logs to forecast yet"; 503 / other → error toast with the fix and "Nothing was saved." The Dashboard's growth model alert sits above the filters; while the model is missing, Forecast 7 days is disabled and points at it (`aria-describedby`).<br>**Sensor logs tab:** `GET /water-sensors/logs` (`page`/`size=7`, `sensor` from name search, `status` filter Normal/Warning/Danger, `from`/`to`), `/water-sensors/logs/status-counts` for the header. Export CSV as above, max 5,000 rows |
| `feeding` | **Feed now / Feed group:** confirm in an `AlertDialog`, then `POST /feeds` with the cage ids. Never optimistic: cages show Feeding… until the feeder confirms each on `/api/stream/feeds/stream` (`feed.status`), then Fed `<time>`; the success toast comes when the feed's last cage confirms. A reply arriving before the action returns still counts. No reply within 5 s + 1.5 s per cage → warning toast naming the cages; `invalid_command` → error toast; 409 → error "The feeder isn't connected, so nothing was fed". Schedule replies mark cages Fed too, without a toast. Open to every role.<br>**Group cards:** `GET /cages`, one card per `group_code`. Each cage's **Scheduled** switch → `PATCH /cages/{id}` (every role, optimistic, reverted on failure, Undo after turning off).<br>**Schedules card:** `GET /schedules`, groups taken from the cages. **Add schedule**, edit (same form, prefilled) and delete (ADMIN/DEVELOPER only via `schedules.manage`, hidden for STAFF) → `POST /schedules`, `PATCH /schedules/{id}`, `DELETE /schedules/{id}`; delete's Undo → `POST /schedules/{id}/restore`. Every role can use the row switch (`PATCH /schedules/{id}`, optimistic, reverted on failure, Undo after turning off) |
| `qr-stickers` | `/batches` (list, create), `/crabs` (groups and crabs per batch), `POST /crabs/sticker-downloads` before each PDF/PNG download (the file is made only on success, so the API's role check and audit decide), `GET /audit-events?action=crab.sticker_download&outcome=SUCCESS&size=5` (recent downloads: everyone's for ADMIN/DEVELOPER, own for STAFF; **See all** → `/activity?type=stickers&range=12m&result=success`, same slice so counts match) |
| `scan` | `/batches` + `/crabs`: a scanned or typed code `B<batch>-<crab>` must name an existing batch and crab, else zod rejects it (e.g. "There's no Batch 3 yet").<br>`POST /logs` (Save log): `weight_g`, `width_mm` sent exactly as typed, no unit conversion. Weight fills live from `scale.reading` on `/api/stream/scales/stream`; "Scale connected" while a reading arrived in the last 6 s; typing overrides, "Use the scale's … g" resumes.<br>`GET /logs?from=<farm day start>&size=1` (logged-today count), `GET /audit-events?action=log.create&outcome=SUCCESS&size=5` (recent logs: everyone's for ADMIN/DEVELOPER, own for STAFF).<br>**Live detection** (§5): whenever the camera is on, labelled boxes (built-in COCO model) over the video, alongside QR reading. With several cameras, a **Camera** select (listed after permission, updated on `devicechange`); the choice is remembered per device in `localStorage` (guarded), and a missing remembered camera falls back to the rear one. After a sticker is read, the status line lists what's in view.<br>**Width (mm):** the API measures the most confident box's horizontal span, scaled by the crab's 40 mm sticker when its QR is in view, else by the 12 in stand's camera settings. Frames go up at up to 1280 px so the QR is readable. Overlay labels the box `… mm wide`; status line shows the scale source and, for the sticker, the camera angle to calibrate with. A median of the last 7 widths writes into Width (mm) live after a sticker is read ("Live from the camera · steady / hold still"); typing stops it, "Use the camera's … mm" resumes.<br>Saving a log turns the camera off (the viewport remounts, stopping the webcam and closing the socket). Later: `/qr/scan` |
| `assistant` | **Chat:** `POST /api/assistant/chat` (`app/api/assistant/chat/route.ts`, zod-checked `{kind: 'question', message, thread_id}` or `{kind: 'briefing', thread_id}`) → `proxyPostStream` → FastAPI `POST /assistant/chat`, SSE piped through unbuffered, aborted upstream when the browser stops. `lib/use-assistant-chat.ts` reads the body with `fetch` (not `EventSource`, it's a POST), validates each event with zod: `thread` (id kept in `stores/assistant-store.ts` with the visible messages; **New chat** clears both), `tool` ("Reading water sensors · now…" while streaming, then a source chip per label), `token` (Markdown via `react-markdown` + `remark-gfm`), `chart` (data the assistant read, kept on the answer as `charts` and drawn after it finishes as a `custom-chart-card`: Weight / Width lines, a bar per crab, a line per water sensor with its normal band, or a meter per sensor; each card has a **Chart | Table** switch and opens as the table only when the event's `view` says so, i.e. the user asked for a table; the numbers come from the API, never from the answer's text), `proposal` (action card → the same `AlertDialog` → global `feedCages` / `setScheduleEnabled` / `setCageActive` with `source: 'assistant'`, sent as `X-Crabfarm-Source: assistant`; feeding is never optimistic: "Feed sent", the card ends "Sent to the feeder" with a link to Feeding), `suggestions` (chips under the last answer), `done`, `error` (inline cause + Try again, partial text kept). Pre-stream 401 → `router.refresh()`; 429 / 503 / network get their own inline copy. **The chat survives an expired session.** The store persists `{ownerId, threadId, messages}` to `sessionStorage` (`zustand/middleware` `persist`, key in the global `lib/assistant-chat-storage.ts`, `skipHydration` + rehydrate on mount, zod-checked with `savedChatSchema` so an older build's chat is dropped). So the chat is still there after `/pin` sends the user back, and after a reload. It belongs to one user and one tab: the page passes the signed-in user's id and `openFor(userId)` empties a chat saved by anyone else; the sign-in form removes the saved chat; closing the tab or **New chat** ends it. An answer saved mid-stream comes back as stopped. A question the expired session refused (401) is sent again by itself once the user is back from `/pin`. Charts are saved with their answer (`charts` defaults to none, so a chat saved before charts existed still loads). Only the visible chat is kept in the browser; the model's memory is still the API's in-memory thread, so after 120 idle minutes or an API restart the messages show but the assistant starts fresh. No tokens are stored.<br>**Opening briefing:** when the page mounts with an empty chat, the hook asks for a `briefing` and shows it as the first answer under "Today on the farm" (no user bubble). A chat already in the store is left alone, a briefing that stopped or failed before any text starts again on the next visit, and **New chat** gives the empty state without a new briefing. The four starter questions live in `lib/starter-questions.ts`; the first, "What should I do today?", gets the same recommendations on demand. Activity shows an **Assistant** badge on rows whose audit `source` is `assistant` (and "Started from" in the details).<br>**What it can see** (desktop card) and the phone chips: `water_sensor.reading` on `/api/stream/water-sensors/stream` through the global `useWaterSensorStream` (the Dashboard's Water now uses the same hook). All six sensors in the Dashboard order; Warning/Danger get `custom-sensor-status-badge`, Normal shows no badge. The status line (`custom-context-status`: dot + words) says where the readings stand: live, listening, no water reading since `<time>`, not connected, reconnecting. Below `lg` it sits under the title and the chips show only while readings are live, so six "No reading" chips never take the conversation's room; the desktop card keeps every row and reads "No reading" outside the 10 s live window |
| `users` | `/users` |
| `activity` | `GET /audit-events` with `action=` repeated per type: Sign-ins (`auth.*` writes), Crab logs `log.create`, Batches `batch.create`, QR stickers `crab.sticker_download`, Users (`user.*` writes), Devices (`scale.connected`, `scale.disconnected`, `water_sensor.connected`, `water_sensor.disconnected`, `feeder.connected`, `feeder.disconnected`; by System, so ADMIN/DEVELOPER see them), Security (`auth.role_denied` + token rejections); reads like `log.list` are left out. Also `outcome=` (succeeded / failed / denied), `from` (today, 7 days, 30 days, 12 months on the farm clock), `q`, `mine` / `actor_id` (Person filter, ADMIN/DEVELOPER), `size` 20 → 100 via **Load older**. STAFF only get their own events (API-enforced). `/users` names actors (ADMIN/DEVELOPER); `/crabs` names crabs in log events |
| `profile` | `/auth/me`, `/auth/change-password`, `/auth/change-pin`, `/auth/me/activity` (recent activity; **See all** → `/activity?person=me&result=success&range=12m`, same slice, so Security events stay out) |

## 10. Checklist: Adding a Portal Domain

1. Create `app/(protected)/(portal)/<domain>/` with `page.tsx` and `api/`, `components/`, `lib/`, `actions/`, `events/`, `types/`.
2. Write zod schemas in `types/` first, then infer types.
3. One `<resource>-api.ts` per FastAPI resource in `api/`. Reads: query options in `lib/`. Writes: Server Actions in `actions/` calling `api/`. Live: hooks in `events/`.
4. Build from shadcn parts, `custom-` components and lucide icons, then run the design review checklist.
5. Add it to the sidebar nav and to §9.
6. Promote anything a second domain needs to the global folder.
