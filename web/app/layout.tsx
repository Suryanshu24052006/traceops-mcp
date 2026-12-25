import "./globals.css";

export const metadata = {
  title: "TraceOps · MCP trace viewer",
  description: "Span-level traces of AI agents calling a sandboxed, read-only MCP tool server.",
};

const REPO = "https://github.com/Suryanshu24052006/traceops-mcp";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <nav className="nav">
          <div className="nav-inner">
            <a href="/" className="brand">
              <span className="logo">T</span>
              TraceOps <small>MCP</small>
            </a>
            <span className="spacer" />
            <span className="pill"><span className="dot" /> Live demo</span>
            <a className="btn" href={`${REPO}/blob/main/docs/TEST_REPORT.md`} target="_blank" rel="noreferrer">Test report</a>
            <a className="btn" href={REPO} target="_blank" rel="noreferrer">GitHub ↗</a>
          </div>
        </nav>
        <main className="wrap">
          {children}
          <footer className="footer">
            <span>TraceOps MCP · read-only SQL sandbox for AI agents · bounded recovery · span-level tracing</span>
            <span>Python · FastMCP · Pydantic · SQLite · FastAPI · Next.js</span>
          </footer>
        </main>
      </body>
    </html>
  );
}
