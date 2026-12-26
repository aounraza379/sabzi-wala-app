import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../models/auth_me.dart';
import 'seller_catalogue_screen.dart';
import 'seller_onboarding_screen.dart';
import 'seller_orders_screen.dart';
import 'seller_setup_screen.dart';

/// Role and `seller_status`-gated shell for Seller Mode.
class SellerShell extends StatelessWidget {
  const SellerShell({
    super.key,
    required this.sellerStatus,
    this.docPicker,
  });

  final SellerStatus sellerStatus;
  final SellerDocPicker? docPicker;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);

    switch (sellerStatus) {
      case SellerStatus.none:
        return SellerOnboardingScreen(
          key: const Key('seller_status_none'),
          docPicker: docPicker,
        );
      case SellerStatus.pendingVerification:
        return SellerAdditionalDocsScreen(
          key: const Key('seller_status_pending'),
          docPicker: docPicker,
        );
      case SellerStatus.onHold:
        return _SellerStatusCard(
          key: const Key('seller_status_on_hold'),
          icon: Icons.pause_circle_outline,
          title: l10n.sellerOnHoldTitle,
          subtitle: l10n.sellerOnHoldSubtitle,
        );
      case SellerStatus.suspended:
        return _SellerStatusCard(
          key: const Key('seller_status_suspended'),
          icon: Icons.block_outlined,
          title: l10n.sellerSuspendedTitle,
          subtitle: l10n.sellerSuspendedSubtitle,
        );
      case SellerStatus.verifiedActive:
        return const _VerifiedSellerWorkspace(
          key: Key('seller_status_verified_active'),
        );
    }
  }
}

class _VerifiedSellerWorkspace extends StatefulWidget {
  const _VerifiedSellerWorkspace({super.key});

  @override
  State<_VerifiedSellerWorkspace> createState() =>
      _VerifiedSellerWorkspaceState();
}

class _VerifiedSellerWorkspaceState extends State<_VerifiedSellerWorkspace> {
  int _selectedIndex = 0;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(
      children: [
        Expanded(
          child: IndexedStack(
            key: const Key('seller_indexed_stack'),
            index: _selectedIndex,
            children: [
              SellerOrdersScreen(isActive: _selectedIndex == 0),
              const SellerCatalogueScreen(),
              const SellerSetupScreen(),
            ],
          ),
        ),
        NavigationBar(
          selectedIndex: _selectedIndex,
          onDestinationSelected: (idx) => setState(() => _selectedIndex = idx),
          destinations: [
            NavigationDestination(
              key: const Key('seller_nav_orders'),
              icon: const Icon(Icons.receipt_long_outlined),
              label: l10n.sellerTabOrders,
            ),
            NavigationDestination(
              key: const Key('seller_nav_catalogue'),
              icon: const Icon(Icons.inventory_2_outlined),
              label: l10n.sellerTabCatalogue,
            ),
            NavigationDestination(
              key: const Key('seller_nav_setup'),
              icon: const Icon(Icons.storefront_outlined),
              label: l10n.sellerTabSetup,
            ),
          ],
        ),
      ],
    );
  }
}

class _SellerStatusCard extends StatelessWidget {
  const _SellerStatusCard({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
  });

  final IconData icon;
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 56),
            const SizedBox(height: 16),
            Text(
              title,
              style: Theme.of(context).textTheme.titleLarge,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              subtitle,
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }
}
