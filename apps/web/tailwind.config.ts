import type { Config } from "tailwindcss";
export default { content: ["./src/**/*.{ts,tsx}"], theme: { extend: { colors: { navy: "#10283f", teal: "#078b83", mist: "#f4f7f8" }, boxShadow: { soft: "0 12px 32px rgba(16,40,63,.06)" } } }, plugins: [] } satisfies Config;
