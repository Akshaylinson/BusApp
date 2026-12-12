import type { Metadata } from "next";
import "@transit/web-ui/theme.css";
export const metadata: Metadata = {
  title: "Codeless Transit",
  description: "Kerala bus services and vehicle tracking",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
