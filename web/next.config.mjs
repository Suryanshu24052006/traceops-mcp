/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone", // minimal server bundle for the Docker runtime stage
  poweredByHeader: false,
  compress: true,
  reactStrictMode: true,
};

export default nextConfig;
