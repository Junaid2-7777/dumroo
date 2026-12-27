import "./site.css";

const title = "Second Query — Mini Clinical Data Platform";
const description =
  "Explore the metformin and HbA1c study, check the benchmarks and test overlapping queries on 40 synthetic practice cases.";

export const metadata = {
  metadataBase: new URL("https://second-query-dumroo.vercel.app/"),
  title,
  description,
  openGraph: {
    type: "website",
    title,
    description,
    images: [
      {
        url: "/share.png",
        width: 1200,
        height: 630,
        alt: "Second Query · Dumroo Hackathon 2026, Problem 3",
      },
    ],
  },
  twitter: { card: "summary_large_image", title, description, images: ["/share.png"] },
  icons: { icon: "/static/mark.svg" },
};
export const viewport = { themeColor: "#040a16" };

export default function Layout({ children }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <style>
          {
            "@media (prefers-reduced-motion: no-preference) { @view-transition { navigation: auto; } }"
          }
        </style>
        <link
          rel="preload"
          href="/static/fonts/instrument-serif-latin-400-italic.woff2"
          as="font"
          type="font/woff2"
          crossOrigin="anonymous"
        />
        <link
          rel="preload"
          href="/static/fonts/instrument-sans-latin-wght-normal.woff2"
          as="font"
          type="font/woff2"
          crossOrigin="anonymous"
        />
        <link rel="stylesheet" href="/static/passage.css" />
        <script defer src="/static/passage.js" />
      </head>
      <body>{children}</body>
    </html>
  );
}
