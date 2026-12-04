import { ImageResponse } from "next/og";

export const alt = "Meeting Intelligence: meeting recordings to action items";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const BAR = { display: "flex", padding: "0 14px", color: "#0A1822" } as const;

// Built from the default font bundled with next/og, so nothing is fetched.
export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          background: "#0D3B40",
          color: "#F3F7F9",
          padding: "72px 80px",
        }}
      >
        <div style={{ display: "flex", fontSize: 34, fontWeight: 700 }}>
          Meeting&nbsp;
          <span style={{ ...BAR, background: "#F7E76B", padding: "0 10px" }}>Intelligence</span>
        </div>
        <div style={{ display: "flex", flexDirection: "column", fontSize: 88, fontWeight: 700, lineHeight: 1.08 }}>
          <div style={{ display: "flex" }}>Meeting recordings to</div>
          <div style={{ display: "flex" }}>
            <span style={{ ...BAR, background: "#F7E76B", padding: "0 18px 0 18px", marginLeft: -18 }}>
              action items
            </span>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", fontSize: 30 }}>
          <span style={{ ...BAR, background: "#8FDDD4" }}>Decisions</span>
          <span style={{ display: "flex", width: 20 }} />
          <span style={{ ...BAR, background: "#FF9D86" }}>Not said in the meeting</span>
        </div>
      </div>
    ),
    size,
  );
}
