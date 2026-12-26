import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../state/customer_state.dart';
import 'customer/cart_screen.dart';
import 'customer/discovery_screen.dart';
import 'customer/orders_screen.dart';

/// Navigation shell for Customer Mode: Discover, Cart with badge, and Orders.
class CustomerShell extends StatefulWidget {
  const CustomerShell({super.key});

  @override
  State<CustomerShell> createState() => _CustomerShellState();
}

class _CustomerShellState extends State<CustomerShell> {
  int _selectedIndex = 0;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final cartCount = context.watch<CustomerState>().cartBadgeCount;

    return Column(
      children: [
        Expanded(
          child: IndexedStack(
            key: const Key('customer_indexed_stack'),
            index: _selectedIndex,
            children: [
              const DiscoveryScreen(),
              const CartScreen(),
              OrdersScreen(isActive: _selectedIndex == 2),
            ],
          ),
        ),
        NavigationBar(
          selectedIndex: _selectedIndex,
          onDestinationSelected: (idx) => setState(() => _selectedIndex = idx),
          destinations: [
            NavigationDestination(
              key: const Key('nav_discover'),
              icon: const Icon(Icons.storefront_outlined),
              label: l10n.discoverTab,
            ),
            NavigationDestination(
              key: const Key('nav_cart'),
              icon: Badge(
                isLabelVisible: cartCount > 0,
                label: Text('$cartCount'),
                child: const Icon(Icons.shopping_cart_outlined),
              ),
              label: l10n.cartTab,
            ),
            NavigationDestination(
              key: const Key('nav_orders'),
              icon: const Icon(Icons.receipt_long_outlined),
              label: l10n.ordersTab,
            ),
          ],
        ),
      ],
    );
  }
}
