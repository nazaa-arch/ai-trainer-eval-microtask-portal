import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Trainer & Agent Evaluation Micro-Task Portal",
  description:
    "Human-in-the-loop micro-task portal for AI trainers evaluating technical accuracy and UI quality of coding agents.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
