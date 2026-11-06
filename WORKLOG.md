# Worklog — Team Scenario Forge (P-065)

> Ghi lại công việc theo ngày: ai làm gì, kết quả gì. Bảng dưới được **tạo từ lịch sử git** (`git log --no-merges`), mỗi dòng là các commit của một thành viên trong ngày; "Output" là mã commit. Repo không ghi số giờ làm, nên cột Time để `—`. Việc không có commit (họp, phỏng vấn, review, UAT) không xuất hiện ở đây; xem [JOURNAL.md](JOURNAL.md) và `docs/meeting-notes/`.

Tên git → thành viên: `Minh`, `Ninh Quang Minh` → Ninh Quang Minh · `Võ Minh Quân`, `Minh Quan` → Võ Minh Quân · `Vo Duc Tai`, `HydrogenDrinker` → Võ Đức Tài · `Tuan Ha`, `Muan` → Hà Mạnh Tuân (ghép theo tên/email tài khoản git).

---

## 2026-09-21

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Ninh Quang Minh | Add Scenario Forge project deliverables and repair Python hook launcher | ✅ Done | `452677d` | — |
| Hà Mạnh Tuân | docs: update Worklog members | ✅ Done | `709a438` | — |

---

## 2026-09-22

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Ninh Quang Minh | organize project docs and finalize AI log sync | ✅ Done | `126363a` | — |

---

## 2026-09-23

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Ninh Quang Minh | Update Scenario Forge brief PRD proposal and project records<br/>publish updated project documents<br/>remove non-markdown document artifacts | ✅ Done | `3daafec`, `c54d554`, `b448419` | — |
| Võ Minh Quân | completed ailog | ✅ Done | `85fd8ca` | — |

---

## 2026-09-26

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | connecting carla<br/>updated backend, role user, auth, connect postgreSQL, config entities | ✅ Done | `6b7cf3c`, `a24dde9` | — |
| Võ Đức Tài | feat(merge): port ScenarioForge ADS corner-case falsification framework into P-065<br/>fix(smt): add 5s Z3 solver timeout to prevent hangs on adversarial inputs<br/>fix(resolver, batch): harden against code injection, resource leaks, and import errors<br/>Update AGENTS.md by removing obsolete entries | ✅ Done | `b0443ed`, `f90885a`, `569d872`, `3e435e3` | — |
| Ninh Quang Minh | ui: hand off interactive mock and BE contract crosswalk<br/>Polish UI spacing and responsive layouts<br/>docs: add UI handoff briefing for Quân and team<br/>Revert "docs: add UI handoff briefing for Quân and team" | ✅ Done | `5db23f9`, `fb7f22a`, `1cedc23`, `60bdba4` | — |

---

## 2026-09-27

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Hà Mạnh Tuân | Add feedback campaign, RAG persistence, AI log sync, and research docs<br/>Index RAV-03 Markdown reports in scenario RAG<br/>Complete durable RAG and reviewed CARLA workflow | ✅ Done | `0a952b1`, `ba07204`, `51c08ab` | — |
| Võ Minh Quân | updated BE FE connect agent scenario, config docker composse | ✅ Done | `7b338d5` | — |

---

## 2026-09-28

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Hà Mạnh Tuân | Implement RAG-guided campaign benchmarking, async workflow runs, and role-based HITL enforcement | ✅ Done | `0cf41e1` | — |

---

## 2026-10-02

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Ninh Quang Minh | feat(ui): publish Minh prototype and MVP integration handoff<br/>fix(ai-log): import only human prompts and preserve unsent batches<br/>chore(repo): keep document archives and generated artifacts local<br/>docs: consolidate Minh branch and BE-AI UI handoff<br/>docs: retain Minh personal branch workflow for future sessions | ✅ Done | `7e3c008`, `31b02ca`, `dd364d2`, `c6c5490`, `83435c3` | — |

---

## 2026-10-03

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Hà Mạnh Tuân | feat: local demo server, CARLA integration, campaign engine, cross-platform test fix | ✅ Done | `cb6b3a9` | — |

---

## 2026-10-06

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | updated BE FE Bridge connect carla<br/>commit demo render | ✅ Done | `db7ce0a`, `68fa28f` | — |

---

## 2026-10-07

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | nối luồng BE agent | ✅ Done | `e472933` | — |

---

## 2026-10-10

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | Sync app from demo_fullstack_build-phase @fd1417f<br/>docs(guide): rewrite technical chapters around Scenario Forge<br/>writing Readme and Revise the documentation.<br/>Revise README for improved clarity and structure | ✅ Done | `a7e8441`, `1ffbf51`, `f180502`, `49a517d` | — |

---

## 2026-10-13

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | update workflow bridge simulator runner<br/>update bridge<br/>Update README to remove specific scenario example<br/>update .env.example<br/>update .env.example and backend README<br/>update deploy.yml<br/>fix(bridge): include --server in the pair command shown in the UI<br/>ci: require the VPS postgres container for production deploys<br/>ci: OpenAI on/off switch via repo variable OPENAI_ENABLED | ✅ Done | `7a358d6`, `20b27d6`, `c42a24f`, `3452dcd`, `97a0a65`, `e84166c`, `d0cd135`, `b1d674a`, `840563d` | — |

---

## 2026-10-14

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | update search test case RAG , filter test case | ✅ Done | `6abd415` | — |

---

## 2026-10-15

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | update auth, login Google, Fogot passwork and send mail otp<br/>feat: shared CARLA machine runtime and Run Replay<br/>bridge 0.8.0: install from the wheel served by the site<br/>bridge 0.8.1: a server typed without scheme means https<br/>Revert "bridge 0.8.1: a server typed without scheme means https"<br/>bridge 0.8.2: check CARLA through the carla client, not a bare TCP probe<br/>update preview simulator runner<br/>fix tag test case<br/>update setting OPENAI API KEY<br/>Update UI/UX landing page<br/>Update UI/UX<br/>update UI/UX<br/>update agent prompt service<br/>update<br/>x<br/>Update Hero.tsx<br/>Update role for Võ Minh Quân to 'Tech Lead · AI'<br/>update UI<br/>update UI<br/>update hero UI/UX<br/>update preview<br/>update preview test case<br/>update UI<br/>update agent, bridge<br/>update ADS<br/>add multi-agent planner<br/>fix bug gia tốc của xem khiến agent sinh lỗi<br/>update langGraph LLM, fix bug Scenario Runner | ✅ Done | `3e531f3`, `4885aa8`, `8cc2f5f`, `912d5c1`, `2b3f9f4`, `1f6c299`, `e97d06c`, `0904303`, `25b7061`, `08616a5`, `355fd7d`, `7be772a`, `96d2336`, `b86a7f3`, `f4686b8`, `8ecd911`, `30d36ae`, `a5f8705`, `c27e30e`, `1a99f7d`, `bba448c`, `01032ca`, `9236e38`, `0d68beb`, `f737400`, `b7f40c3`, `c505f5a`, `5ed43c4` | — |

---

## 2026-10-16

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | update bride<br/>bridge 0.9.1: rebuild wheel with shared→pair switch | ✅ Done | `4342f06`, `89be567` | — |

---

## 2026-10-17

| Member | Task | Status | Output | Time |
|--------|------|--------|--------|------|
| Võ Minh Quân | update bridge<br/>update bridge 0.9.2<br/>update bridge<br/>bridge 0.9.3<br/>Update README | ✅ Done | `9e38732`, `7283f36`, `e2c015a`, `e25e329`, `3d2c70e` | — |
