import js from "@eslint/js";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "dist-e2e"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  { files: ["build.mjs"], languageOptions: { globals: { process: "readonly", URL: "readonly" } } },
  { rules: { eqeqeq: ["error", "always", { null: "ignore" }] } },
);
