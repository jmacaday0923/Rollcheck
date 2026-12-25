# Rollcheck

Updates WordPress plugins one at a time, checks that the site still does its job, and undoes any update that breaks it.

**Status:** steps 1 to 3 of 5 are done. Rollcheck builds throwaway copies of two demo sites, updates one plugin at a time, checks each site the way a customer would use it, and can put it back exactly as it was. It doesn't decide by itself when to undo yet. See [the plan](docs/PLAN.md) and [the latest runs](https://github.com/jmacaday0923/Rollcheck/actions).

## Test sites

| Site | What it tests | Source |
| --- | --- | --- |
| Rated | A WooCommerce store: product pages, cart, trade prices | [rated-store](https://github.com/jmacaday0923/rated-store) |
| Underglow | An Elementor clinic site with a booking form | [underglow-wp](https://github.com/jmacaday0923/underglow-wp) |

Both are demos with made-up products and prices. Each copy is built from scratch in GitHub Actions and deleted when the run ends. The live demos are never touched.

The versions of WordPress and every plugin are fixed in `sites/*.toml`, so each run starts from the same place.

## Running it

It needs Linux, Python 3.11 or later, PHP 8.1 or later, MySQL, WP-CLI and Google Chrome.

```bash
pip install -r requirements.txt
export ROLLCHECK_DB_USER=root ROLLCHECK_DB_PASSWORD=...
python -m rollcheck build sites/rated.toml build/rated
python -m rollcheck check sites/rated.toml build/rated
```

`build` refuses to use a folder that already has files in it.

`check` opens the site in Chrome as a new visitor and fails if:

- a page doesn't load, or is missing text it should have
- a file on the site is missing, or its JavaScript throws an error
- WordPress logs a fatal PHP error
- a customer can't finish a task, such as adding to the cart. It only clicks what a person could: a button that's hidden or covered up counts as broken.

It also photographs every page at desktop and phone size. After an update or an undo, the photos are compared with the ones from before. If more than 0.1% of a page changed:

- after an undo, that's a failure
- after an update, the page is marked as needing a look. An update can change a design without breaking anything, so a person decides. WooCommerce 11.4.1 does this to the empty cart page.

The new photo is saved in `build/rated-screens/changes` with the changed parts in red.

The pages and tasks for each site are listed in `sites/*.toml`:

```toml
[[tasks]]
name = "add to cart"
steps = [
  { open = "/product/clear-safety-glasses/" },
  { click = "[data-add-to-cart] button[type=submit]" },
  { see = "Added to your cart", inside = "[data-cart-status]" },
]
```

`steady` checks a site that nobody has touched, again and again. Any failure there is a false alarm.

To update one plugin, then put the site back:

```bash
python -m rollcheck update sites/rated.toml build/rated woocommerce
python -m rollcheck undo sites/rated.toml build/rated
```

`update` won't start if the site already has problems. It backs up every file and the whole database first, in `build/rated-backups`, then runs every check. `undo` checks that the backup is intact, puts it back, then compares every file and table with the backup. Only `debug.log` is left alone, so you can still see what went wrong.

`drill` does this for every plugin in turn, and adds damage of its own before each undo. It runs on every push.

Rollcheck only changes sites it built. Putting back an old database on a live store would erase its newest orders.

The tests use a stand-in for WP-CLI, so they run anywhere that has Chrome:

```bash
python -m unittest
```
