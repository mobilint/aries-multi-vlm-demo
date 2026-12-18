import Link from "next/link";

const cardStyle = {
  display: "flex",
  flexDirection: "column" as const,
  justifyContent: "space-between",
  minHeight: 220,
  padding: 28,
  border: "1px solid rgba(148, 163, 184, .24)",
  borderRadius: 20,
  background: "#1B222D",
  color: "#F5F8FC",
  textDecoration: "none",
  transition: "transform .18s ease, border-color .18s ease, background .18s ease",
};

export default function HomePage() {
  return (
    <main style={{ minHeight: "100vh", boxSizing: "border-box", padding: "clamp(28px, 7vw, 96px) clamp(20px, 6vw, 88px)", background: "#11161F", color: "#F5F8FC", fontFamily: "Inter, sans-serif" }}>
      <div style={{ width: "min(1080px, 100%)", margin: "0 auto" }}>
        <p style={{ margin: "0 0 14px", color: "#4CC9F0", fontSize: 14, fontWeight: 800, letterSpacing: ".16em", textTransform: "uppercase" }}>MOBILINT</p>
        <h1 style={{ margin: 0, fontSize: "clamp(34px, 6vw, 72px)", lineHeight: 1.05, letterSpacing: "-.04em" }}>Multi VLM Demo</h1>
        <p style={{ maxWidth: 680, margin: "22px 0 48px", color: "#A8B4C3", fontSize: "clamp(17px, 2vw, 22px)", lineHeight: 1.5 }}>Choose a display to start the demo.</p>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 320px), 1fr))", gap: 20 }}>
          <Link href="/monitoring" style={cardStyle}>
            <div>
              <div style={{ color: "#4CC9F0", fontSize: 14, fontWeight: 800, letterSpacing: ".08em" }}>01 / MONITORING</div>
              <h2 style={{ margin: "18px 0 10px", fontSize: "clamp(28px, 3vw, 40px)" }}>Monitoring</h2>
              <p style={{ margin: 0, color: "#A8B4C3", fontSize: 16, lineHeight: 1.5 }}>View all camera channels, detections, and live VLM answers.</p>
            </div>
            <span style={{ marginTop: 28, color: "#FACC15", fontSize: 18, fontWeight: 800 }}>Open monitoring →</span>
          </Link>

          <Link href="/touch" style={{ ...cardStyle, background: "#232C38" }}>
            <div>
              <div style={{ color: "#4ADE80", fontSize: 14, fontWeight: 800, letterSpacing: ".08em" }}>02 / TOUCH</div>
              <h2 style={{ margin: "18px 0 10px", fontSize: "clamp(28px, 3vw, 40px)" }}>Touch Experience</h2>
              <p style={{ margin: 0, color: "#A8B4C3", fontSize: 16, lineHeight: 1.5 }}>Ask the cameras a question and explore the interactive demo view.</p>
            </div>
            <span style={{ marginTop: 28, color: "#4ADE80", fontSize: 18, fontWeight: 800 }}>Open touch view →</span>
          </Link>
        </div>
      </div>
    </main>
  );
}
