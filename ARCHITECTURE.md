# Architecture

## Web foundation

The React rewrite lives in `web/` and uses Vite, React, and TypeScript with strict compiler settings. Vite gives a small development server and a static production build without changing the existing Python CLI commands.

The UI foundation follows the shadcn/ui model: Tailwind tokens, Radix primitives, class-variance-authority variants, and local component source in `web/src/components/ui/`. This keeps the design system accessible and easy to customize while avoiding a heavy product framework.

TanStack Query owns server-state fetching and caching. The API client in `web/src/lib/api.ts` uses typed JSON calls against the existing FastAPI `/api/*` endpoints and does not change endpoint shapes. React Router owns the root UI routes, with FastAPI preserving `/api/*` and static asset paths outside the SPA fallback.

## Runtime model

Local development runs two processes:

```bash
scripts/dev.sh
```

That starts FastAPI on `127.0.0.1:8000` via `smokescreen serve` and Vite on `127.0.0.1:5173`. Vite serves the React app at `/` and proxies `/api` to FastAPI.

Production builds the Vite app into `src/smokescreen/web_dist`:

```bash
npm --prefix web run build
smokescreen serve
```

FastAPI serves the React app at `/` and redirects the former `/app` mount to the equivalent root route.

The Dockerfile builds the web bundle before installing the Python package, so container images can serve the React dashboard without a separate frontend server.

## New reply threads

Before processing active records, poll runs one paged Gmail search from the
earliest active cycle start for the outreach subject stem or initial letter
phrase. It skips current and historical threads across all records. Each
candidate message must carry its own subject or letter evidence and be dated
at or after the matched request's start. Poll tries the sender domain, quoted
broker greeting, then a broker label on Zendesk, Freshdesk, Zoho Desk or
Help Scout. Each rule needs a unique active broker.

Poll saves and labels matched threads and reuses their messages in the usual
sender checks and classification. Unmatched threads are logged and left
untracked. Search or fetch failures leave normal polling and timeouts available.

## Reply classification

Anthropic and Gemini share a JSON parser. For `NEEDS_MANUAL`, the optional
`web_form: true` flag selects `broker_requires_web_form` even without a link.
Poll stores two optional keys in the existing `NeedsManualReason.classifier_output`:

- `form_url` holds an HTTP(S) URL with a host, at most 2,000 characters long,
  copied verbatim from the latest raw message body. The dashboard checks the
  protocol again before rendering a link.
- `respond_by` holds an ISO calendar date (`YYYY-MM-DD`). The classifier's
  `deadline` can be 1–365 days after the message date or a stated date from one
  year before through two years after it. Undated messages use the current UTC
  date. The dashboard compares the deadline with today's UTC date.

For `COMPLETED`, `no_records: true` changes the transition reason and completion
log while preserving the completion timestamp. Neither outcome triggers outgoing
mail or automatic navigation.
