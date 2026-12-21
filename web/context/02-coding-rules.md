# 02 — Web Coding Rules

How frontend code is written.

---

## 1. Principles

- **The code explains itself:** if a block needs a comment, rename or extract it.
- Arrow functions assigned to `const` (§2), idiomatic TypeScript (§5), the Next.js Way: built-ins over hand-rolled (§6).

## 2. Function Style: Arrow Functions Assigned to `const`

Every function (components, handlers, hooks, actions, utilities) is a `const` arrow. **No** `function` declarations, **no** `React.FC`. Props are a `type`, destructured in the parameters:

```tsx
type CustomSensorCardProps = { label: string; value?: number; unit: string };

const CustomSensorCard = ({ label, value, unit }: CustomSensorCardProps) => (
  <Card>{label}: {value?.toFixed(1) ?? '—'} {unit}</Card>
);

export default CustomSensorCard;
```

- **Exports:** components (one per file) and Next.js files (`page.tsx`, `layout.tsx`, ...) use `export default`; `api/`, `lib/`, `actions/`, `events/`, `types/`, `stores/` use **named** exports.
- Endpoint fetchers (`api/`): an object of arrows, one per FastAPI endpoint:

```ts
import 'server-only';

export const batchApi = {
  get: (batchId: string) => bff.get(`/batches/${batchId}`, batchSchema),
  create: (input: CreateBatchInput) => bff.post('/batches', batchSchema, { body: input }),
};
```

- Server Actions reach FastAPI only through `api/`: zod `safeParse` the input (failure → `toFieldErrors(parsed.error)`), call the fetcher, return `ActionResult<T>` (§5).

## 3. Naming Conventions

| Thing | Convention | Example |
|---|---|---|
| React component | PascalCase | `SidebarMenu` |
| Custom hook | `use<Name>` | `useProfileData` |
| SSE hook (`events/`) | `use<Resource>Stream` | `useWeightStream` |
| Event handler | `handle<Event>`; props `on<Event>` | `handleLogout`, `onSubmit` |
| Zustand action, BFF fetcher, Server Action | camelCase verb | `setUserData`, `signIn` |
| Endpoint fetcher | `<resource>Api` object, verb keys, in `api/<resource>-api.ts` | `batchApi.list(filters)` |
| Files and folders | kebab-case | `use-sensor-stream.ts` |
| **Custom component** (not shadcn-generated) | file `custom-<name>.tsx`, exports `Custom<Name>` | `CustomSeverityBadge` |
| shadcn primitive | as generated, in `components/ui/` | `button.tsx` |
| Types | PascalCase, no `I` prefix; props `<Component>Props` | `CrabLog`, `DataTableProps` |
| zod schema / its type | camelCase + `Schema` / PascalCase | `type CrabLog = z.infer<typeof crabLogSchema>` |
| zustand store hook | `use<Name>Store` | `useAuthStore` |
| Query options / keys | camelCase object | `crabQueries`, `crabKeys` |
| Constants | UPPER_SNAKE_CASE | `MAX_UPLOAD_MB` |
| Booleans | `is` / `has` / `can` / `should` prefix | `isLoading`, `canEdit` |
| API fields | keep FastAPI's **snake_case** (no mapping layer) | `crab.batch_id` |

## 4. Lint (ESLint flat config)

`eslint.config.mjs` (`eslint-config-next` + `@typescript-eslint` + `eslint-plugin-react`):

```js
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTs from 'eslint-config-next/typescript';

const eslintConfig = [
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      'func-style': ['error', 'expression'],
      'prefer-arrow-callback': 'error',
      'react/function-component-definition': ['error', { namedComponents: 'arrow-function', unnamedComponents: 'arrow-function' }],
      '@typescript-eslint/naming-convention': ['error',
        { selector: 'default', format: ['camelCase'], leadingUnderscore: 'allow' },
        { selector: 'variable', format: ['camelCase', 'PascalCase', 'UPPER_CASE'] },
        { selector: 'variable', types: ['function'], format: ['camelCase', 'PascalCase'] },
        { selector: 'variable', modifiers: ['destructured'], format: null },
        { selector: 'parameter', format: ['camelCase', 'PascalCase'], leadingUnderscore: 'allow' },
        { selector: 'typeLike', format: ['PascalCase'] },
        { selector: 'variable', types: ['boolean'], format: ['PascalCase'], prefix: ['is', 'has', 'can', 'should'] },
        { selector: ['objectLiteralProperty', 'typeProperty'], format: null },
        { selector: 'import', format: null },
      ],
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-non-null-assertion': 'error',
      '@typescript-eslint/consistent-type-definitions': ['error', 'type'],
      '@typescript-eslint/consistent-type-imports': 'error',
      '@typescript-eslint/prefer-nullish-coalescing': 'error',
      '@typescript-eslint/prefer-optional-chain': 'error',
      'prefer-const': 'error', 'object-shorthand': 'error', 'prefer-template': 'error', 'no-nested-ternary': 'error',
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      'no-restricted-imports': ['error', {
        paths: [
          { name: 'axios', message: 'Use the BFF client (fetch).' },
          { name: '@reduxjs/toolkit', message: 'Use zustand.' },
          { name: 'react-redux', message: 'Use zustand.' },
          { name: 'redux-persist', message: 'Use zustand persist for preferences only.' },
        ],
        patterns: [
          { group: ['react-icons/*', '@heroicons/*'], message: 'Use lucide-react.' },
          { group: ['chart.js', 'apexcharts', '@nivo/*'], message: 'Use Recharts via shadcn Chart.' },
        ],
      }],
    },
  },
  { files: ['components/ui/**'], rules: { '@typescript-eslint/naming-convention': 'off' } },
];

export default eslintConfig;
```

- The `prefer-*` type-aware rules need `parserOptions.projectService: true`. `components/ui/**` skips naming so shadcn output stays as generated.
- Scripts `"lint": "eslint ."` and `"typecheck": "tsc --noEmit"` must pass before a commit.

## 5. Idiomatic TypeScript

Use `?.`, `??`, `??=`, destructuring, spread, templates, shorthand, `map`/`filter`/`reduce`/`flatMap`/`Object.groupBy` over array-building loops, and `async`/`await` with `try`/`catch` at the boundary over `.then()`. Also:

| Instead of | Write |
|---|---|
| `enum` | `as const` objects or `z.enum([...])` |
| `interface` | `type` |
| `any`, `as` casts | `unknown` + zod `parse`; `satisfies` for config objects |
| hand-written validators | zod schema in `types/`; live checklists (password rules) use each rule's `schema.safeParse(value).success` |
| `x!` | a guard / early return |
| nested `if`s / ternaries | guard clauses or a lookup object |
| `switch` from status to label/variant | `STATUS_VARIANT = { ... } as const satisfies Record<Status, Variant>` |
| boolean result flags | discriminated unions: `ActionResult<T> = { ok: true; message: string; data: T } \| { ok: false; message: string; errors: FieldError[] }` (`types/api.ts`) |
| `className={'a ' + (on ? 'b' : '')}` | `cn('a', on && 'b')` |

If a one-liner needs a second read, split it.

## 6. The Next.js Way

| Need | Use | Not |
|---|---|---|
| Routing | file-system router, route groups, `<Link>`, `redirect()`, `notFound()`, `next/navigation` hooks | a custom router, `window.location`, `next/router` |
| Images / fonts | `next/image` `<Image />` / `next/font` | `<img>` / a Google Fonts `<link>` |
| SEO / title | `metadata` / `generateMetadata` | `<title>` in JSX |
| Loading / errors | `loading.tsx`, `error.tsx`, `not-found.tsx`, `<Suspense>` | page-level hand-rolled spinners |
| Server reads | Server Components + BFF client, prefetch + `HydrationBoundary` | `useEffect` + `fetch` |
| Writes | Server Actions (`'use server'`) | client `fetch` to a custom POST route |
| Cookies / headers | `next/headers` in server-only code | `document.cookie` |
| Env | server-only `process.env` parsed by `lib/env.ts`; `NEXT_PUBLIC_*` only for non-secret UI config | exposing `API_URL` |
| Client boundary | `'use client'` only on interactive leaves | whole pages as client |

## 7. Components

- One component per file, named per §3.
- Location: `<domain>/components/`; shared by 2+ domains: `components/custom/`; shadcn primitives untouched in `components/ui/`.
- A `custom-` component exists only when shadcn has nothing that fits, built from shadcn parts.
- Next.js special files (`page.tsx`, `layout.tsx`, `loading.tsx`, `error.tsx`, `not-found.tsx`) keep their required names.
- Extract when a component passes ~150 lines or does two things.
- Optional props get defaults in destructuring (`({ size = 'md' })`).
- Derive values in render; never mirror props into state. `useMemo`/`useCallback` only for measured needs.
- List keys are stable ids, never the array index.
- Icons only from `lucide-react`; UI primitives only from `@/components/ui`.

## 8. Comments

- **No comment blocks:** no banners, narration, commented-out code, or JSDoc repeating types.
- Comment only a non-obvious **why**, in one line (`// FastAPI has no refresh endpoint; PIN re-issues tokens`).

## 9. Imports

- `@/` alias for global folders; relative imports (`./components/...`) inside the same domain.
- Order: React/Next → third-party → `@/` globals → relative, one blank line between groups. `import type` for types.
- Never import from another domain; promote the code to global first.

## 10. Quick Checklist

- [ ] FastAPI paths only in `api/` files; actions and pages call those fetchers.
- [ ] `const` arrows only; exports and names follow §2–§3.
- [ ] `eslint .` and `tsc --noEmit` pass.
- [ ] No `any`, `!`, `interface` or `enum`. zod parses every input and every API read.
- [ ] zod is the only validator.
- [ ] Next.js primitives used (§6); `'use client'` only where needed.
- [ ] The code reads without comments.
