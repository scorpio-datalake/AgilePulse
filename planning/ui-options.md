# UI options

Status: research — no kit chosen, no pages changed

The screens look unfinished because the visual system is a token sheet, not a component kit. This note compares replacements that could sit on the current FastAPI and Jinja app. It does not pick one to build.

## What we ship now

`app/templates/base.html` is a Jinja layout. It loads three static files from the same process: `app/static/app.css`, HTMX, and Alpine.js. Epic 01 requires that layout and forbids a JavaScript build step. Epic 12 repeats the ban. Tests in `tests/test_shell.py` assert those three files are served.

`app.css` copies Atlassian light and dark tokens (surface, text, brand blue, 8px spacing) and then styles our own class names. Epic 03 already named the look we wanted: a Jira or Monday shell, a quiet sidebar, one primary button, status color used sparingly. The references there (Atlassian Design System, shadcn sidebar blocks, forge-tailwind-theme) were layout notes. None of them became a dependency. Atlaskit and shadcn are React. They cannot be dropped into these templates.

HTMX is loaded and unused. A search of the templates finds no `hx-` attributes. Alpine is used in a few places: tabs on the feature, team, and delivery group; the role picker on People; the sprint board on the iteration page.

The pages that feel plain are doing the same few things, with rules that fight a product shell:

- The site header is `10vh` and keeps the marketing tagline on every signed-in page.
- Forms are a column with `max-width: 24rem`. Record tables stop at `40rem`. A portfolio comparison and a board want the width beside the sidebar, which epic 03 already asked for.
- The sidebar is a nested list of links. There is no group chrome, no icon, and no collapse.
- Buttons, inputs, and tables are restyled one rule at a time. A new page does not inherit a card, an empty state, a badge, or a toolbar.
- Checkboxes inherit the full-width input rule unless a later rule opts them out.

So the gap is components and page structure, not another pass at the color tokens.

## Constraints a kit has to meet

- Stay on FastAPI, Jinja, and form posts. The request bodies are already Pydantic models. A kit that replaces `<input>` and `<select>` with something the browser does not submit will break those posts.
- No JavaScript build at runtime, and no second app. A file we compile once and commit under `app/static/` is allowed. A CDN link is not: the local proof and the tests run with no network.
- Light and dark already exist (`data-theme` on `<html>`, a toggle, two logo files). A kit should cover both, or we keep painting the dark theme by hand.
- Alpine on the sprint board and the tabs has to keep working, or those interactions move to the kit on purpose.
- The shell tests that look for HTMX, Alpine, and `app.css` change in the same story that swaps the files.

## Options

### Tabler — the closest fit

[Tabler](https://tabler.io/admin-template) 1.7.5 is an admin shell on Bootstrap 5. MIT license. Docs show a plain HTML page with one stylesheet and one script, and no build step ([installation](https://docs.tabler.io/ui/getting-started/installation)). The package is `@tabler/core`. Bootstrap's JavaScript is inside `tabler.min.js`, so we would not also load Bootstrap's bundle.

What we would vendor: `dist/css/tabler.min.css` and, only if we use dropdowns or modals, `dist/js/tabler.min.js`. The preview layouts already include a vertical sidebar, a top bar, cards, tables, forms, empty states, and `data-bs-theme` for dark mode.

Why it matches this app: real `<form>`, `<input>`, `<select>`, and `<button>` elements. Existing posts keep working. The sidebar and page header are the part epic 03 described and `app.css` only sketched. Cards and badges give the portfolio comparison, the guardrail, and the workshop a place to sit that is not a naked heading plus a 24rem form.

Cost: class names change across the templates (`btn`, `card`, `table`, `form-control`, the page grid). `app.css` shrinks to whatever Tabler does not cover, mostly the sprint board. Tabler's script and Alpine both touch the DOM; the first pass should load the CSS only and add the script when a page needs a dropdown.

### Web Awesome — controls, not a shell

[Web Awesome](https://webawesome.com/docs/) is the next version of Shoelace, from the Font Awesome team. Shoelace 2.20.1 shipped in March 2025 and is frozen. The free core is MIT. A page can load a theme stylesheet and an autoloader with no build. Components are custom elements (`wa-button`, inputs, tabs, dialogs, badges). Version 3 also ships layout classes (`wa-stack`, `wa-split`, `wa-cluster`) and a native-element stylesheet, and it documents form association.

Why it is attractive: we could restyle controls without adopting Bootstrap's class vocabulary, and the feature/team tabs could become their tabs. The sprint board can stay Alpine.

Why it is the second choice: it does not hand us an admin page. We would still write the sidebar, the header, and the page grid, which is the part that looks unfinished now. Custom elements inside a Jinja form need a check that a normal POST still sends `name` and `value` the way FastAPI `Form()` expects. That check is the whole risk. Shoelace itself is the wrong place to start.

### Pico and the other classless sheets — a facelift, then we are stuck

[Pico CSS](https://picocss.com/docs/classless) 2.1.1 styles semantic HTML. Forms and tables look finished with almost no class changes, and `data-theme` matches the toggle we have. The authors archived it. 2.1.1 is the last release. Their own limit is the one that matters here: it is a reset, not a kit, and a large app still needs custom CSS.

Water.css, Simple.css, and MVP.css are the same kind of sheet, thinner than Pico. Any of them would make the sign-in page and a single form look better in an afternoon, and would leave the sidebar, the board, and the wide tables as our problem again. Not the main bet.

### Tailwind, DaisyUI, Flowbite — a build, even if we hide it

Utility CSS looks modern only after every template is rewritten in utility classes. Tailwind's usual setup is a build. The Play CDN compiles in the browser and is not a fit for a local app. DaisyUI and Flowbite sit on Tailwind, so they inherit that build. Committing one generated CSS file would satisfy "no build while the app runs," and it would still be a second toolchain and a large template edit. Epic 03 already treated shadcn as a picture, not a dependency. Same answer here unless we later accept a frontend build on purpose.

### MonsterUI and FastHTML — a different app

[MonsterUI](https://github.com/AnswerDotAI/MonsterUI) is a Python component layer on FastHTML. It pulls Tailwind, FrankenUI, and DaisyUI in through headers, and the routes return HTML objects instead of Jinja files. It is a real way to get a shadcn-like look without writing React. It replaces FastAPI and the templates. That is a rewrite of every page, not a stylesheet swap. Out of scope for this pass.

### A React, Vue, or Angular frontend — the same rewrite, with a build

shadcn, PrimeVue, and Taiga's Angular app (`taiga-front`) all want a client bundle and an API in front of the store. Epic 03 kept the pages server-rendered. Epic 11's Taiga notes already rejected copying their project model. Copying their frontend has the same shape: a second product. Do not do it to fix spacing and type.

## Recommendation

Try Tabler first, vendored under `app/static/`, CSS only. Restyle the shell on one record page and the sign-in page: drop the tagline header down to a slim bar, use their sidebar layout, put the record in a card, and let the form use the content width. If that page looks like a tool instead of a styled document, do the rest of the templates in one pass and delete the token rules from `app.css` that Tabler replaces.

Keep Web Awesome as the alternative if Tabler's Bootstrap classes feel wrong after that page. Do not start with Pico, Tailwind, FastHTML, or a SPA.

A story that does the trial should:

- Vendor the files. No CDN.
- Change `base.html`, `sidebar.html`, sign-in, and one record page (the value stream is a good one: guardrail form, workshop form, and lists).
- Leave the sprint board on Alpine.
- Update the shell test so it still proves the process serves its CSS and scripts, including whatever Tabler file replaced `app.css`.
- Confirm a form post from the restyled page still returns the same redirect and the same validation errors.
