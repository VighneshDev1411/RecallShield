const { defineConfig } = require("eslint/config");
const expoConfig = require("eslint-config-expo/flat");

module.exports = defineConfig([
  expoConfig,
  {
    ignores: ["dist/*", "lib/api-schema.ts", ".expo/*", "ios/*", "android/*"],
  },
]);
