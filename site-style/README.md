# site-style

This folder was the repo w0ts/site-style until 2026-12-02: it now lives in the w0ts.github.io repo (its history came with it), and its URLs are unchanged.

common.css: the one minimal style of the w0ts sites: Claude Voice, Grids for Max for Live, Jank, Optimist, Track
Kommander, VCVRack Holon.ist, Wishes. Each site loads it by URL (https://w0ts.github.io/site-style/common.css) and sets
only its accent.

switcher.js: the project switcher, a caret after the title in the title bar that opens "Switch project" (a search field
and every w0ts project, the current one ticked). The list is https://w0ts.github.io/projects.json (w0ts.github.io repo:
add a project there and on its index.html). Every page of every site loads it with one line in its head:

```html
<script src="https://w0ts.github.io/site-style/switcher.js" defer></script>
```

It also counts visits, without cookies: on the live host w0ts.github.io (never a local preview), every page but a
`privacy.html` loads Umami Cloud (the numbers: cloud.umami.is → Websites → w0ts; one project = a filter on its path) and,
while the two are compared, Cloudflare Web Analytics (dash.cloudflare.com → Analytics & Logs → Web Analytics). A page
without the switcher is not counted.

To keep your own visits out of both counts, open https://w0ts.github.io/?nostats once in each browser (`?nostats=0`
undoes it). It covers every w0ts site, until that browser's site data is cleared.
A small icon at the bottom right of every page (crossed-out bars) shows that this browser is not counted.

Umami also gets two click events, each with the link's address: `download` (a link to a file) and `releases page` (a
link to a GitHub releases page). Files a page makes itself (a built kit or patch) are never reported.
