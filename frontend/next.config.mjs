/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  devIndicators: false,
  // Next 16 blocks dev resources (HMR websocket, /_next/*) for non-localhost
  // origins. The demo is driven from other machines on the LAN, so allow the
  // 172.16.x range used by the office LAN. Entries match the host name, any port.
  allowedDevOrigins: ["localhost", "127.0.0.1", "172.16.*.*"],
};

export default nextConfig;
