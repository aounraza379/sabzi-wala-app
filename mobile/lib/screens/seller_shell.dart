import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../models/auth_me.dart';

/// Role and `seller_status`-gated shell for Seller Mode.
class SellerShell extends StatelessWidget {
  const SellerShell({super.key, required this.sellerStatus});

  final SellerStatus sellerStatus;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);

    switch (sellerStatus) {
      case SellerStatus.none:
        return _SellerStatusCard(
          key: const Key('seller_status_none'),
          icon: Icons.add_business_outlined,
          title: l10n.sellerOnboardingTitle,
          subtitle: l10n.sellerOnboardingSubtitle,
          actionLabel: l10n.sellerStartOnboarding,
          onAction: () {
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(content: Text(l10n.sellerOnboardingTitle)),
            );
          },
        );
      case SellerStatus.pendingVerification:
        return _SellerStatusCard(
          key: const Key('seller_status_pending'),
          icon: Icons.hourglass_top_outlined,
          title: l10n.sellerPendingTitle,
          subtitle: l10n.sellerPendingSubtitle,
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
        return _SellerStatusCard(
          key: const Key('seller_status_verified_active'),
          icon: Icons.store_outlined,
          title: l10n.sellerHomeTitle,
          subtitle: l10n.sellerHomeSubtitle,
        );
    }
  }
}

class _SellerStatusCard extends StatelessWidget {
  const _SellerStatusCard({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final String? actionLabel;
  final VoidCallback? onAction;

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
            if (actionLabel != null && onAction != null) ...[
              const SizedBox(height: 20),
              FilledButton(
                onPressed: onAction,
                child: Text(actionLabel!),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
