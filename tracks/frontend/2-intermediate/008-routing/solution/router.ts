// Lesson 008: client-side routing with the History API, in ~100 lines.
import { useSyncExternalStore } from "react";

export type Params = Record<string, string>;
export type Route = { name: string; path: string };

/** What the router knows about the current URL. `name` is null when no route matches (404). */
export type RouteMatch = {
  name: string | null;
  params: Params;
  query: Params;
  pathname: string;
};

/**
 * Match a pattern like "/todos/:id" against a pathname like "/todos/42".
 *   - segments must match one to one; ":name" captures a (URI-decoded) segment
 *   - a trailing "*" matches the rest of the path (captured as params["*"])
 *   - trailing slashes are ignored: "/todos/" matches "/todos"
 * Returns the params, or null when it doesn't match.
 */
export function matchPath(pattern: string, pathname: string): Params | null {
  const pat = pattern.split("/").filter(Boolean);
  const segs = pathname.split("/").filter(Boolean);
  const params: Params = {};

  for (let i = 0; i < pat.length; i++) {
    const p = pat[i];
    if (p === "*" && i === pat.length - 1) {
      params["*"] = segs.slice(i).map(decodeURIComponent).join("/");
      return params;
    }
    const seg = segs[i];
    if (seg === undefined) return null;
    if (p.startsWith(":")) params[p.slice(1)] = decodeURIComponent(seg);
    else if (p !== seg) return null;
  }
  return segs.length === pat.length ? params : null;
}

/** Resolve a URL (path, optional ?query and #hash) against routes; the first match wins. */
export function resolve(routes: Route[], url: string): RouteMatch {
  const { pathname, searchParams } = new URL(url, "http://router.local");
  const query = Object.fromEntries(searchParams);
  for (const route of routes) {
    const params = matchPath(route.path, pathname);
    if (params) return { name: route.name, params, query, pathname };
  }
  return { name: null, params: {}, query, pathname };
}

export type Router = {
  /** The current match. Returns the SAME object until the URL changes (needed by useSyncExternalStore). */
  current(): RouteMatch;
  /** Change the URL without a page load and notify subscribers. */
  navigate(to: string, opts?: { replace?: boolean }): void;
  subscribe(listener: () => void): () => void;
  /** Start listening to back/forward and intercepting <a> clicks. Returns a stop function. */
  start(): () => void;
};

/** True for clicks the browser should handle itself (new tab, download, other site...). */
function shouldIgnoreClick(e: MouseEvent, a: HTMLAnchorElement): boolean {
  return (
    e.defaultPrevented ||
    e.button !== 0 ||
    e.metaKey ||
    e.ctrlKey ||
    e.shiftKey ||
    e.altKey ||
    (a.target !== "" && a.target !== "_self") ||
    a.hasAttribute("download") ||
    a.origin !== window.location.origin
  );
}

export function createRouter(routes: Route[]): Router {
  const listeners = new Set<() => void>();
  const here = () => window.location.pathname + window.location.search + window.location.hash;
  let match = resolve(routes, here());

  const update = () => {
    match = resolve(routes, here()); // new object only when the URL changed
    listeners.forEach((l) => l());
  };

  const router: Router = {
    current: () => match,
    navigate(to, opts = {}) {
      if (opts.replace) window.history.replaceState(null, "", to);
      else window.history.pushState(null, "", to);
      update(); // pushState does NOT fire popstate, so notify ourselves
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    start() {
      const onPopState = () => update(); // back / forward buttons
      const onClick = (e: MouseEvent) => {
        const a = e.target instanceof Element ? e.target.closest("a[href]") : null;
        if (!(a instanceof HTMLAnchorElement) || shouldIgnoreClick(e, a)) return;
        e.preventDefault();
        router.navigate(a.pathname + a.search + a.hash);
      };
      window.addEventListener("popstate", onPopState);
      document.addEventListener("click", onClick);
      return () => {
        window.removeEventListener("popstate", onPopState);
        document.removeEventListener("click", onClick);
      };
    },
  };
  return router;
}

/** React binding: re-render whenever the route changes. */
export function useRoute(router: Router): RouteMatch {
  return useSyncExternalStore(router.subscribe, router.current);
}
