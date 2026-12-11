import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AppFrame } from "@/components/shell";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "OncoInterpret", template: "%s · OncoInterpret" },
  description: "Cancer genomics interpretation workspace — research use only.",
  robots: { index: false, follow: false },
};
export const dynamic = "force-dynamic";

const themeInit = `try{var t=localStorage.getItem("oncointerpret.theme");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeInit }} /></head>
      <body><AppFrame>{children}</AppFrame></body>
    </html>
  );
}
