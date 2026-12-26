import 'dart:async';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../models/seller.dart';
import '../state/app_state.dart';
import '../state/customer_state.dart';
import '../state/notification_state.dart';
import '../state/seller_state.dart';
import '../widgets/brand_background.dart';
import '../widgets/produce_image.dart';
import 'customer_shell.dart';
import 'guest_shell.dart';
import 'notifications_screen.dart';
import 'profile_screen.dart';
import 'seller_shell.dart';

/// Main application shell with drawer (EN/UR toggle, Customer/Seller mode switcher,
/// Sign Out) and status/lockout gating.
class HomeShell extends StatelessWidget {
  const HomeShell({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final appState = context.watch<AppState>();

    if (appState.isAnonymized) {
      return _LockoutScreen(
        key: const Key('lockout_anonymized'),
        icon: Icons.person_off_outlined,
        title: l10n.anonymizedTitle,
        message: l10n.anonymizedMessage,
        onSignOut: appState.signOut,
        signOutLabel: l10n.signOut,
      );
    }

    if (appState.isBanned) {
      return _LockoutScreen(
        key: const Key('lockout_banned'),
        icon: Icons.gpp_bad_outlined,
        title: l10n.bannedTitle,
        message: l10n.bannedMessage,
        onSignOut: appState.signOut,
        signOutLabel: l10n.signOut,
      );
    }

    if (appState.isAdminOnly) {
      return _LockoutScreen(
        key: const Key('lockout_admin_only'),
        icon: Icons.admin_panel_settings_outlined,
        title: l10n.adminOnlyTitle,
        message: l10n.adminOnlyMessage,
        onSignOut: appState.signOut,
        signOutLabel: l10n.signOut,
      );
    }

    final Widget activeShell;
    if (!appState.isAuthenticated || appState.mode == AppMode.guest) {
      activeShell = const GuestShell();
    } else if (appState.mode == AppMode.seller) {
      activeShell = SellerShell(sellerStatus: appState.sellerStatus);
    } else {
      activeShell = const CustomerShell();
    }

    final showNotificationsBell =
        appState.isAuthenticated && !appState.isLockedOut;
    final unreadCount = showNotificationsBell
        ? context.watch<NotificationState>().unreadCount
        : 0;
    final showSellerBadge =
        appState.isAuthenticated && appState.mode == AppMode.seller;

    return Scaffold(
      appBar: AppBar(
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: Image.asset(
                kLogoAssetPath,
                key: const Key('appbar_logo_image'),
                width: 32,
                height: 32,
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => Container(
                  width: 32,
                  height: 32,
                  color: const Color(0xFFE8F5E9),
                  alignment: Alignment.center,
                  child: const Icon(
                    Icons.eco_rounded,
                    size: 18,
                    color: Color(0xFF1B5E20),
                  ),
                ),
              ),
            ),
            const SizedBox(width: 10),
            Flexible(
              child: Text(
                l10n.appTitle,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            if (showSellerBadge) ...[
              const SizedBox(width: 8),
              Container(
                key: const Key('appbar_seller_badge'),
                padding: const EdgeInsets.symmetric(
                  horizontal: 8,
                  vertical: 3,
                ),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.2),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(
                    color: Colors.white.withValues(alpha: 0.35),
                  ),
                ),
                child: Text(
                  appState.locale.languageCode == 'ur'
                      ? l10n.sellerMode
                      : 'Seller',
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w600,
                      ),
                ),
              ),
            ],
          ],
        ),
        actions: [
          if (showNotificationsBell)
            IconButton(
              key: const Key('home_notifications_button'),
              tooltip: l10n.notificationsTooltip,
              icon: Badge(
                key: const Key('notifications_unread_badge'),
                isLabelVisible: unreadCount > 0,
                label: Text('$unreadCount'),
                child: const Icon(Icons.notifications_outlined),
              ),
              onPressed: () {
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const NotificationsScreen(),
                  ),
                );
              },
            ),
        ],
      ),
      drawer: _AppDrawer(appState: appState),
      body: BrandBackground(
        subtle: true,
        child: Column(
          children: [
            if (appState.isRestricted)
              _RestrictedBanner(
                restrictionUntil: appState.authMe?.restrictionUntil,
              ),
            Expanded(child: activeShell),
          ],
        ),
      ),
    );
  }
}

class _AppDrawer extends StatelessWidget {
  const _AppDrawer({required this.appState});

  final AppState appState;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final authMe = appState.authMe;
    final isUrdu = appState.locale.languageCode == 'ur';

    return Drawer(
      child: SafeArea(
        child: ListView(
          padding: EdgeInsets.zero,
          children: [
            Container(
              padding: const EdgeInsets.fromLTRB(16, 20, 16, 18),
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [
                    Color(0xFF1B5E20),
                    Color(0xFF2E7D32),
                  ],
                ),
              ),
              child: Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(4),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: Image.asset(
                        kLogoAssetPath,
                        key: const Key('drawer_logo_image'),
                        width: 48,
                        height: 48,
                        fit: BoxFit.cover,
                        errorBuilder: (_, _, _) => Container(
                          width: 48,
                          height: 48,
                          color: const Color(0xFFE8F5E9),
                          alignment: Alignment.center,
                          child: const Icon(
                            Icons.eco_rounded,
                            color: Color(0xFF1B5E20),
                          ),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          authMe?.fullName ?? l10n.guestMode,
                          style:
                              Theme.of(context).textTheme.titleMedium?.copyWith(
                                    color: Colors.white,
                                    fontWeight: FontWeight.bold,
                                  ),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        if ((authMe?.email ?? '').isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            authMe!.email!,
                            style:
                                Theme.of(context).textTheme.bodySmall?.copyWith(
                                      color:
                                          Colors.white.withValues(alpha: 0.9),
                                    ),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ],
                    ),
                  ),
                ],
              ),
            ),
            if (appState.canSwitchCustomerSeller) ...[
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 8,
                ),
                child: Text(
                  l10n.switchMode,
                  style: Theme.of(context).textTheme.labelMedium,
                ),
              ),
              ListTile(
                key: const Key('drawer_customer_mode'),
                leading: const Icon(Icons.shopping_bag_outlined),
                title: Text(l10n.customerMode),
                selected: appState.mode == AppMode.customer,
                onTap: () {
                  appState.switchMode(AppMode.customer);
                  context
                      .read<NotificationState>()
                      .setTargetRole('customer', refresh: true);
                  final customerState = context.read<CustomerState>();
                  unawaited(customerState.loadCart(silent: true));
                  unawaited(customerState.loadOrders(silent: true));
                  Navigator.of(context).pop();
                },
              ),
              ListTile(
                key: const Key('drawer_seller_mode'),
                leading: const Icon(Icons.storefront_outlined),
                title: Text(l10n.sellerMode),
                selected: appState.mode == AppMode.seller,
                onTap: () {
                  appState.switchMode(AppMode.seller);
                  context
                      .read<NotificationState>()
                      .setTargetRole('seller', refresh: true);
                  if (appState.sellerStatus == SellerStatus.verifiedActive) {
                    final sellerState = context.read<SellerState>();
                    unawaited(
                      sellerState.loadOrders(
                        SellerOrderTab.newOrders,
                        silent: true,
                      ),
                    );
                    unawaited(sellerState.loadCatalogue(silent: true));
                  }
                  Navigator.of(context).pop();
                },
              ),
              const Divider(),
            ],
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Text(
                l10n.languageLabel,
                style: Theme.of(context).textTheme.labelMedium,
              ),
            ),
            ListTile(
              key: const Key('drawer_lang_en'),
              leading: const Icon(Icons.language),
              title: Text(l10n.englishLabel),
              selected: !isUrdu,
              onTap: () async {
                Navigator.of(context).pop();
                await appState.setLocale(const Locale('en'));
              },
            ),
            ListTile(
              key: const Key('drawer_lang_ur'),
              leading: const Icon(Icons.translate),
              title: Text(l10n.urduLabel),
              selected: isUrdu,
              onTap: () async {
                Navigator.of(context).pop();
                await appState.setLocale(const Locale('ur'));
              },
            ),
            const Divider(),
            if (appState.isAuthenticated && !appState.isLockedOut)
              ListTile(
                key: const Key('drawer_profile'),
                leading: const Icon(Icons.person_outline),
                title: Text(l10n.profileMenuTitle),
                onTap: () {
                  Navigator.of(context).pop();
                  Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const ProfileScreen(),
                    ),
                  );
                },
              ),
            ListTile(
              key: const Key('drawer_help_support'),
              leading: const Icon(Icons.help_outline),
              title: Text(l10n.helpSupportMenuTitle),
              onTap: () {
                Navigator.of(context).pop();
                showHelpSupportDialog(context);
              },
            ),
            const Divider(),
            if (appState.isAuthenticated)
              ListTile(
                key: const Key('drawer_sign_out'),
                leading: const Icon(Icons.logout),
                title: Text(l10n.signOut),
                onTap: () async {
                  Navigator.of(context).pop();
                  await appState.signOut();
                },
              )
            else
              ListTile(
                key: const Key('drawer_sign_in'),
                leading: const Icon(Icons.login),
                title: Text(l10n.signIn),
                onTap: () {
                  Navigator.of(context).pop();
                  appState.openAuthScreen();
                },
              ),
          ],
        ),
      ),
    );
  }
}

class _RestrictedBanner extends StatelessWidget {
  const _RestrictedBanner({required this.restrictionUntil});

  final DateTime? restrictionUntil;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final formattedDate = restrictionUntil != null
        ? DateFormat.yMMMd(l10n.localeName).add_jm().format(
              restrictionUntil!.toLocal(),
            )
        : null;

    return Container(
      key: const Key('restricted_banner'),
      width: double.infinity,
      color: Theme.of(context).colorScheme.errorContainer,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            l10n.restrictedBannerTitle,
            style: TextStyle(
              fontWeight: FontWeight.bold,
              color: Theme.of(context).colorScheme.onErrorContainer,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            l10n.restrictedBannerMessage,
            style: TextStyle(
              color: Theme.of(context).colorScheme.onErrorContainer,
            ),
          ),
          if (formattedDate != null) ...[
            const SizedBox(height: 2),
            Text(
              l10n.restrictedUntilMessage(formattedDate),
              style: TextStyle(
                color: Theme.of(context).colorScheme.onErrorContainer,
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _LockoutScreen extends StatelessWidget {
  const _LockoutScreen({
    super.key,
    required this.icon,
    required this.title,
    required this.message,
    required this.onSignOut,
    required this.signOutLabel,
  });

  final IconData icon;
  final String title;
  final String message;
  final Future<void> Function() onSignOut;
  final String signOutLabel;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(
                  icon,
                  size: 64,
                  color: Theme.of(context).colorScheme.error,
                ),
                const SizedBox(height: 16),
                Text(
                  title,
                  style: Theme.of(context).textTheme.headlineSmall,
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 8),
                Text(
                  message,
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 24),
                FilledButton(
                  key: const Key('lockout_sign_out_button'),
                  onPressed: onSignOut,
                  child: Text(signOutLabel),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
