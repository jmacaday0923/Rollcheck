# Plan

Rollcheck updates WordPress plugins one at a time, checks that the site still does its job, and undoes any update that breaks it.

ManageWP and WP Umbrella already offer updates with screenshots and automatic rollback. Rollcheck is a portfolio project, not a rival product. Its focus is checking what earns a business money, such as adding to the cart, as well as whether pages load.

## Steps

All five are done.

| Step | What gets built | Done when |
| --- | --- | --- |
| 1. Test sites | Both sites built with older plugin versions | Both load and Rated accepts an add to cart |
| 2. Update and undo | Back up, update one plugin, restore files and database | A restored site matches its backup |
| 3. Checks | Page status, PHP errors, screenshots, add to cart, booking form | A healthy site passes repeatedly with no false alarms |
| 4. Planted failures | Three small plugins that break on purpose | All three are caught, undone and named |
| 5. Proof | Client report, README, recording and case study | A stranger can follow it from update to report |

An update can change a design without breaking anything. Rollcheck marks those pages as needing a look, and only a real failure counts as broken.

## The planted failures

1. The cart page crashes while the home page still works.
2. The Add to cart button disappears, but the page loads normally.
3. An update changes the database, so restoring files alone isn't enough.

The third one found a gap in Rollcheck's own checks. The cart check looked for the right price anywhere in the cart, and delivery happens to cost the same, so a wrong price passed. It now looks only at the item.

## Safety

- Version 1 only works on copies. Restoring an old database on a live store would erase any orders placed since the backup.
- No client names, data or credentials go in this repo.

## Not in version 1

A dashboard, logins, scheduling, live client sites, and updates to WordPress itself or themes.
