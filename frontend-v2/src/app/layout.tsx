import type { Metadata, Viewport } from "next";
import "./globals.css";


export const viewport: Viewport = {
  themeColor: "#0f172a", // Dark professional theme color
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
};

export const metadata: Metadata = {
  title: "Zen AI | MITS Gwalior",
  description: "Experience Zen AI, the intelligent virtual assistant for Madhav Institute of Technology & Science (MITS), Gwalior. Get instant, accurate answers regarding admissions, academics, campus life, and placements.",
  keywords: ["MITS Gwalior", "Zen AI", "Chatbot", "College Assistant", "Admissions", "Placements", "Academics", "Madhav Institute of Technology & Science", "Engineering College"],
  authors: [{ name: "MITS Gwalior" }],
  creator: "MITS Gwalior",
  applicationName: "Zen AI",
  robots: {
    index: true,
    follow: true,
  },
  icons: {
    icon: [
      { url: "/favicon-32x32.png", sizes: "32x32", type: "image/png" },
      { url: "/favicon-16x16.png", sizes: "16x16", type: "image/png" },
    ],
    shortcut: "/favicon.ico",
    apple: [
      { url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" },
    ],
  },
  manifest: "/site.webmanifest",
  openGraph: {
    title: "Zen AI | MITS Gwalior",
    description: "Experience Zen AI, the intelligent virtual assistant for Madhav Institute of Technology & Science (MITS), Gwalior. Get instant, accurate answers regarding admissions, academics, campus life, and placements.",
    siteName: "Zen AI",
    locale: "en_IN", // Updated to India locale
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "Zen AI | MITS Gwalior",
    description: "Experience Zen AI, the intelligent virtual assistant for Madhav Institute of Technology & Science.",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
