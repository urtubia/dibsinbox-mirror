# Brand

**Icon: "tonal stack".** Three rounded bars on the brand orange; the middle one, in white, is
pulled out to the right: one email claimed from the pile.

| File | Use |
|---|---|
| [`icon.svg`](icon.svg) | The icon with rounded corners (favicon, connector icon, anywhere shown as-is). |
| [`icon-square.svg`](icon-square.svg) | Full bleed, for platforms that round icons themselves (iOS, macOS, Android launchers, app stores). |
| [`icon-maskable.svg`](icon-maskable.svg) | Full bleed with the mark scaled into the central safe zone (Android "maskable" icons). |
| [`mark.svg`](mark.svg) | The bars alone, without a background (in the app's wordmark). |
| [`og-image.svg`](og-image.svg) | The landing page's 1200×630 link preview (Open Graph / X), rendered to `landing/public/og-image.png`. |

**Colors**

| | Hex |
|---|---|
| Orange (background, app primary) | `#E85E00` |
| Dark orange (back bars) | `#A94400` |
| White (claimed bar) | `#FFFFFF` |

The PNG icons and `favicon.ico` in `frontend/public/` (and the copies in `landing/public/`) are generated from these files:

```bash
cd frontend && npm run icons
```
