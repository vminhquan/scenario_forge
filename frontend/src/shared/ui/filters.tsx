"use client";

import { ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { Icon } from "@/shared/ui/icons";

export type FilterOption = { value: string; label: string };

/** Đóng `open` khi click ra ngoài `ref` hoặc khi nhấn Escape. */
function useDismiss(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) close(); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") close(); };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onPointer); document.removeEventListener("keydown", onKey); };
  }, [open, close]);
  return ref;
}

/** Nút mở + popover. Nút hiện giá trị đã chọn để thấy bộ lọc đang bật ngay cả khi popover đóng. */
function FilterPopover({ icon, label, summary, active, children }: {
  icon: Parameters<typeof Icon>[0]["name"]; label: string; summary: string; active: boolean; children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const ref = useDismiss(open, close);
  return (
    <div className="filter-menu" ref={ref}>
      <button
        type="button"
        className={`filter-trigger${active ? " active" : ""}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name={icon} size={14} />
        <span className="filter-trigger-label">{label}</span>
        {active && <span className="filter-trigger-value">{summary}</span>}
        <Icon name="chevronDown" size={14} />
      </button>
      {open && <div className="filter-popover" role="dialog" aria-label={label}>{children(close)}</div>}
    </div>
  );
}

/** Danh sách chọn nhiều; backend kết hợp các giá trị của một bộ lọc bằng OR. */
export function MultiFilter({ icon, label, options, selected, onChange, searchable = false }: {
  icon: Parameters<typeof Icon>[0]["name"]; label: string; options: FilterOption[]; selected: string[];
  onChange: (values: string[]) => void; searchable?: boolean;
}) {
  const [query, setQuery] = useState("");
  const first = options.find((option) => option.value === selected[0])?.label ?? selected[0];
  const summary = selected.length > 1 ? `${first} +${selected.length - 1}` : first ?? "";
  const shown = query.trim() ? options.filter((option) => option.label.toLowerCase().includes(query.trim().toLowerCase())) : options;
  const toggle = (value: string) => onChange(selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value]);

  return (
    <FilterPopover icon={icon} label={label} summary={summary} active={selected.length > 0}>
      {() => (
        <>
          {searchable && options.length > 6 && (
            <input className="filter-popover-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`Tìm ${label.toLowerCase()}…`} autoFocus />
          )}
          <div className="filter-options">
            {shown.length === 0 ? <div className="filter-empty">Không có lựa chọn</div> : shown.map((option) => (
              <label key={option.value} className="filter-option">
                <input type="checkbox" checked={selected.includes(option.value)} onChange={() => toggle(option.value)} />
                <span>{option.label}</span>
              </label>
            ))}
          </div>
          <div className="filter-popover-footer">
            <span className="muted">{selected.length ? `Đã chọn ${selected.length}` : "Chọn một hoặc nhiều"}</span>
            <button type="button" className="text-button" disabled={!selected.length} onClick={() => onChange([])}>Bỏ chọn</button>
          </div>
        </>
      )}
    </FilterPopover>
  );
}

export type DateRange = { from: string; to: string };

/** Ngày yyyy-mm-dd của hôm nay trừ `days`, theo giờ địa phương (giống <input type="date">). */
function localDay(daysAgo: number) {
  const day = new Date();
  day.setDate(day.getDate() - daysAgo);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}
const PRESETS = [
  { label: "Hôm nay", days: 0 },
  { label: "7 ngày qua", days: 6 },
  { label: "30 ngày qua", days: 29 },
];

/** Đặt `<prefix>_from` / `<prefix>_to` theo trọn ngày địa phương. `<prefix>_to` không bao gồm: là ngày sau `to`. */
export function appendDayRange(query: URLSearchParams, prefix: string, range: DateRange) {
  if (range.from) query.set(`${prefix}_from`, new Date(`${range.from}T00:00:00`).toISOString());
  if (range.to) {
    const end = new Date(`${range.to}T00:00:00`);
    end.setDate(end.getDate() + 1);
    query.set(`${prefix}_to`, end.toISOString());
  }
}

export function formatDay(value: string) {
  const [year, month, day] = value.split("-");
  return `${day}/${month}/${year}`;
}

export function dateRangeSummary(range: DateRange) {
  const preset = PRESETS.find((item) => range.from === localDay(item.days) && range.to === localDay(0));
  if (preset) return preset.label;
  if (range.from && range.to) return `${formatDay(range.from)} – ${formatDay(range.to)}`;
  if (range.from) return `Từ ${formatDay(range.from)}`;
  return range.to ? `Đến ${formatDay(range.to)}` : "";
}

/** Bộ lọc ngày: các mốc chọn nhanh và khoảng từ/đến tùy chọn (tính cả hai ngày). */
export function DateFilter({ value, onChange, label = "Ngày tạo" }: { value: DateRange; onChange: (range: DateRange) => void; label?: string }) {
  return (
    <FilterPopover icon="clock" label={label} summary={dateRangeSummary(value)} active={Boolean(value.from || value.to)}>
      {(close) => (
        <>
          <div className="filter-presets">
            {PRESETS.map((preset) => {
              const range = { from: localDay(preset.days), to: localDay(0) };
              const chosen = value.from === range.from && value.to === range.to;
              return (
                <button key={preset.label} type="button" className={`filter-preset${chosen ? " active" : ""}`} onClick={() => { onChange(range); close(); }}>
                  {preset.label}
                </button>
              );
            })}
          </div>
          <div className="filter-date-range">
            <label>Từ ngày<input type="date" value={value.from} max={value.to || undefined} onChange={(event) => onChange({ ...value, from: event.target.value })} /></label>
            <label>Đến ngày<input type="date" value={value.to} min={value.from || undefined} onChange={(event) => onChange({ ...value, to: event.target.value })} /></label>
          </div>
          <div className="filter-popover-footer">
            <span className="muted">Tính cả ngày cuối</span>
            <button type="button" className="text-button" disabled={!value.from && !value.to} onClick={() => onChange({ from: "", to: "" })}>Bỏ chọn</button>
          </div>
        </>
      )}
    </FilterPopover>
  );
}

export type FilterChip = { key: string; label: string; onRemove: () => void };

/** Số kết quả, mỗi giá trị đang lọc một chip có thể bỏ, và nút "xóa tất cả".
 * Luôn được render để bảng không bị nhảy. */
export function AppliedFilters({ count, chips, onClearAll, children }: {
  count: ReactNode; chips: FilterChip[]; onClearAll: () => void; children?: ReactNode;
}) {
  return (
    <div className="filter-summary" aria-live="polite">
      <span className="filter-count">{count}</span>
      {chips.map((chip) => (
        <span key={chip.key} className="filter-chip">
          {chip.label}
          <button type="button" aria-label={`Bỏ lọc ${chip.label}`} onClick={chip.onRemove}><Icon name="x" size={12} /></button>
        </span>
      ))}
      {chips.length > 0 && <button type="button" className="text-button filter-clear" onClick={onClearAll}>Xóa tất cả</button>}
      {children}
    </div>
  );
}
