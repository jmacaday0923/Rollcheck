<?php
/**
 * Plugin Name: Price Tidy
 * Description: A test plugin for Rollcheck. Version 1.1.0 breaks the site on purpose.
 * Version: 1.0.0
 * License: GPL-2.0-or-later
 */

if ( ! defined( 'ABSPATH' ) || ! defined( 'ROLLCHECK_COPY' ) ) {
	return;
}

add_action( 'init', fn() => add_option( 'price_tidy_version', '1.0.0' ), 20 );
