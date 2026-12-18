import type { Metadata } from "next";
import "./globals.css";
import "./github-dark.css";


export const metadata: Metadata = {
  title: "Mobilint, Inc. ARIES VLM Demo",
  description: "Mobilint, Inc. ARIES VLM Demo",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <head>
      </head>
      <body style={{ backgroundColor: "#111111", margin: 0 }}>
        {children}
      </body>
    </html>
  );
}
