# Rollcheck

Updates WordPress plugins one at a time, checks that the site still does its job, and undoes any update that breaks it.

**Status:** steps 1 and 2 of 5 are done. Rollcheck builds throwaway copies of two demo sites, updates one plugin at a time and can put the site back exactly as it was. It doesn't decide by itself when to undo yet. See [the plan](docs/PLAN.md) and [the latest runs](https://github.com/jmacaday0923/Rollcheck/actions).

## Test sites

| Site | What it tests | Source |
| --- | --- | --- |
| Rated | A WooCommerce store: product pages, cart, trade prices | [rated-store](https://github.com/jmacaday0923/rated-store) |
| Underglow | An Elementor clinic site with a booking form | [underglow-wp](https://github.com/jmacaday0923/underglow-wp) |

Both are demos with made-up products and prices. Each copy is built from scratch in GitHub Actions and deleted when the run ends. The live demos are never touched.

The versions of WordPress and every plugin are fixed in `sites/*.toml`, so each run starts from the same place.

## Running it

It needs Linux, Python 3.11 or later, PHP 8.1 or later, MySQL and WP-CLI. There are no Python packages to install.

```bash
export ROLLCHECK_DB_USER=root ROLLCHECK_DB_PASSWORD=...
python -m rollcheck build sites/rated.toml build/rated
python -m rollcheck smoke sites/rated.toml build/rated
```

`build` refuses to use a folder that already has files in it.

To update one plugin, then put the site back:

```bash
python -m rollcheck update sites/rated.toml build/rated woocommerce
python -m rollcheck undo sites/rated.toml build/rated
```

`update` backs up every file and the whole database first, in `build/rated-backups`. `undo` checks that the backup is intact, puts it back, then compares every file and table with the backup. Only `debug.log` is left alone, so you can still see what went wrong.

`drill` does this for every plugin in turn, and adds damage of its own before each undo. It runs on every push.

Rollcheck only changes sites it built. Putting back an old database on a live store would erase its newest orders.

The tests use a stand-in for WP-CLI, so they run anywhere:

```bash
python -m unittest
```
