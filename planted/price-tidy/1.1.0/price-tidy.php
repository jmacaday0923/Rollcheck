<?php
/**
 * Plugin Name: Price Tidy
 * Description: A test plugin for Rollcheck. Version 1.1.0 breaks the site on purpose.
 * Version: 1.1.0
 * License: GPL-2.0-or-later
 */

if ( ! defined( 'ABSPATH' ) || ! defined( 'ROLLCHECK_COPY' ) ) {
	return;
}

// Rounds up every saved price, once. Putting the old files back doesn't put the prices back.
add_action(
	'init',
	function () {
		if ( '1.1.0' === get_option( 'price_tidy_version' ) ) {
			return;
		}
		$products = wc_get_products(
			array(
				'limit' => -1,
				'type'  => array( 'simple', 'variation' ),
			)
		);
		foreach ( $products as $product ) {
			$product->set_regular_price( (string) ceil( (float) $product->get_regular_price() ) );
			$product->save();
		}
		update_option( 'price_tidy_version', '1.1.0' );
	},
	20
);
