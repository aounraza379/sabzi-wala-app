import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../state/app_state.dart';
import '../state/seller_state.dart';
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
        return const _SellerPendingCard(
          key: Key('seller_status_pending'),
        );
      case SellerStatus.additionalVerificationRequired:
        return _SellerResubmitStatusCard(
          key: const Key('seller_status_additional_required'),
          icon: Icons.assignment_late_outlined,
          title: 'Additional Verification Required',
          subtitle:
              'Please review the admin feedback below and upload the requested documents.',
          docPicker: docPicker,
        );
      case SellerStatus.onHold:
        return _SellerResubmitStatusCard(
          key: const Key('seller_status_on_hold'),
          icon: Icons.pause_circle_outline,
          title: l10n.sellerOnHoldTitle,
          subtitle: l10n.sellerOnHoldSubtitle,
          docPicker: docPicker,
        );
      case SellerStatus.rejected:
        return _SellerResubmitStatusCard(
          key: const Key('seller_status_rejected'),
          icon: Icons.error_outline,
          title: 'Verification Rejected',
          subtitle:
              'Your application needs updated documents before your shop can go live.',
          docPicker: docPicker,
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

class _SellerPendingCard extends StatefulWidget {
  const _SellerPendingCard({super.key});

  @override
  State<_SellerPendingCard> createState() => _SellerPendingCardState();
}

class _SellerPendingCardState extends State<_SellerPendingCard> {
  bool _refreshing = false;

  Future<void> _refresh() async {
    setState(() => _refreshing = true);
    try {
      await context.read<AppState>().refreshProfile();
    } finally {
      if (mounted) setState(() => _refreshing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.hourglass_top_outlined, size: 56),
            const SizedBox(height: 16),
            Text(
              'Under Review',
              style: Theme.of(context).textTheme.titleLarge,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              l10n.sellerAdditionalDocsSubtitle,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 20),
            OutlinedButton.icon(
              key: const Key('seller_pending_refresh_btn'),
              onPressed: _refreshing ? null : _refresh,
              icon: _refreshing
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.refresh),
              label: const Text('Refresh Status'),
            ),
          ],
        ),
      ),
    );
  }
}

class _SellerResubmitStatusCard extends StatefulWidget {
  const _SellerResubmitStatusCard({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    this.docPicker,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final SellerDocPicker? docPicker;

  @override
  State<_SellerResubmitStatusCard> createState() =>
      _SellerResubmitStatusCardState();
}

class _SellerResubmitStatusCardState extends State<_SellerResubmitStatusCard> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final sellerState = context.read<SellerState?>();
      if (sellerState != null &&
          sellerState.profile == null &&
          !sellerState.isLoadingProfile) {
        sellerState.loadProfile();
      }
    });
  }

  Future<void> _openResubmit() async {
    await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) => Scaffold(
          appBar: AppBar(title: const Text('Re-submit Verification Documents')),
          body: SellerAdditionalDocsScreen(
            docPicker: widget.docPicker,
            popOnSuccess: true,
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final sellerState = context.watch<SellerState?>();
    final adminNotes =
        sellerState?.profile?.latestVerificationRequest?.adminNotes?.trim();

    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(widget.icon, size: 56),
            const SizedBox(height: 16),
            Text(
              widget.title,
              style: Theme.of(context).textTheme.titleLarge,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              widget.subtitle,
              textAlign: TextAlign.center,
            ),
            if (adminNotes != null && adminNotes.isNotEmpty) ...[
              const SizedBox(height: 16),
              Container(
                key: const Key('seller_admin_notes_box'),
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: Colors.amber.shade50,
                  border: Border.all(color: Colors.amber.shade400),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Admin Feedback',
                      style: Theme.of(context).textTheme.labelLarge?.copyWith(
                            color: Colors.amber.shade900,
                          ),
                    ),
                    const SizedBox(height: 4),
                    Text(adminNotes),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 20),
            FilledButton.icon(
              key: const Key('seller_resubmit_docs_btn'),
              onPressed: _openResubmit,
              icon: const Icon(Icons.upload_file_outlined),
              label: const Text('Fix & Re-submit Documents'),
            ),
          ],
        ),
      ),
    );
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
