import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ command, mode }) => {
  // Only local development shares the repository-level .env.
  const building = command === "build";
  const envDir = building ? "." : "..";
  const { VITE_API_URL } = loadEnv(mode, envDir, "VITE_API_URL");
  const base =
    VITE_API_URL?.trim() ||
    (building
      ? "https://twiggy-genie-x82s.onrender.com"
      : "http://127.0.0.1:8000");
  // The combined Render Dockerfile explicitly builds with "/".
  if (building && base !== "/") {
    const url = URL.canParse(base) ? new URL(base) : null;
    if (
      !url ||
      url.protocol !== "https:" ||
      url.origin !== base.replace(/\/+$/, "") ||
      ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
    ) {
      throw new Error("VITE_API_URL must be a bare HTTPS backend origin.");
    }
  }
  return {
    plugins: [react()],
    envDir,
    define: { "import.meta.env.VITE_API_URL": JSON.stringify(base) },
  };
});
