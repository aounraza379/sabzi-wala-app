import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../state/app_state.dart';
import '../state/customer_state.dart';
import 'customer/cart_screen.dart';
import 'customer/discovery_screen.dart';

/// Navigation shell for unauthenticated guests: Discover, Cart, Sign-In prompt.
class GuestShell extends StatefulWidget {
  const GuestShell({super.key});

  @override
  State<GuestShell> createState() => _GuestShellState();
}

class _GuestShellState extends State<GuestShell> {
  int _selectedIndex = 0;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final cartCount = context.watch<CustomerState>().cartBadgeCount;

    final pages = <Widget>[
      const DiscoveryScreen(),
      const CartScreen(),
      _GuestOrdersSignInPrompt(l10n: l10n),
    ];

    return Column(
      children: [
        Expanded(child: pages[_selectedIndex]),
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

class _GuestOrdersSignInPrompt extends StatelessWidget {
  const _GuestOrdersSignInPrompt({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.receipt_long_outlined, size: 56),
            const SizedBox(height: 16),
            Text(
              l10n.guestTitle,
              style: Theme.of(context).textTheme.titleLarge,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              l10n.guestSubtitle,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 20),
            FilledButton(
              key: const Key('guest_orders_sign_in_button'),
              onPressed: () => context.read<AppState>().openAuthScreen(),
              child: Text(l10n.signIn),
            ),
          ],
        ),
      ),
    );
  }
}
