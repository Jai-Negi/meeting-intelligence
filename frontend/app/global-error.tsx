"use client";

// Replaces the whole page, including the root layout, so it carries its own styles.
export default function GlobalError({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <html lang="en-AU">
      <body style={{ margin: 0, background: "#F5F4F0", color: "#1B1E21", fontFamily: "system-ui, sans-serif", lineHeight: 1.55 }}>
        <title>Something went wrong | Meeting Intelligence</title>
        <main style={{ maxWidth: 640, margin: "0 auto", padding: "56px 20px" }}>
          <h1 style={{ fontSize: 28, lineHeight: 1.15, margin: 0 }}>Meeting Intelligence hit a problem</h1>
          <p style={{ color: "#4A4F54" }}>Nothing was lost on the server. Try again, or reload the page.</p>
          <button
            type="button"
            onClick={() => retry()}
            style={{ minHeight: 48, padding: "0 20px", background: "#1E3A3C", color: "#F5F4F0", border: 0, borderRadius: 4, font: "inherit", fontWeight: 600, cursor: "pointer" }}
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
