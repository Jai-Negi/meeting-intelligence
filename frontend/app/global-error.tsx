"use client";

// Replaces the whole page, including the root layout, so it carries its own styles.
export default function GlobalError({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <html lang="en-AU">
      <body style={{ margin: 0, background: "#F3F7F9", color: "#0A1822", fontFamily: "system-ui, sans-serif", lineHeight: 1.55 }}>
        <title>Something went wrong | Meeting Intelligence</title>
        <main style={{ maxWidth: 640, margin: "0 auto", padding: "56px 20px" }}>
          <h1 style={{ fontSize: 28, lineHeight: 1.15, margin: 0 }}>Meeting Intelligence hit a problem</h1>
          <p style={{ color: "#42525E" }}>Nothing was lost on the server. Try again, or reload the page.</p>
          <button
            type="button"
            onClick={() => retry()}
            style={{ minHeight: 48, padding: "0 20px", background: "#0D3B40", color: "#F3F7F9", border: 0, borderRadius: 4, font: "inherit", fontWeight: 600, cursor: "pointer" }}
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
