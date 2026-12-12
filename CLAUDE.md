# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Bilingual (German primary, English under `/en/`) marketing site for Transcortex Labs, built as fully static HTML by `build.py`. The generated HTML stays readable; CSS minification uses a dependency pinned in `requirements.txt` and installed only in the build environment. No client-side JavaScript. Hard privacy requirements that code must preserve: zero external requests (CSP `default-src 'self'`, enforced in `nginx/default.conf`), zero server logs (nginx with `access_log off` and `error_log /dev/null`, and a Docker `ENTRYPOINT` that bypasses the stock entrypoint so nothing prints to stdout — CI asserts `docker logs` is exactly 0 bytes).

## Commands

```sh
python3 -m pip install -r requirements.txt
python3 build.py              # render and validate site/ from sources
python3 .github/check-site.py # rerun checks against the current site/
./dev.sh [port]               # dev loop: watch, rebuild every 10s, serve at 127.0.0.1:1234
./build.sh                    # install deps, render site, build image (transcortex.dev:latest)
docker run -d -p 8080:8080 transcortex.dev:latest
```

There is no test framework; every `build.py` run invokes `python3 .github/check-site.py` on the freshly rendered output in `site/`. CI (`.github/workflows/ci.yml`) runs render-and-check → docker build → route smoke test on every push/PR; `.github/workflows/docker.yml` publishes to GHCR on push to `main`.

## Architecture

`build.py` is the single source of routing, navigation, and SEO metadata:

- `PAGES` dict: slug → (de url dir, en url dir, {lang: (title, description)}). This drives URL structure, nav, breadcrumbs, alternates, and the expected page set. **Adding a page requires**: `PAGES` entry, `pages/<slug>.de.html` + `pages/<slug>.en.html` fragments, `pages/contact-messages.json` entry for the slug (both langs, with `subject`/`body`), `PAGE_LABELS` entry, and optionally `NAV_GROUPS`/`FOOTER_LINKS` entries. The checker compares the rendered file set against `PAGES`, so a missing fragment fails.
- Page fragments (`pages/*.de.html`) and the contact partial are assembled via simple `{placeholder}` string replacement (`render_fragment`) — not an HTML template engine. Fragments may use `{contact}` and `{email_url}` placeholders. Leading `<!--` comment lines in source are stripped before output; don't use inline `<!-- ... -->` comments expecting them to survive.
- Contact links are pre-encoded `mailto:` URLs from `pages/contact-messages.json` (no JS, no form backend). Calendly links must use the single allowed URL (`https://calendly.com/alexander-truemper` — `check-site.py` enforces allowed email addresses and this Calendly URL).
- Deployment is a container, not a web app: `site/` is copied into an unprivileged nginx image (`Dockerfile`, `nginx/`). All assets are served locally; nothing may be hotlinked.

## Conventions

- Every page exists in both languages at mirrored routes (DE under `/`, EN under `/en/`); keep them in sync when editing copy. German is the default/primary language and the `x-default` hreflang.
- `check-site.py` checks all page and template HTML sources as fragments or documents as appropriate, parses every generated HTML document using the WHATWG HTML parser, and validates: page-set match against `PAGES`, exactly one `h1`, no duplicate IDs, link/asset targets, leftover `{placeholder}`s, semantic list/article markup, allowed emails/external URLs, and language pairs. Every build runs it automatically.
- Branching: `develop` is the working branch (main branch for PRs); `main` is release-only and triggers the GHCR publish.
