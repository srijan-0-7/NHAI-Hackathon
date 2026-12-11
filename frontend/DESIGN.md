---
name: RAKSHAK
description: "Flat, dense, quiet. A review tool for highway engineers, styled after a government engineering portal: white canvas, charcoal type, one navy accent, square corners, 1px hairlines, a thin tricolour strip at the very top. Derived from the Carbon-based IBM DESIGN.md in VoltAgent/awesome-design-md (MIT) and re-tinted for an Indian government context."

colors:
  primary: "#0b3d91"        # navy – primary buttons, links, selected tab, focus
  primary-hover: "#082f70"
  on-primary: "#ffffff"
  ink: "#161616"
  ink-muted: "#525252"
  ink-subtle: "#8d8d8d"
  canvas: "#ffffff"
  surface-1: "#f4f4f4"
  surface-2: "#e8e8e8"
  hairline: "#e0e0e0"
  hairline-strong: "#c6c6c6"
  strip-saffron: "#ff9933"  # top strip only
  strip-green: "#138808"    # top strip only
  ok: "#198038"
  ok-bg: "#defbe6"
  differs: "#8a3800"
  differs-bg: "#fff2e8"
  missing: "#a2191f"
  missing-bg: "#fff1f1"
  critical: "#a2191f"
  major: "#b8470a"
  minor: "#8e6a00"
  advisory: "#525252"

typography:
  family: "IBM Plex Sans; Devanagari: IBM Plex Sans Devanagari; numbers & chainages: IBM Plex Mono"
  page-title: { size: 28px, weight: 300 }
  section-title: { size: 16px, weight: 600 }
  body: { size: 14px, weight: 400, lineHeight: 1.43, letterSpacing: 0.16px }
  caption: { size: 12px, weight: 400, letterSpacing: 0.32px }
  label: { size: 12px, weight: 600 }

rounded: { none: 0px, tag: 2px }
spacing: { base: 4px, xs: 8px, sm: 12px, md: 16px, lg: 24px, xl: 32px }
elevation: "None. Hierarchy comes from hairlines and the canvas / surface-1 change. Side panels get one hairline, never a shadow."
motion: "120 ms ease-out on colour and background only; panels fade in 120 ms. Respect prefers-reduced-motion."
---

## Rules

1. **One accent.** Navy is for the primary action, links, the selected tab and focus. Severity colours appear only on severity tags and register cells.
2. **Square.** 0 px corners on buttons, inputs, cards and tables; 2 px on small tags.
3. **No shadows, no gradients.** The only decoration is the 3 px saffron–white–green strip at the top of the page.
4. **Few words.** A heading, a number, a table. Method notes live behind a "Method" disclosure, not in paragraphs above the data. No banners and no repeated disclaimers: one line in the footer says the tool assists the officer.
5. **Numbers in mono.** Chainages (Km 12+345), formulas, hashes.
6. **Dense, aligned tables.** 32 px rows, sticky headers, left-aligned text, right-aligned numbers.
7. **Keyboard first.** Tabs with ←/→; observations with J/K (next/previous), / for search, Esc closes a panel.
8. **Status visible.** A thin progress bar while a review runs; counts on tabs and filters.
9. **Sentence case** everywhere; no all-caps eyebrows.
10. **No emblem, no NHAI logo.** The tool is built for NHAI and does not present itself as an NHAI site.
