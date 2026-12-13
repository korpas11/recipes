# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A personal recipe website. Recipes are written as Markdown tiddlers in **TiddlyWiki** (the source of truth). `tw2hugo.py` exports the ones tagged `cooking`, mainly adding Hugo front matter from the `.md.meta` files and turning TiddlyWiki-style internal links into Markdown links; the recipe text itself passes through as-is. **Hugo** builds the static site with a customised copy of the HTML5 UP "Phantom" template. Some recipes are in Hungarian.

## Commands

There are no tests, linters or package managers; the checks are a clean Hugo build and the export script's log.

```sh
# Export tiddlers tagged "cooking" into the Hugo content folder (run from web/).
# --force is needed because content/ is not empty; --dry-run shows what would be written.
python3 ../tw2hugo.py <tiddlywiki>/tiddlers content --force

# Build / preview (run from web/). Needs Hugo >= 0.172 (extended not required).
hugo                      # output in web/public/ (ignored by git)
hugo server               # http://localhost:1313/ (uses config/development/)
hugo --logLevel info      # also shows deprecation notices
```

A clean build prints only `Raw HTML omitted` warnings (from HTML left in tiddlers). Anything else, e.g. `no pages are tagged …` or `image … not found`, comes from the templates and points at a real problem.

## Content pipeline: what may be edited where

- `web/content/*.md` is **generated** by `tw2hugo.py` (title, date, lastmod, tags in front matter; `lastmod` is TiddlyWiki's modified time; a `stars:1` … `stars:5` tag becomes `rating: N` instead of a tag). Re-exporting overwrites it, so content fixes (tags, text, stray `<br>` or `<$checkbox/>` widgets) belong in TiddlyWiki or in `tw2hugo.py`, not here. Propose them to the user rather than editing these files.
- Links between tiddlers become `[text](other-slug.md)`; Hugo's embedded link render hook (`useEmbedded = "fallback"` in `hugo.toml`) resolves them to page URLs.
- `web/pages/` holds hand-written site pages and is mounted into Hugo's content tree alongside `content/` (see `[[module.mounts]]` in `web/hugo.toml`), so the export folder holds only exported recipes.
- `web/tag-review.md` lists tags proposed for recipes, for the user to port back into TiddlyWiki.

## Site architecture (web/)

**Categories drive the front page, menu and "Other".** A tag becomes a category when it has a folder `pages/tags/<tag>/_index.md` (front matter: `title`, `description`, `weight` for ordering; body text shows on the category page). Tags without a folder still get a tag page but no box.
- `_partials/categories.html` returns the category term pages (those with a `.File`), sorted by weight.
- `_partials/boxes.html` builds the front-page boxes from them, plus an "Other" box (`pages/other/index.md`) only while `_partials/other-pages.html` finds pages with no category tag. Used by the `{{< boxes >}}` shortcode in `pages/_index.md` and by the slide-out menu.
- Box pictures: the image named by `image:` in the category's `_index.md`, else the first image in its folder by name, else a Phantom placeholder (`themes/phantom/assets/images/picNN.jpg`). All are auto-oriented and cropped with `.Fill "800x720 Center"`, which only works for files under `assets/` or page bundles, not `static/`. Every file in a category folder is published as-is, used or not.

**Templates** use Hugo's current layout system (`layouts/baseof.html`, `home.html`, `page.html`, `term.html`, `_partials/`, `_shortcodes/`). `page-list.html` renders all alphabetical recipe lists and adds a "v" mark for pages tagged `vegan` (omitted on the Vegan page) and then the star rating (`_partials/stars.html`, also under the recipe title); callers pass `dict "pages" … "page" .`. "All recipes" (`pages/recipes.md`) and "Other" use `build.list: never` so they don't appear in lists themselves, and custom `layout:` names (`all-recipes`, `other`).

**Styling:** keep Phantom's files (`static/assets/css/main.css`, JS, fonts) as downloaded. All changes go into `themes/phantom/static/assets/css/recipes.css`: darker 400-weight body text, 600-weight bold (extra Google Fonts weights are imported at the top of that file), smaller heading gaps, nested-list bullets, and an `@media print` block for compact printouts. Phantom's footer credit ("Design: HTML5 UP") is required by its CC BY 3.0 licence.

## Hugo version notes

The site targets recent Hugo (0.172). Removed or deprecated APIs to avoid: `site.Data` (use `hugo.Data`), `languageCode` / `.Language.LanguageCode` (use `locale` / `.Language.Locale`), `renderHooks.link.enableDefault` (use `useEmbedded`). Hugo collapses repeated `warnf` calls that share a format string, so build the message with `printf` first.

`baseURL = "/"` in `hugo.toml` is only a fallback for local builds: the publishing workflow passes the real address with `--baseURL`, and `config/development/hugo.toml` sets `http://localhost:1313/` for `hugo server`. Leaving `baseURL` unset would make Hugo write `https://example.org/` into the feed and sitemap. The site lives under a subpath (`/recipes/`), so templates must build links with `relURL` / `.RelPermalink`, never a hard-coded leading `/`.

## Publishing

Every push to `main` publishes the site to GitHub Pages at https://korpas11.github.io/recipes/ via `.github/workflows/hugo.yml` (GitHub builds `web/` with `hugo --gc --minify` and deploys `web/public/`; the built site is never committed). Build results are in the repository's Actions tab. `HUGO_VERSION` in the workflow should match the locally used Hugo; update it when upgrading.

## Working agreements

- Check with the user before writing code for a new feature; propose first.
- Commit only when asked; committing directly on `main` is fine for now.
