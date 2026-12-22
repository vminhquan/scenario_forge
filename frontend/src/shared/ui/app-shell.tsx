"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, ReactNode, useEffect, useState } from "react";

import {
  ProjectMenu,
  useProjectActions,
} from "@/features/projects/project-actions";
import { isGuest } from "@/lib/api";
import { labels, useSession } from "@/shared/auth/session-context";
import { AccountDialog } from "@/features/account/account-dialog";
import { LlmSettingsDialog } from "@/features/llm-settings/llm-settings-dialog";
import { closeLlmSettings, openLlmSettings, useLlmSettings } from "@/features/llm-settings/llm-store";
import { ErrorNotice, initials, Loading } from "@/shared/ui/components";
import { Icon, IconName } from "@/shared/ui/icons";
import { innerPath, projectIdOf, projectPath } from "@/shared/ui/project-path";

// Hiện khi thành viên có ít nhất một trong các quyền được liệt kê.
type NavItem = {
  href: string;
  label: string;
  icon: IconName;
  permission: string | string[];
  // Section mà mục này vẫn được tô sáng, khi khác với `href`.
  section?: string;
};

// Các tính năng trong project đang mở; hiện ở thanh điều hướng thứ hai (của project).
const projectNavigation: NavItem[] = [
  // Bước đầu tiên của project: chọn Scenario Forge Bridge hoặc các map CARLA có sẵn.
  { href: "/start-up", label: "Start up", icon: "power", permission: "testcase:read" },
  { href: "/dashboard", label: "Tổng quan", icon: "grid", permission: "testcase:read" },
  // Mở một agent session mới; danh sách session (/test-case-builder) và trang chi tiết vẫn thuộc section này.
  { href: "/test-case-builder/create", section: "/test-case-builder", label: "Test Case Builder", icon: "file", permission: "testcase:read" },
  // Các test case đã duyệt từ luồng review của Test Case Builder.
  { href: "/test-suite", label: "Test Suite", icon: "tick", permission: "testcase:read" },
  // Các run tạo từ lựa chọn trong Test Suite; trang chi tiết run vẫn thuộc section này.
  { href: "/simulator-runs", label: "Simulator Runner", icon: "activity", permission: "testcase:read" },
  { href: "/users", label: "Phân quyền", icon: "users", permission: "member:read" },
];
const SUPPORT_EMAIL = "vmquan44@gmail.com";
const SUPPORT_PHONE = "0397154405";

function isActive(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(`${href}/`);
}

// `item.href` là đường dẫn trong project; `pathname` là đường dẫn hiện tại trong project.
function NavLink({ item, pathname, projectId }: { item: NavItem; pathname: string; projectId: number }) {
  return (
    <Link
      href={projectPath(projectId, item.href)}
      className={`nav-item ${isActive(pathname, item.section ?? item.href) ? "active" : ""}`}
    >
      <span className="nav-icon">
        <Icon name={item.icon} />
      </span>
      {item.label}
    </Link>
  );
}

export function ProtectedShell({ children }: { children: ReactNode }) {
  const { session, ready, can, logout } = useSession();
  const pathname = usePathname();
  const router = useRouter();
  const [find, setFind] = useState("");
  const [accountOpen, setAccountOpen] = useState(false);
  // Cài đặt AI (key OpenAI / model riêng): tải một lần mỗi session.
  // Dấu chấm nhắc nhập key khi hệ thống không cấp sẵn.
  const llm = useLlmSettings();
  // Sửa / rời / xóa mà không cần quay lại danh sách project; rời hoặc xóa thì quay về danh sách.
  const projectActions = useProjectActions((action) => {
    if (action !== "edit") router.replace("/projects");
  });

  useEffect(() => {
    if (ready && !session) router.replace("/login");
  }, [ready, session, router]);
  useEffect(() => {
    // Trang project (/projects/{id}/…) tự chọn project của mình; trang khác mà chưa có project thì về danh sách.
    if (ready && session && !session.active_project && pathname !== "/projects" && projectIdOf(pathname) === null)
      router.replace("/projects");
  }, [ready, session, pathname, router]);
  if (!ready || !session)
    return (
      <main className="route-loading">
        <Loading text="Đang xác thực phiên làm việc…" />
      </main>
    );

  const project = session.active_project;
  // Trang dưới /projects/{id}/ thuộc project đó; thanh điều hướng project hiện khi nó là project đang hoạt động.
  const urlProjectId = projectIdOf(pathname);
  const insideProject = Boolean(project) && urlProjectId !== null && project?.id === urlProjectId;
  const inner = innerPath(pathname);
  // Trang chi tiết test case (/test-cases/…) thuộc section Test Suite.
  const sectionPath = inner.startsWith("/test-cases/") ? "/test-suite" : inner;
  const activeItem = projectNavigation.find((item) => isActive(sectionPath, item.section ?? item.href));
  const activeProjects = session.projects.filter((item) => item.status === "ACTIVE");
  const allowed = (item: NavItem) =>
    (Array.isArray(item.permission) ? item.permission : [item.permission]).some((permission) => can(permission));

  // Trang project tự chuyển project đang hoạt động sang project trên URL.
  function openProject(id: number) {
    router.push(projectPath(id, "/dashboard"));
  }
  function submitFind(event: FormEvent) {
    event.preventDefault();
    const query = find.trim();
    router.push(
      projectPath(urlProjectId ?? project?.id ?? 0, query ? `/test-suite?${new URLSearchParams({ q: query }).toString()}` : "/test-suite"),
    );
  }

  return (
    <div className={`shell ${insideProject ? "with-project-nav" : ""}`}>
      <aside className="rail" aria-label="Điều hướng chính">
        <Link className="rail-brand" href="/projects" title="Scenario Forge">
          {/* Lockup quá rộng cho rail 76px: dùng biểu tượng S trắng cùng bộ nhận diện. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/landing/logo-symbol-white.svg" alt="Scenario Forge" />
        </Link>
        <Link
          href="/projects"
          className={`rail-item ${pathname === "/projects" ? "active" : ""}`}
          title="Tất cả Project"
        >
          <Icon name="folder" />
          <span>Projects</span>
        </Link>
        {activeProjects.length > 0 && <div className="rail-divider" />}
        <nav className="rail-projects" aria-label="Project của bạn">
          {activeProjects.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`rail-project ${item.id === urlProjectId ? "active" : ""}`}
              title={`${item.name} · ${labels.role[item.role]}`}
              aria-label={`Mở Project ${item.name}`}
              onClick={() => openProject(item.id)}
            >
              {initials(item.name)}
            </button>
          ))}
        </nav>
        <div className="rail-footer">
          <button
            type="button"
            className={`rail-item rail-llm ${llm.dialogOpen ? "active" : ""}`}
            title={llm.keyMissing ? "Cài đặt AI · cần nhập API key OpenAI" : "Cài đặt AI"}
            aria-label={llm.keyMissing ? "Cài đặt AI (cần nhập API key)" : "Cài đặt AI"}
            aria-haspopup="dialog"
            onClick={openLlmSettings}
          >
            <Icon name="settings" />
            <span className="rail-llm-label">Cài đặt AI</span>
            {llm.keyMissing && <span className="rail-dot" aria-hidden="true" />}
          </button>
          <button
            type="button"
            className={`avatar rail-avatar ${accountOpen ? "active" : ""}`}
            title={`Thông tin cá nhân · ${session.user.display_name ? `${session.user.display_name} · ` : ""}${session.user.email}`}
            aria-label="Thông tin cá nhân"
            aria-haspopup="dialog"
            onClick={() => setAccountOpen(true)}
          >
            {initials(session.user.display_name || session.user.email)}
          </button>
          <button
            className="rail-logout"
            title="Đăng xuất"
            aria-label="Đăng xuất"
            onClick={async () => {
              await logout();
              router.replace("/login");
            }}
          >
            <Icon name="logout" />
          </button>
        </div>
      </aside>
      {accountOpen && <AccountDialog onClose={() => setAccountOpen(false)} />}
      {llm.dialogOpen && <LlmSettingsDialog onClose={closeLlmSettings} />}

      {insideProject && project && (
        <aside
          className="project-nav"
          aria-label={`Tính năng của ${project.name}`}
        >
          <div className="project-nav-head">
            <span className="project-nav-avatar">{initials(project.name)}</span>
            <div className="project-nav-title">
              <strong title={project.name}>{project.name}</strong>
              <span>{project.code}</span>
            </div>
            <ProjectMenu
              project={project}
              disabled={projectActions.busy}
              onAction={(action) => void projectActions.run(project, action)}
            />
          </div>
          <div className="project-nav-role">
            <span className="pill">{labels.role[project.role]}</span>
            {project.is_owner && <span className="pill">Người tạo</span>}
          </div>
          {can("testcase:read") && (
            <form className="find" onSubmit={submitFind}>
              <Icon name="search" />
              <input
                aria-label="Tìm trong Test Suite"
                value={find}
                onChange={(event) => setFind(event.target.value)}
                placeholder="Tìm trong Test Suite…"
              />
              <kbd>↵</kbd>
            </form>
          )}
          {projectNavigation.filter(allowed).map((item) => (
            <NavLink key={item.href} item={item} pathname={sectionPath} projectId={project.id} />
          ))}
          <div className="nav-support" aria-label="Hỗ trợ">
            <span className="nav-support-title">Hỗ trợ</span>
            <a className="nav-support-link" href={`mailto:${SUPPORT_EMAIL}`}>
              <Icon name="mail" size={14} />{SUPPORT_EMAIL}
            </a>
            <a className="nav-support-link" href={`tel:${SUPPORT_PHONE}`}>
              <Icon name="phone" size={14} />{SUPPORT_PHONE}
            </a>
          </div>
        </aside>
      )}

      <div className="content">
        <header className="topbar">
          <div className="crumb">
            {insideProject && project ? project.name : "Scenario Forge"}
            <span>/</span>
            <strong>
              {insideProject
                ? (activeItem?.label ?? "Không gian làm việc")
                : "Projects"}
            </strong>
          </div>
        </header>
        {isGuest(session.user) && (
          <div className="guest-banner" role="status">
            <span>Bạn đang dùng thử bằng tài khoản khách. Dữ liệu sẽ bị xoá sau 7 ngày không hoạt động.</span>
            <Link href="/register">Đăng ký để giữ lại dữ liệu</Link>
          </div>
        )}
        {projectActions.error && (
          <div className="main" style={{ paddingBottom: 0 }}>
            <ErrorNotice>{projectActions.error}</ErrorNotice>
          </div>
        )}
        {children}
      </div>
      {projectActions.dialogs}
    </div>
  );
}
