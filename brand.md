# SnapInsight brand sheet

Derived from `static/style.css` and `templates/base.html`. If this file and your taste disagree, this file wins. Change the CSS and this file together.

## Type
- Display and every price or figure: **Space Grotesk** 500/700 (Google Fonts `<link>` in `base.html`), fallback system sans. Tight leading (1.08-1.2), letter-spacing -0.02 to -0.04em.
- Body: `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`, 16px, line-height 1.6.
- Scale (px): 12-13 (table headers, badges, notes) / 14 / 16 / 20 / 28 / 44. Prices in tables 22 (32 on phone cards). Always `font-variant-numeric: tabular-nums` on numbers.

## Colour (CSS variables in `:root`)
| Role | Hex |
|---|---|
| Page background | `#f7f7f4` |
| Surface (header, footer, tables, cards) | `#ffffff` |
| Table header band | `#f1f1ec` |
| Ink / navy trust colour | `#14213d` (secondary ink `#33415c`) |
| Muted text | `#5c677d` (5.6:1 on white; use only at 13px and up) |
| Teal action colour (buttons, links, focus) | `#0f7b6c`, hover `#0b5f54`, tint `#d5ebe7` |
| Rules | `#dfe2e6`, stronger `#c4c9d1` |
| **Data badge (the only badge colour)** | background `#7a4300`, text `#ffffff` (8.0:1) |

Teal means "you can act here". Navy is for text and structure. The amber-brown badge colour is used for data badges only, never for buttons, links or decoration.

## Space, borders, radius
- Spacing on a 4/8px scale: 4, 8, 12, 16, 24, 32, 48, 56.
- 1px rules in `#dfe2e6` between rows; a 2px navy rule on top of each table or card. No drop shadows.
- Radius: 6px on buttons and chips, 2px on badges, 0 on data tables and cards. Never pill-shaped.
- Touch targets at least 44px (buttons 48px on phones).

## Tables
- One markup, real `<table>` with `<th scope>`; at 600px and below CSS restyles each row as a stacked card using `data-label`.
- Sticky header row inside its own scroll box (`.scroll-table`), 12px uppercase header labels, compact 8px row padding, 1px borders.
- Hierarchy: monthly price strongest (Space Grotesk 22px bold), total over contract and "per GB" secondary (15px, `#33415c`), notes 13px muted.
- Every price and figure uses tabular figures and right alignment; text columns are left aligned.
- "See deal" is the only teal button, always `rel="sponsored nofollow noopener"`, with a screen-reader-only plan name.

## Badges
- Data only, worked out at build time in `snapinsight/site/table_badges.py`: Cheapest, Lowest in 90 days, Most data per £ (SIM-only); Cheapest, Lowest price per GB (eSIM); Cheapest, Fastest (broadband).
- Compared within one table only; ties all get the badge; tables with one row get none; unlimited is excluded from per-£ and per-GB badges.
- 12px, weight 600, 4px 6px padding, one colour (above). No opinions ("Best", "Top pick", "Recommended").

## News callout and secondary labels
- "What this means for your bill" (`.bill-callout`): a plain box like the facts strip: white surface, 1px `#c4c9d1` border, 2px navy top rule, no side stripe, no radius, no shadow. Heading 20px, text 16px ink, a quiet 13px muted line with the post date, and a teal link to the news post. At most 2 per page, separated by a 1px rule. It carries no badge colour and no icon. Text is plain and has no figures (the checker forbids them).
- Secondary table labels such as "Symmetrical" are quiet text (13px, secondary ink, weight 600) under the speed. They never use the data-badge colour, which stays reserved for the comparison badges above. "Symmetrical" is worked out at build time from a deal's own two speeds.
- Broadband provider pages reuse the facts strip for network, CGNAT and router, confirmed facts only.

## Facts strip and price changes
- "What you get" strip (`.facts-strip`): 2px navy top rule, 1px rules between facts, label 12px uppercase, value in Space Grotesk 500, a tiny "Source, checked <date>" link under each. Phone: one stacked row per fact. Only confirmed facts appear; no "not confirmed" filler, and no strip at all when nothing is confirmed.
- Price changes page reuses the deal table (`table.deals.changes`): old price quiet and regular weight, arrow, new price bold. No badge colour (it is for data badges only) and no up/down colour coding.

## Never do
- Gradients, glows, glassmorphism, emoji or sparkle icons, stock photos.
- Opinion badges or made-up numbers; if a figure is missing, say it is not confirmed.
- Remove an affiliate disclosure or `rel="sponsored"`.
- Add a second badge colour, a third font, or pills on everything.
- Hide table content behind JavaScript, or let a page scroll sideways at 390px.
