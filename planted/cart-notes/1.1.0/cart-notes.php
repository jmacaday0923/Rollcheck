<?php
/**
 * Plugin Name: Cart Notes
 * Description: A test plugin for Rollcheck. Version 1.1.0 breaks the site on purpose.
 * Version: 1.1.0
 * License: GPL-2.0-or-later
 */

if ( ! defined( 'ABSPATH' ) || ! defined( 'ROLLCHECK_COPY' ) ) {
	return;
}

function cart_notes_all(): array {
	return (array) get_option( 'cart_notes', array() );
}

// Renamed above, but not here. Only the cart page finds out.
add_action(
	'template_redirect',
	function () {
		if ( is_cart() ) {
			cart_notes();
		}
	}
);
