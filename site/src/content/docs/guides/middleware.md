---
title: Middleware & groups
description: Onion middleware, route groups, named routes and custom 404/405/500 handlers.
---

Middleware is an onion around dispatch: code before `next.run(mut c)` runs on
the way in, code after runs on the way out, and skipping `next.run` short-circuits.

```blood
fn require_token(mut c: dracula.Ctx<State>, move next: dracula.Next<State>) {
    if c.bearer() is .None {
        c.text(401, "missing bearer token\n")
    } else {
        next.run(mut c)
    }
}

app.use(require_token)
```

- Signature: `fn(mut Ctx<S>, move Next<S>)`.
- `next.run(mut c)` continues the chain and the route handler. Treat it as
  one-shot; calling it twice runs the rest of the chain twice.
- Middleware wraps `404` and `405` outcomes too, so auth headers and logging see
  every response.
- A short-circuiting response stands as written.

## Ordering and limits

Order is outermost to innermost:

1. global `app.use` in registration order;
2. group `g.use` in registration order;
3. route middleware (`app.use_route` / `g.route_use`) in registration order;
4. the route handler or custom 404/405 outcome.

The chain is stored in a fixed table: at most **16 global**, **8 per group** and
**8 per route**, for a bounded **32-slot** chain. Overflow fails at `finish` with
`BuildError.TooManyMiddleware`, `TooManyGroupMiddleware`, or
`TooManyRouteMiddleware`. `Next` copies at most 32 pointers and one index with
no heap allocation.

Attach route middleware after registering the route; both `app.use_route(method,
full_pattern, mw)` and `g.route_use(method, relative_pattern, mw)` return `false`
when no matching route exists. There is no stored-chain mutation after `finish`.

## Route groups

```blood
app.group("/api", { mut g => {
    g.use(require_token)
    g.not_found(api_missing)
    g.method_not_allowed(api_method)
    g.error(api_error)
    g.get_named("api.notes.list", "/notes", list_notes)
    g.get_named("api.notes.show", "/notes/{id}", show_note)
    g.post_named("api.notes.create", "/notes", create_note)
}})
```

`Group<S>` exposes `route`, `get`, `post`, `put`, `patch`, `delete`, `head`,
`options`, `use`, `route_use`, named variants, `not_found`, `method_not_allowed`
and `error`.

- Patterns are relative to the prefix and join like `pkg/http` mount prefixes:
  `"/api" + "/"` becomes `"/api"`, `"/api/" + "/x"` becomes `"/api/x"`, and
  `"/" + "/x"` becomes `"/x"`.
- `c.pattern()` keeps the full pattern, for example `/api/notes/{id}`.
- Group middleware wraps routes in the group and unmatched paths under its
  prefix. Prefix matching respects segment boundaries: `/api` matches `/api` and
  `/api/x`, not `/apix`. For unmatched paths, the longest matching prefix selects
  the group.
- Group middleware accepts 8 functions; route middleware accepts 8; global
  middleware accepts 16. The active layer limit is reported by its own
  `BuildError` variant.

## Named routes

Named routes are global; named group routes store the full prefixed pattern.
`App.url(name, params)` takes a `[str]` slice of parameter values, fills
`{capture}` and `*rest` in pattern order, percent-encodes values (keeping `/`
literal only for `*rest`), and returns `None` for unknown names or a mismatched
parameter count.

```blood
let link: Option<str> = app.url("api.notes.show", ["7"])
// Some("/api/notes/7")
```

Duplicate names fail at `finish` with `BuildError.DuplicateRouteName`.

## Custom 404, 405 and 500 handlers

Set app-wide defaults, or override them per group:

```blood
app.not_found(app_missing)
app.method_not_allowed(app_method)
app.error(app_error)
```

- Without a custom handler, the default `404`/`405` plain bodies and `Allow`
  header stay unchanged.
- Custom 404/405 handlers receive `Ctx` inside the middleware chain. For a custom
  405, `Allow` is applied as a pending header and readable through `c.allow()`;
  the handler may replace status or body.
- The error handler runs once after the middleware chain when the final status is
  `500`, including when a handler never wrote a response. It receives `Ctx` with
  the current 500 response and may replace it; it is not called recursively if it
  leaves 500. Group `error` overrides the app handler for that group's routes.
- Custom handlers are `fn(mut Ctx<S>)` function pointers like regular handlers.

Build errors include group prefixes, method, full path and the conflicting route
pattern. See [Routing](/guides/routing/) for handler and error-mapping basics.
