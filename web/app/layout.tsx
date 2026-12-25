export const metadata = { title: "TraceOps" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "ui-monospace, monospace", margin: 24, color: "#111" }}>
        <h1 style={{ fontSize: 18 }}>
          <a href="/" style={{ color: "inherit", textDecoration: "none" }}>TraceOps · traces</a>
        </h1>
        {children}
      </body>
    </html>
  );
}
