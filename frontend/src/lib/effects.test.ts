import { describe, expect, it } from "vitest";

const files = import.meta.glob<string>(["../**/*.ts", "../**/*.tsx", "!../**/*.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
});

// React calls whatever an effect returns as its cleanup. An arrow without braces returns its expression, and
// some DOM methods now return Promises (scrollIntoView in current Chrome), which crashed the Chat tab once.
// Only `() => setSomething(...)` is allowed without braces, because a state setter returns undefined.
export function effectsReturningValues(sources: Record<string, string>): string[] {
  return Object.entries(sources).flatMap(([file, text]) =>
    text
      .split("\n")
      .flatMap((line, i) => (/useEffect\(\(\) => (?!\{)(?!set[A-Z]\w*\()/.test(line) ? [`${file}:${i + 1}`] : [])),
  );
}

describe("useEffect bodies", () => {
  it("are scanned across the app", () => {
    expect(Object.keys(files)).toContain("../features/workspace/ChatTab.tsx");
  });

  it("never return a value by accident", () => {
    expect(effectsReturningValues(files)).toEqual([]);
  });

  it("the check catches the pattern that crashed", () => {
    const bad = 'useEffect(() => ref.current?.scrollIntoView({ block: "nearest" }), [n]);';
    const fine = "useEffect(() => setPage(1), [q]);\nuseEffect(() => {\n  ref.current?.focus();\n}, []);";
    expect(effectsReturningValues({ "bad.tsx": bad, "fine.tsx": fine })).toEqual(["bad.tsx:1"]);
  });
});
