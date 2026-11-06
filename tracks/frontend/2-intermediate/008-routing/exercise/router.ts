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
  // TODO: split both on "/" and .filter(Boolean) to drop empty segments.
  // Walk the pattern segments:
  //   "*" as the last segment -> params["*"] = the remaining segments joined by "/"; return
  //   ":id" -> params.id = decodeURIComponent(segment)
  //   literal -> must be equal, else return null
  // At the end, the segment counts must be equal (no extra path left over).
  void pattern;
  void pathname;
  throw new Error("TODO: matchPath");
}

/** Resolve a URL (path, optional ?query and #hash) against routes; the first match wins. */
export function resolve(routes: Route[], url: string): RouteMatch {
  // TODO: const { pathname, searchParams } = new URL(url, "http://router.local");
  // query = Object.fromEntries(searchParams). Return the first route whose matchPath
  // isn't null, else { name: null, params: {}, query, pathname }.
  void routes;
  void url;
  throw new Error("TODO: resolve");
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

/** True for clicks the browser should handle itself (new tab, download, other site...). (Given.) */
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
      // TODO: window.history.pushState(null, "", to) (or replaceState when opts.replace),
      // then update(): pushState does NOT fire popstate, so notify subscribers yourself.
      void to;
      void opts;
      void update;
      throw new Error("TODO: navigate");
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    start() {
      // TODO:
      // - window "popstate" listener -> update()   (back / forward buttons)
      // - document "click" listener: find the <a> with e.target.closest("a[href]");
      //   skip if it isn't an HTMLAnchorElement or shouldIgnoreClick(e, a);
      //   otherwise e.preventDefault() and router.navigate(a.pathname + a.search + a.hash)
      // - return a function that removes both listeners
      void shouldIgnoreClick;
      throw new Error("TODO: start");
    },
  };
  return router;
}

/** React binding: re-render whenever the route changes. */
export function useRoute(router: Router): RouteMatch {
  // TODO: one line with useSyncExternalStore(subscribe, getSnapshot).
  void useSyncExternalStore;
  void router;
  throw new Error("TODO: useRoute");
}
