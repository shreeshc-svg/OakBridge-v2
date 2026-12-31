// yarn test:hydration — src/__tests__/hydration.test.jsx, home-sections.test.jsx, ticket-tab.test.jsx and guest-checkout.test.jsx (kept out of the build: it needs a minute).
const { spawnSync } = require("child_process");
const map = {
    "^@/(.*)$": "<rootDir>/src/$1",
    "^axios$": "<rootDir>/node_modules/axios/dist/browser/axios.cjs",
    "^react-router-dom$": "<rootDir>/node_modules/react-router-dom/dist/index.js",
    "^react-router/dom$": "<rootDir>/node_modules/react-router/dist/development/dom-export.js",
    "\\.(css)$": "<rootDir>/src/__tests__/empty-style.js",
};
const r = spawnSync(process.execPath, [require.resolve("@craco/craco/dist/bin/craco.js"), "test", "--watchAll=false", `--moduleNameMapper=${JSON.stringify(map)}`,
    "--transformIgnorePatterns=node_modules/(?!(posthog-js|dompurify|lucide-react|sonner)/)", "--testPathPattern=(hydration|home-sections|ticket-tab|guest-checkout).test.jsx"], { stdio: "inherit", env: { ...process.env, CI: "true" } });
process.exit(r.status ?? 1);
