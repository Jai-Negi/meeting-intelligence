import { ImageResponse } from "next/og";

export const size = { width: 32, height: 32 };
export const contentType = "image/png";

// A petrol tile with a lemon highlighter stroke.
export default function Icon() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: "#0D3B40",
          borderRadius: 4,
        }}
      >
        <div style={{ display: "flex", width: 20, height: 9, background: "#F7E76B" }} />
      </div>
    ),
    size,
  );
}
