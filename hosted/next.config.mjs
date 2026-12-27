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
        source: "/workbench.html",
        headers: [
          {
            key: "Content-Security-Policy",
            value: policy + "connect-src 'none'; style-src 'self'; script-src 'self'",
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
