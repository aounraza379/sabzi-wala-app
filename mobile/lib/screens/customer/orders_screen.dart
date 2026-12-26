import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/json_helpers.dart';
import '../../models/order.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
import '../../widgets/shimmer_skeletons.dart';
import 'order_detail_screen.dart';

class OrdersScreen extends StatefulWidget {
  const OrdersScreen({
    super.key,
    this.isActive = true,
  });

  final bool isActive;

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen> {
  static const Duration _autoRefreshInterval = Duration(seconds: 15);
  Timer? _autoRefreshTimer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<CustomerState>().loadOrders();
    });
    if (widget.isActive) {
      _startAutoRefresh();
    }
  }

  @override
  void didUpdateWidget(covariant OrdersScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.isActive && !oldWidget.isActive) {
      _startAutoRefresh();
      unawaited(context.read<CustomerState>().loadOrders(silent: true));
    } else if (!widget.isActive && oldWidget.isActive) {
      _stopAutoRefresh();
    }
  }

  void _startAutoRefresh() {
    _autoRefreshTimer?.cancel();
    _autoRefreshTimer = Timer.periodic(_autoRefreshInterval, (_) {
      if (!mounted || !widget.isActive) return;
      unawaited(context.read<CustomerState>().loadOrders(silent: true));
    });
  }

  void _stopAutoRefresh() {
    _autoRefreshTimer?.cancel();
    _autoRefreshTimer = null;
  }

  @override
  void dispose() {
    _stopAutoRefresh();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = context.watch<AppState>().locale.languageCode;
    final customerState = context.watch<CustomerState>();
    final isInitialEmptyLoad = customerState.isLoadingOrders &&
        customerState.activeOrders.isEmpty &&
        customerState.historyOrders.isEmpty;

    return DefaultTabController(
      length: 2,
      child: Column(
        children: [
          Material(
            key: const Key('orders_tabbar_surface'),
            color: Theme.of(context).appBarTheme.backgroundColor ??
                Theme.of(context).colorScheme.primary,
            child: TabBar(
              tabs: [
                Tab(
                  key: const Key('orders_active_tab'),
                  text: l10n.activeOrdersTab,
                ),
                Tab(
                  key: const Key('orders_history_tab'),
                  text: l10n.orderHistoryTab,
                ),
              ],
            ),
          ),
          Expanded(
            child: isInitialEmptyLoad
                ? SkeletonList(
                    itemBuilder: (_, _) => const OrderCardSkeleton(),
                  )
                : TabBarView(
                    children: [
                      _OrderList(
                        orders: customerState.activeOrders,
                        lang: lang,
                        l10n: l10n,
                      ),
                      _OrderList(
                        orders: customerState.historyOrders,
                        lang: lang,
                        l10n: l10n,
                      ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}

class _OrderList extends StatelessWidget {
  const _OrderList({
    required this.orders,
    required this.lang,
    required this.l10n,
  });

  final List<OrderSummary> orders;
  final String lang;
  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    if (orders.isEmpty) {
      return Center(child: Text(l10n.noOrdersFound));
    }
    return ListView.separated(
      padding: const EdgeInsets.all(12),
      itemCount: orders.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final order = orders[index];
        return Card(
          key: Key('order_card_${order.id}'),
          child: InkWell(
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => OrderDetailScreen(orderId: order.id),
                ),
              );
            },
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(
                        order.orderNumber,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      Text(
                        formatPkr(order.totalCodDuePkr),
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(order.localizedShopName(lang)),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 6,
                    runSpacing: 4,
                    children: [
                      Chip(
                        label: Text(order.orderStatus),
                        visualDensity: VisualDensity.compact,
                      ),
                      Chip(
                        label: Text(order.paymentStatus),
                        visualDensity: VisualDensity.compact,
                      ),
                      Chip(
                        label: Text(order.deliveryStatus),
                        visualDensity: VisualDensity.compact,
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
