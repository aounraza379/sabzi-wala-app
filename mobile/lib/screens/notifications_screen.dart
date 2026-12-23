import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../models/notification.dart';
import '../state/app_state.dart';
import '../state/notification_state.dart';
import '../widgets/brand_background.dart';
import '../widgets/shimmer_skeletons.dart';
import 'customer/order_detail_screen.dart';
import 'seller_order_detail_screen.dart';

/// Bilingual EN/UR notifications feed with role filter, mark-one-read,
/// mark-all-read, pagination, and deep-link navigation to customer/seller orders.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({
    super.key,
    this.loadOnInit = true,
  });

  final bool loadOnInit;

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  @override
  void initState() {
    super.initState();
    if (widget.loadOnInit) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final notifState = context.read<NotificationState>();
        notifState.loadNotifications(reset: true);
      });
    }
  }

  Future<void> _handleTapNotification(AppNotification item) async {
    final notifState = context.read<NotificationState>();
    if (!item.isRead) {
      await notifState.markRead(item.id);
    }
    if (!mounted) return;

    final link = NotificationState.parseDeepLink(item);
    if (link.type == NotificationLinkTargetType.customerOrder &&
        link.orderId != null) {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => OrderDetailScreen(orderId: link.orderId!),
        ),
      );
    } else if (link.type == NotificationLinkTargetType.sellerOrder &&
        link.orderId != null) {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => SellerOrderDetailScreen(
            orderId: link.orderId!,
            initialComplaintId: link.complaintId,
          ),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    final appState = context.watch<AppState>();
    final notifState = context.watch<NotificationState>();

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.notificationsTitle),
        actions: [
          TextButton(
            key: const Key('notifications_mark_all_read_btn'),
            onPressed: notifState.unreadCount > 0 && !notifState.isLoading
                ? () => notifState.markAllRead()
                : null,
            child: Text(l10n.notificationsMarkAllRead),
          ),
        ],
      ),
      body: BrandBackground(
        subtle: true,
        child: Column(
        children: [
          if (appState.canSwitchCustomerSeller)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Row(
                children: [
                  ChoiceChip(
                    key: const Key('notif_role_customer'),
                    label: Text(l10n.notificationsCustomerRole),
                    selected: notifState.activeTargetRole == 'customer',
                    onSelected: (_) => notifState.setTargetRole('customer'),
                  ),
                  const SizedBox(width: 8),
                  ChoiceChip(
                    key: const Key('notif_role_seller'),
                    label: Text(l10n.notificationsSellerRole),
                    selected: notifState.activeTargetRole == 'seller',
                    onSelected: (_) => notifState.setTargetRole('seller'),
                  ),
                ],
              ),
            ),
          if (notifState.errorMessage != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Card(
                key: const Key('notifications_error_banner'),
                color: Theme.of(context).colorScheme.errorContainer,
                child: ListTile(
                  title: Text(
                    notifState.errorMessage!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.onErrorContainer,
                    ),
                  ),
                  trailing: IconButton(
                    icon: const Icon(Icons.close),
                    onPressed: notifState.clearError,
                  ),
                ),
              ),
            ),
          Expanded(
            child: notifState.isLoading && notifState.items.isEmpty
                ? SkeletonList(
                    itemBuilder: (_, _) => const ListingRowSkeleton(),
                  )
                : notifState.items.isEmpty
                    ? Center(
                        child: Text(
                          l10n.notificationsEmpty,
                          key: const Key('notifications_empty_text'),
                        ),
                      )
                    : RefreshIndicator(
                        onRefresh: () =>
                            notifState.loadNotifications(reset: true),
                        child: ListView.builder(
                          itemCount: notifState.items.length +
                              (notifState.hasMore ? 1 : 0),
                          itemBuilder: (context, index) {
                            if (index >= notifState.items.length) {
                              return Padding(
                                padding: const EdgeInsets.all(16),
                                child: Center(
                                  child: OutlinedButton(
                                    key: const Key(
                                      'notifications_load_more_btn',
                                    ),
                                    onPressed: notifState.isLoadingMore
                                        ? null
                                        : () => notifState.loadMore(),
                                    child: Text(l10n.notificationsLoadMore),
                                  ),
                                ),
                              );
                            }

                            final item = notifState.items[index];
                            return ListTile(
                              key: Key('notification_item_${item.id}'),
                              leading: Icon(
                                item.isRead
                                    ? Icons.notifications_none
                                    : Icons.notifications_active,
                                color: item.isRead
                                    ? null
                                    : Theme.of(context).colorScheme.primary,
                              ),
                              title: Text(
                                item.localizedTitle(lang),
                                style: TextStyle(
                                  fontWeight: item.isRead
                                      ? FontWeight.normal
                                      : FontWeight.bold,
                                ),
                              ),
                              subtitle: Text(item.localizedBody(lang)),
                              trailing: item.isRead
                                  ? null
                                  : Icon(
                                      Icons.circle,
                                      key: Key('notification_unread_${item.id}'),
                                      size: 10,
                                      color: Theme.of(context)
                                          .colorScheme
                                          .primary,
                                    ),
                              onTap: () => _handleTapNotification(item),
                            );
                          },
                        ),
                      ),
          ),
        ],
      ),
      ),
    );
  }
}
