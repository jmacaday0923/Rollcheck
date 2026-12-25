# Rollcheck

Updates WordPress plugins one at a time, checks that the site still does its job, and undoes any update that breaks it.

**Status:** steps 1 to 4 of 5 are done. Rollcheck builds throwaway copies of two demo sites, updates one plugin at a time and checks each site the way a customer would use it. If an update breaks something, it puts the site back exactly as it was and says why. Then it writes a report a client can read. A sample report and a recording are still to come. See [the plan](docs/PLAN.md) and [the latest runs](https://github.com/jmacaday0923/Rollcheck/actions).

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
  { click = "[data-add-to-cart] button[type=submit]", name = "the Add to cart button" },
  { see = "Added to your cart", inside = "[data-cart-status]", name = "the message under the button" },
]
```

`name` is what the report calls it.

`steady` checks a site that nobody has touched, again and again. Any failure there is a false alarm.

To update every plugin listed for a site, one at a time:

```bash
python -m rollcheck update sites/rated.toml build/rated
```

Add a plugin's name to update only that one. `update` won't start if the site already has problems. For each plugin it:

1. backs up every file and the whole database, in `build/rated-backups`
2. updates the plugin and runs every check
3. keeps the update if everything passes
4. otherwise puts the backup back, compares every file and table with it, and runs every check again

If the checks pass again without the update, the update was the cause. If they don't, Rollcheck stops and says so.

It then gives the reason, from the PHP error log if something crashed, or from what a customer couldn't do:

> undone, quick-enquiry is still at 1.0.0, because with quick-enquiry 1.1.0, a customer can't finish "add to cart": couldn't click the Add to cart button, it's on the page but hidden

### The report

`update` finishes by writing `build/rated-report.html`, one file you can email or print. It has:

- how many updates worked, and how many were undone
- any page that looks different now, before and after, for the client to judge
- each update that was undone, what failed and why, with photos
- the version each plugin went from and to
- what was checked

### Undoing by hand

To undo the latest update yourself, for example because you don't like the new look:

```bash
python -m rollcheck undo sites/rated.toml build/rated
```

Only `debug.log` is left alone by an undo, so you can still see what went wrong.

`drill` does this for every plugin in turn, and adds damage of its own before each undo. It runs on every push.

## Plugins that break on purpose

`planted` is a test of Rollcheck itself. It adds the three plugins in `planted/` to the store, then runs six updates: three good ones and three that break something.

| Plugin | What its update does | What still looks fine |
| --- | --- | --- |
| cart-notes | Crashes the cart page | The home and shop pages |
| quick-enquiry | Hides the Add to cart button | Every page loads, and the button is still in the HTML |
| price-tidy | Rounds up every price in the database | Every page loads, and adding to the cart works |

The run fails unless the good updates are kept and each bad one is undone, for the right reason. For price-tidy it also puts back the files without the database, to show that the wrong prices stay.

These plugins do nothing on a site that Rollcheck didn't build.

## Safety

Rollcheck only changes sites it built. Putting back an old database on a live store would erase its newest orders.

## Tests

The tests use a stand-in for WP-CLI, so they run anywhere that has Chrome:

```bash
python -m unittest
```
