# Possible improvements

## Don't publish unused category pictures

Every file in a category folder (`web/pages/tags/<tag>/`) is copied unchanged
into the built site, even pictures that aren't used for the box. They aren't
linked anywhere, but they can be opened by anyone who guesses the address,
and they make the upload bigger. The same applies to the uncropped original
of the picture that *is* used (only its 800x720 crop is shown).

**Proposal:** tell Hugo not to publish the category folders' files as-is,
so that only the cropped box pictures end up in `public/`. This is one
setting for all category folders, e.g. a `pages/tags/_index.md` with

```yaml
cascade:
  build:
    publishResources: false
```

To verify when implementing: the cropped pictures are still published, the
originals are not, and the `/tags/` overview page is unaffected.

## Site search

**Recommendation: a search index from Hugo plus a small search script.**

1. **Hugo writes a search index.** An extra output format for the home page
   produces `index.json` on every build: one entry per recipe with title,
   address, tags and the plain recipe text (including ingredients). For about
   60 recipes that is roughly 100–200 KB, loaded only when someone searches.
2. **A search page.** A "Search" entry in the slide-out menu leads to
   `/search/`, with a search field in Phantom's form style. Results appear as
   you type, in the same list style as elsewhere (including the vegan "v").
3. **Matching in the browser with Fuse.js** (one file, no dependencies, added
   to the theme like Phantom's own scripts). It tolerates typos and can ignore
   accents, so `fozelek` finds *Zöldbab főzelék*, and `bableves` finds both
   *Jókai bableves* and *Vegán bableves*.

Why this fits:
- `hugo` / `hugo server` remain the only build commands (fits the Docker setup).
- Full-text search means searching by ingredient works: `chickpea`, `kohlrabi`
  or `tahini` finds every recipe using them.
- Nothing is sent to outside services; works on any static hosting.

**Alternative for a much larger collection: [Pagefind](https://pagefind.app).**
It runs after `hugo`, indexes the finished pages, downloads only the parts of
the index a search needs, and has ready-made result snippets and highlighting.
Not needed at ~60 recipes, as it adds a second build step and a separate
program; switching later would be easy since the search page stays similar.

**Not recommended:** hosted search services (Algolia, Google site search):
they need accounts and send queries to a third party.

**Decisions to make before building it:**
- Where the search goes: only its own page (from the menu), or also a small
  search field on the front page above the boxes.
- What it searches: titles and tags only, or the full recipe text
  (recommended).
- Optional extra: a "vegan only" checkbox to filter the results.
