import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { title: "ApplyPilot AI", description: "Your job search and application workspace" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
