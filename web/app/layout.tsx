import type { Metadata } from "next";
import { Providers } from "../src/components/Providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "Yenz Studio — 企业流程版本控制与治理",
  description:
    "为企业流程提供 Git 式分支、合并、验证、审批、追溯和发布治理。",
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
  openGraph: {
    title: "Yenz Studio — 企业流程版本控制与治理",
    description: "AI 起草、画布与 Vibe Coding 共同操作同一份受治理的流程 DSL。",
    type: "website",
    locale: "zh_CN",
    images: [{ url: "/og.png", width: 1200, height: 630, alt: "Yenz Studio" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "Yenz Studio — 企业流程版本控制与治理",
    description: "程序员改代码有 Git，企业改流程也应有版本治理。",
    images: ["/og.png"],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
