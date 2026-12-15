---
name: "PharmaPulse"
description: "Calm, trustworthy healthcare SaaS design system for pharmacy inventory, batch tracking, and expiry monitoring, adapted from a deep-teal and pale blue-grey mobile healthcare aesthetic."
---

# PharmaPulse Design System

## Overview

PharmaPulse is a desktop-first Pharmacy Stock & Expiry Monitor SaaS platform built for clinical pharmacists, inventory managers, and pharmacy operations teams. Adapted from the attached mobile healthcare reference, the system pairs deep clinical teal (`#0E4D55`) and calm turquoise accents (`#147D87`) with crisp white cards on a pale blue-grey canvas (`#EDF3F6`). The visual style is **Corporate / Modern Minimalism**: generous whitespace, rounded 12–16px card geometry, subtle hairline borders, and zero decorative clutter so dense batch, expiry, and stock tables remain effortless to scan under operational pressure.

## Colors

The palette preserves the reference image's deep clinical teal (`#0E4D55`) for primary actions, active navigation pills, and key highlight cards, balanced by a pale blue-grey workspace background (`#EDF3F6`) and pure white data surfaces (`#FFFFFF`). Semantic status colors are strictly reserved for inventory health: green for healthy stock, amber for expiring-soon or low-stock warnings, and red for expired or critical stockouts.

- **Primary (`#0E4D55`):** Deep clinical teal for primary CTAs, active sidebar items, and brand anchors.
- **Turquoise (`#147D87`):** Minimal line icons, secondary links, and subtle interactive highlights.
- **Surfaces:** Pale blue-grey (`#EDF3F6`) workspace canvas with crisp white (`#FFFFFF`) cards and soft ice-teal (`#E6EFF3`) icon wells and nested tiles.
- **Semantic Status:** Green (`#047857` / `#ECFDF5`) for healthy stock, Amber (`#B45309` / `#FFFBEB`) for warnings, Red (`#BA1A1A` / `#FEE2E2`) for expired/critical alerts.

```yaml
colors:
  turquoise: "#147D87"
  on-turquoise: "#FFFFFF"
  teal-tint: "#E6F2F4"
  on-teal-tint: "#0E4D55"
  success: "#047857"
  on-success: "#FFFFFF"
  success-container: "#ECFDF5"
  on-success-container: "#065F46"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  warning-container: "#FFFBEB"
  on-warning-container: "#92400E"
  error: "#BA1A1A"
  on-error: "#FFFFFF"
  error-container: "#FEE2E2"
  on-error-container: "#991B1B"
  light:
    primary: "#0E4D55"
    on-primary: "#FFFFFF"
    primary-container: "#00353B"
    on-primary-container: "#FFFFFF"
    secondary: "#4E6265"
    on-secondary: "#FFFFFF"
    secondary-container: "#CEE4E7"
    on-secondary-container: "#104E56"
    background: "#EDF3F6"
    on-background: "#132428"
    surface: "#EDF3F6"
    on-surface: "#132428"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F5F9FA"
    surface-container: "#E6EFF3"
    surface-container-high: "#DCE7EC"
    on-surface-variant: "#52656B"
    outline: "#627177"
    outline-variant: "#D5E1E6"
  dark:
    primary: "#99D0D9"
    on-primary: "#00363D"
    primary-container: "#0E4D55"
    on-primary-container: "#E0F4F7"
    secondary: "#B5CACE"
    on-secondary: "#203337"
    secondary-container: "#374A4D"
    on-secondary-container: "#D1E6EA"
    background: "#111617"
    on-background: "#E4ECEE"
    surface: "#111617"
    on-surface: "#E4ECEE"
    surface-container-lowest: "#181E20"
    surface-container-low: "#1E2527"
    surface-container: "#242D30"
    surface-container-high: "#2C3639"
    on-surface-variant: "#A8B8BD"
    outline: "#7C8E94"
    outline-variant: "#334044"
```

## Typography

**Mulish** provides crisp geometric clarity for page titles, KPI figures, and section headers. **Instrument Sans** is used for all functional UI copy, table cells, form inputs, and navigation labels due to its high legibility at compact sizes. **Source Code Pro** is reserved for batch numbers, NDC/SKU codes, invoice IDs, and timestamps. All numeric columns and KPI figures use `tabular-nums` for vertical alignment.

```yaml
typography:
  display-lg:
    fontFamily: "Mulish"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 44px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Mulish"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Mulish"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 32px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Mulish"
    fontSize: 20px
    fontWeight: 700
    lineHeight: 28px
    letterSpacing: -0.15px
  title-lg:
    fontFamily: "Mulish"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Instrument Sans"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Instrument Sans"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 16px
    letterSpacing: 0.1px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.25px
  mono-md:
    fontFamily: "Source Code Pro"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

The desktop-first application shell uses a fixed collapsible left sidebar (`260px` expanded, `76px` collapsed) paired with a sticky `64px` top header bar and a fluid main content area (`max-w-[1440px]`) on a 12-column responsive grid. All spacing follows a strict `4px` / `8px` grid rhythm. On tablet (`<1024px`) and mobile (`<768px`), the sidebar collapses into a slide-over drawer and multi-column KPI and table toolbars stack cleanly.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 24px
  page-margin: 24px
```

## Elevation & Depth

Cards and panels rely on crisp white surfaces (`light-surface-container-lowest`) separated from the pale blue-grey canvas (`light-surface`) by thin `1px` borders (`light-outline-variant`) and subtle, diffused ambient shadows (`0 2px 10px rgba(14, 77, 85, 0.04)`). Excessive gradients and backdrop-blur glassmorphism are strictly avoided to preserve clinical clarity.

## Shapes

Cards, drawers, and modal dialogs use generous 12px–16px rounded corners (`md` and `lg`) matching the reference mobile healthcare cards. Form inputs, dropdowns, and buttons use `8px`–`12px` corners, while status badges, avatars, and active navigation pills use `9999px` (`full`).

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Interactions are crisp and understated—hover and active states respond in `100ms`, while drawers and modals enter smoothly over `220ms` with a decelerating curve. Nothing loops or pulses decoratively.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone:** Calm, clinical, and operational—direct and unambiguous without marketing fluff.
- **Capitalisation:** Sentence case for table headers, descriptions, and empty states; Title Case for navigation items and page titles.
- **Terminology:** Use authentic pharmacy terms consistently (`Batch / Lot #`, `FEFO` [First Expired, First Out], `Reorder Point`, `Unit Cost`, `Dispensed`, `Quarantined`, `Controlled Substance`).
- **Actions:** Verb-first labels (`Add Medicine`, `Record Purchase`, `Quarantine Batch`, `Export Expiry Report`).
- **Numbers & Dates:** Tabular numerals for all quantities and currency (`$1,420.50`), ISO-clear dates (`Dec 14, 2026` or `2026-12-14` for batch expiry).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Alert** → `@components/alert.html` — `alert-info`
- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Date Picker** → `@components/date-picker.html` — `date-picker-default`, `date-picker-range`, `date-picker-with-time`
- **Drawer** → `@components/drawer.html` — `drawer-left`
- **Dropdown Menu** → `@components/dropdown-menu.html` — `dropdown-menu-standard`, `dropdown-menu-with-icon`, `dropdown-menu-with-submenu`
- **Modal** → `@components/modal.html` — `modal-standard`, `modal-alert`, `modal-drawer`
- **Searchbar** → `@components/searchbar.html` — `searchbar-standard`, `searchbar-with-suggestions`
- **Skeleton** → `@components/skeleton.html` — `skeleton-text`, `skeleton-card`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`

## Do's and Don'ts

- **Do** use deep teal (`light-primary`) for primary CTAs and active sidebar items, and turquoise (`turquoise`) for minimal line icons.
- **Do** keep cards crisp white with thin borders (`border-light-outline-variant`) on the pale blue-grey background (`bg-light-surface`).
- **Don't** use `backdrop-blur`, heavy glassmorphism, or decorative multi-stop gradients.
- **Don't** add unnecessary charts when a clear KPI card or structured data table communicates the operational state faster.
