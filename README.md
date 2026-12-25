# Rollcheck

Updates WordPress plugins one at a time, checks that customers can still use the site, and undoes any update that breaks it. Then it writes a report the client can read.

A page can load perfectly while its Add to cart button is gone. So Rollcheck doesn't only ask "is the site up?". It opens the site in Chrome and tries to buy something.

[![A plugin update hides the Add to cart button on a demo store. Rollcheck tries to buy, finds the button gone, undoes the update and checks that the cart works again.](docs/rollcheck.gif)](https://jmacaday0923.github.io/Rollcheck/rollcheck.mp4)

**[Watch the video](https://jmacaday0923.github.io/Rollcheck/rollcheck.mp4)** (43 seconds, no sound) or **[see a sample report](https://jmacaday0923.github.io/Rollcheck/)** from the latest run. The [case study](https://johnmacaday.com/work/rollcheck/) explains why I built it.

## What happens in an update

1. **Check first.** If the site already has a problem, nothing is updated.
2. **Back up** every file and the whole database.
3. **Update one plugin.**
4. **Check again,** the way a customer would use the site.
5. **Keep it or undo it.** If anything fails, the backup goes back, every file and table is compared with it, and the checks run once more. If they pass without the update, the update was the cause.
6. **Report** what was updated, what was undone and why, with before and after photos.

[![Part of a report. An update called Quick Enquiry was undone because it hid the Add to cart button. Photos show the product page with the button before the update, and without it after.](docs/report.png)](https://jmacaday0923.github.io/Rollcheck/)

## Does it work?

Every push tests Rollcheck on two demo sites, built from scratch in GitHub Actions. [See the latest runs.](https://github.com/jmacaday0923/Rollcheck/actions)

One of those tests updates six plugins on a WooCommerce store. Three are real updates. The other three are plugins in [`planted/`](planted) that break the store on purpose:

| Update | What it does | What still looks fine | Result |
| --- | --- | --- | --- |
| WooCommerce, Elementor, Advanced Custom Fields | Real updates | Everything works. The empty cart has a new look, so the report shows it | Kept |
| Cart Notes | Crashes the cart page | The home and shop pages | Undone |
| Quick Enquiry | Hides the Add to cart button | Every page loads, and the button is still in the HTML | Undone |
| Price Tidy | Rounds up every price in the database | Every page loads, and adding to the cart works | Undone |

The test fails unless the good updates are kept and each bad one is undone for the right reason. For Price Tidy it also puts back the files without the database, to show that the wrong prices stay.

Two more tests guard against the opposite mistakes: `steady` checks an untouched site again and again, where any failure is a false alarm, and `drill` proves that an undo puts back every file and table.

## Try it

### On GitHub, with nothing to install

1. Fork this repository.
2. Open the **Actions** tab of your fork and allow workflows.
3. Choose **Test sites**, then **Run workflow**. It takes about 10 minutes.
4. Open the finished run, scroll to **Artifacts** and download **rated-planted**.
5. Open `rated-report.html`.

### On your own computer

It needs Linux, Python 3.11 or later, PHP 8.1 or later, MySQL, [WP-CLI](https://wp-cli.org) and Google Chrome.

```bash
pip install -r requirements.txt
export ROLLCHECK_DB_USER=root ROLLCHECK_DB_PASSWORD=...
python -m rollcheck build sites/rated.toml build/rated
python -m rollcheck update sites/rated.toml build/rated
```

`build` makes a throwaway copy of the store, with older plugins. It refuses to use a folder that already has files in it. `update` updates every plugin listed in `sites/rated.toml` and writes `build/rated-report.html`, one file you can email or print.

| Command | What it does |
| --- | --- |
| `build` | Makes a throwaway copy of a site |
| `check` | Runs every check once |
| `update` | Updates every plugin, or only the one you name, and undoes what breaks |
| `undo` | Puts back the latest backup, for example because you don't like a new look |
| `steady` | Looks for false alarms |
| `drill` | Updates and undoes every plugin, with extra damage added |
| `planted` | Updates to the plugins that break on purpose |

Backups are in `build/rated-backups`. An undo leaves `debug.log` alone, so you can still see what went wrong.

## What it checks

- Every page loads and has the text it should.
- No file on the site is missing, and no JavaScript fails.
- WordPress logs no fatal PHP error.
- A new visitor can finish each task, such as adding to the cart. It only clicks what a person could: a button that's hidden or covered up counts as broken.
- Every page looks the same as before, on a computer and a phone.

An update can change a design without breaking anything. If more than 0.1% of a page changed after an update, the report shows it for a person to judge. After an undo, it counts as a failure.

Pages and tasks are listed in `sites/*.toml`, along with the exact version of WordPress and every plugin:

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

## Limits

Rollcheck only changes sites it built. Putting back an old database on a live store would erase its newest orders.

It's a portfolio project. For live sites, ManageWP and WP Umbrella already offer updates with automatic rollback. [The plan](docs/PLAN.md) says what was left out.

## Test sites

| Site | What it is | Source |
| --- | --- | --- |
| Rated | A WooCommerce store with trade prices | [rated-store](https://github.com/jmacaday0923/rated-store) |
| Underglow | An Elementor clinic site with a booking form | [underglow-wp](https://github.com/jmacaday0923/underglow-wp) |

Both are demos with made-up products and prices. The live demos are never touched.

## The video

It's made from photos and text captured during a real `planted` run on GitHub. The waiting is cut out, and the pointer is drawn on. To make it again, with [ffmpeg](https://ffmpeg.org) installed:

```bash
python -m film.shoot build/footage planted sites/rated.toml build/rated
python -m film.edit build/footage build/rated-report.html docs/rollcheck.mp4
```

## Tests

These use a stand-in for WP-CLI, so they run anywhere that has Chrome:

```bash
python -m unittest
```
