import {
  ActivityIcon,
  ArchiveRestoreIcon,
  BellIcon,
  CalendarClockIcon,
  CloudUploadIcon,
  DatabaseIcon,
  FolderTreeIcon,
  GaugeIcon,
  HistoryIcon,
  KeyRoundIcon,
  ScrollTextIcon,
  ServerIcon,
  SettingsIcon,
  ShieldCheckIcon,
  TimerResetIcon,
  UsersIcon,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    label: "Protect",
    items: [
      { href: "/overview", label: "Overview", icon: GaugeIcon },
      { href: "/jobs", label: "Backup jobs", icon: ShieldCheckIcon },
      { href: "/schedules", label: "Schedules", icon: CalendarClockIcon },
      { href: "/history", label: "Backup history", icon: HistoryIcon },
      { href: "/restore", label: "Restore Center", icon: ArchiveRestoreIcon },
    ],
  },
  {
    label: "Sources",
    items: [
      { href: "/servers", label: "Servers", icon: ServerIcon },
      { href: "/databases", label: "Databases", icon: DatabaseIcon },
      { href: "/files", label: "File sources", icon: FolderTreeIcon },
    ],
  },
  {
    label: "Storage and safety",
    items: [
      { href: "/destinations", label: "Destinations", icon: CloudUploadIcon },
      { href: "/retention", label: "Retention", icon: TimerResetIcon },
      { href: "/security", label: "Encryption", icon: KeyRoundIcon },
      { href: "/notifications", label: "Notifications", icon: BellIcon },
    ],
  },
  {
    label: "Organization",
    items: [
      { href: "/team", label: "Team", icon: UsersIcon },
      { href: "/audit", label: "Audit log", icon: ScrollTextIcon },
      { href: "/settings", label: "Settings", icon: SettingsIcon },
    ],
  },
];

export const ADMIN_NAV: NavItem[] = [{ href: "/admin/system", label: "System", icon: ActivityIcon }];

/** The nav item a path belongs to: the longest matching prefix. */
export function activeHref(pathname: string): string | null {
  const path = pathname.replace(/\/+$/, "") || "/";
  const hrefs = [...NAV.flatMap((g) => g.items), ...ADMIN_NAV].map((i) => i.href);
  return hrefs.filter((h) => path === h || path.startsWith(`${h}/`)).sort((a, b) => b.length - a.length)[0] ?? null;
}
