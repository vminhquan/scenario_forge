// Nội dung lấy từ Scenario-Forge-Pitching-Resources (LANDING_CONTENT, LANDING_METRICS,
// CLAIMS_EVIDENCE, config.js). Số có dấu * là mô hình ước tính, không phải benchmark.

export const links = {
  app: "/login",
  register: "/register",
};

export const nav = [
  { href: "#quy-trinh", label: "Quy trình" },
  { href: "#demo", label: "Demo" },
];

export const heroPrompt = "xe máy tạt đầu ô tô trong lúc trời đổ mưa";

export const features = [
  {
    title: "Sinh kịch bản bằng AI",
    body: "Chọn xe ego và bản đồ từ dữ liệu CARLA đã đồng bộ, mô tả tình huống bằng tiếng Việt. Agent sinh một bộ biến thể trên làn đường thật.",
    image: "/landing/media/builder.jpg",
    w: 1800,
    h: 955,
  },
  {
    title: "Thư viện & duyệt ca",
    body: "Mỗi phiên sinh ra danh sách kịch bản theo từng map. Reviewer duyệt từng ca hoặc hàng loạt; ca đã duyệt được khoá trước khi chạy.",
    image: "/landing/media/review.jpg",
    w: 1600,
    h: 1386,
  },
  {
    title: "Chạy trên CARLA",
    body: "Bridge chạy kịch bản bằng ScenarioRunner trên CARLA của bạn hoặc máy CARLA mặc định; camera bám xe ego.",
    image: "/landing/media/carla.jpg",
    w: 1366,
    h: 1018,
  },
  {
    title: "Phân tích kết quả",
    body: "Replay quỹ đạo, thời điểm va chạm, TTC và khoảng cách nhỏ nhất, tốc độ ego. Pass / Fail cho từng ca kèm lịch sử duyệt và chạy.",
    image: "/landing/media/replay.jpg",
    w: 1400,
    h: 2060,
  },
  {
    title: "Hệ thống & kết nối",
    body: "Dùng ngay máy CARLA mặc định với map đã đồng bộ, hoặc nối CARLA của bạn qua Bridge bằng mã 6 số.",
    image: "/landing/media/startup.jpg",
    w: 1600,
    h: 1111,
  },
];

export const pipeline = [
  { k: "01", title: "Mô tả", body: "Tình huống bằng tiếng Việt" },
  { k: "02", title: "AI chọn vị trí", body: "Làn đường thật trên map CARLA" },
  { k: "03", title: "AI kiểm tra", body: "Hình học, vật lý, schema" },
  { k: "04", title: "Duyệt", body: "Reviewer phê duyệt ca" },
  { k: "05", title: "OpenSCENARIO", body: "Xuất file .xosc" },
  { k: "06", title: "Chạy & kết quả", body: "ScenarioRunner → Pass/Fail" },
];

// Lượt demo 30 ca. Wall time ước tính theo 12,1 giây/ca của lượt 10 ca ngày 11/10/2026 (121 giây).
export const demoRun = {
  stats: [
    { big: "30", small: "biến thể", note: "từ một mô tả" },
    { big: "8", small: "phút", note: "mỗi lượt sinh 30 ca" },
    { big: "12", small: "lựa chọn map", note: "Town01–05, Town10HD và bản _Opt" },
    { big: "~363", small: "giây", note: "wall time phiên chạy trên Bridge (≈ 12,1 giây/ca)" },
  ],
  maps: [
    "Town01", "Town01_Opt", "Town02", "Town02_Opt", "Town03", "Town03_Opt",
    "Town04", "Town04_Opt", "Town05", "Town05_Opt", "Town10HD", "Town10HD_Opt",
  ],
  results: { pass: 23, fail: 7, failAt: [3, 8, 11, 17, 21, 25, 28] },
  failNote: "7 ca có va chạm · mở từng ca để xem replay",
};

