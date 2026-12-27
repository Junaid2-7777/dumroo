import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

// Chrome can decide whether to animate before the external stylesheet arrives.
// Authorize only the exact inline opt-in, keeping other inline styles blocked.
const optIn = readFileSync(new URL("./public/workbench.html", import.meta.url), "utf8").match(
  /<style>([^<]+)<\/style>/,
)[1];
const optInHash = createHash("sha256").update(optIn).digest("base64");

const protection = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "X-Frame-Options", value: "DENY" },
];
const policy =
  "default-src 'none'; img-src 'self' data:; font-src 'self'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; ";
export default {
  poweredByHeader: false,
  devIndicators: false,
  async headers() {
    return [
      { source: "/:path*", headers: protection },
      {
        source: "/info.json",
        headers: [
          { key: "Content-Type", value: "application/json; charset=utf-8" },
          { key: "Cache-Control", value: "public, max-age=0, must-revalidate" },
          { key: "Content-Security-Policy", value: "default-src 'none'; frame-ancestors 'none'" },
        ],
      },
      {
        source: "/workbench.html",
        headers: [
          {
            key: "Content-Security-Policy",
            value:
              policy +
              `connect-src 'none'; style-src 'self' 'sha256-${optInHash}'; script-src 'self'`,
          },
        ],
      },
      ...(process.env.NODE_ENV !== "production"
        ? []
        : [
            {
              source: "/",
              headers: [
                {
                  key: "Content-Security-Policy",
                  value:
                    policy +
                    "connect-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'",
                },
              ],
            },
          ]),
    ];
  },
};
