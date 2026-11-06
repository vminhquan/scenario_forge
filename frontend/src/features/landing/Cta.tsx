import { links, nav } from "./content";
import { ButtonLink, Reveal, SectionDivider } from "./ui";

export function Cta() {
  return (
    <section className="relative px-4 pt-24 pb-24 sm:px-6 sm:pt-32">
      <SectionDivider />
      <Reveal className="relative mx-auto max-w-6xl overflow-hidden rounded-3xl border border-(--lp-line) bg-white px-6 py-20 text-center sm:py-24">
        <div aria-hidden className="lp-bg-grid absolute inset-0" />
        <div
          aria-hidden
          className="lp-pastel absolute inset-x-0 top-0 h-72 blur-2xl"
        />
        <div className="relative">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/landing/logo-symbol.svg"
            alt=""
            className="mx-auto h-12 w-auto"
          />
          <h2 className="lp-text-gradient mx-auto mt-6 max-w-2xl text-3xl font-semibold tracking-tight text-balance sm:text-5xl">
            Hãy bắt đầu ngay hôm nay
          </h2>
          <p className="mx-auto mt-4 max-w-xl text-lg text-(--lp-muted)">
            Tạo tài khoản miễn phí và bắt đầu kiểm thử xe tự lái của bạn với
            Scenario Forge.
          </p>
          <div className="mt-10 flex flex-wrap justify-center gap-3">
            <ButtonLink href={links.app}>Đăng nhập ứng dụng</ButtonLink>
            <ButtonLink href={links.register} variant="ghost">
              Tạo tài khoản
            </ButtonLink>
          </div>
        </div>
      </Reveal>
    </section>
  );
}

export function Footer() {
  return (
    <footer className="border-t border-(--lp-line)">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-10 text-sm text-(--lp-muted) sm:px-6 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/landing/logo-lockup.svg"
            alt="Scenario Forge"
            className="h-6 w-auto opacity-80"
          />
          <span>© 2026 · P-065</span>
        </div>
        <ul className="flex flex-wrap gap-x-5 gap-y-2">
          {nav.map((n) => (
            <li key={n.href}>
              <a href={n.href} className="hover:text-black">
                {n.label}
              </a>
            </li>
          ))}
          <li>
            <a href={links.app} className="hover:text-black">
              Đăng nhập
            </a>
          </li>
        </ul>
      </div>
    </footer>
  );
}
