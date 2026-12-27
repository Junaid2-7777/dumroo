import "@fontsource/instrument-serif/400-italic.css";
import "./site.css";

export const metadata = {
  title: "Second Query — Mini Clinical Data Platform",
  description:
    "Explore the metformin and HbA1c study, its verified results and a working privacy sandbox. Built for Dumroo Hackathon 2026.",
  icons: { icon: "/static/mark.svg" },
};
export const viewport = { themeColor: "#040a16" };

export default function Layout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
