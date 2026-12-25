<?php
/**
 * Plugin Name: Quick Enquiry
 * Description: A test plugin for Rollcheck. Version 1.1.0 breaks the site on purpose.
 * Version: 1.1.0
 * License: GPL-2.0-or-later
 */

if ( ! defined( 'ABSPATH' ) || ! defined( 'ROLLCHECK_COPY' ) ) {
	return;
}

// The rule lost its class name, so it hides the Add to cart button too.
add_action(
	'wp_head',
	function () {
		echo '<style>.single-product form button[type="submit"] { display: none }</style>';
	}
);
