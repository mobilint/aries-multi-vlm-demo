"use client";

import { useEffect, useState } from "react";
import Page from "../DemoPage";

export default function MonitoringPage() {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  return mounted ? <Page initialMonitor /> : <div style={{ minHeight: "100vh", background: "#11161F" }} />;
}
