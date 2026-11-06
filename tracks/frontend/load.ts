// Which implementation a lesson's test runs against.
//   npx vitest run <lesson>              -> exercise/
//   SOLUTION=1 npx vitest run <lesson>   -> solution/
//
// Usage in a lesson test (typed against the solution, loaded from TARGET):
//   const m: typeof import("./solution/todo") = await import(`./${TARGET}/todo.ts`);

// Tests run in Node; declared here so we don't need all of @types/node.
declare const process: { env: Record<string, string | undefined> };

export const TARGET: "exercise" | "solution" = process.env.SOLUTION ? "solution" : "exercise";
