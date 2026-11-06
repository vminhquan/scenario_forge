import type { Metadata } from "next";
import { LandingPage } from "@/features/landing/page";

export const metadata: Metadata = {
  title: "Scenario Forge — Hệ thống AI kiểm thử xe tự lái",
  description:
    "Từ mô tả ngôn ngữ tự nhiên đến bộ kịch bản CARLA: sinh biến thể theo batch, thay đổi điều kiện ODD, duyệt và theo dõi kết quả trong một ứng dụng.",
  openGraph: {
    title: "Scenario Forge",
    description:
      "Hệ thống AI kiểm thử xe tự lái. Tình huống đa dạng, Tránh xa tai nạn.",
    images: ["/landing/media/demo-poster.jpg"],
    locale: "vi_VN",
    type: "website",
  },
};

export default function Home() {
  return <LandingPage />;
}
