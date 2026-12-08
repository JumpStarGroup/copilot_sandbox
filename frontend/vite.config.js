import { createLogger, defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const native = process.env.COPILOT_NATIVE_DEV === "true";
const logger = createLogger();
const logError = logger.error;
if (native) {
  logger.error = (message, options) => logError(message.replace(/\?[^\s]+/g, "?[redacted]"), options);
}

export default defineConfig({
  plugins: [react()],
  ...(native ? { envDir: process.env.COPILOT_NATIVE_ENV_DIR, customLogger: logger } : {}),
  server: {
    ...(native ? { headers: { "Referrer-Policy": "no-referrer" } } : {}),
    proxy: { "/api": process.env.VITE_API_PROXY_TARGET || "http://127.0.0.1:5000" }
  }
});
