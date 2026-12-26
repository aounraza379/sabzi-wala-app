import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../models/json_helpers.dart';
import '../models/seller.dart';
import '../state/seller_state.dart';
import '../widgets/shimmer_skeletons.dart';
import 'seller_order_detail_screen.dart';

/// 5-tab Seller Order Queue (`new`, `preparing`, `dispatch_ready`, `completed`,
/// `cancelled`) with pull-to-refresh.
class SellerOrdersScreen extends StatefulWidget {
  const SellerOrdersScreen({
    super.key,
    this.isActive = true,
  });

  final bool isActive;

  @override
  State<SellerOrdersScreen> createState() => _SellerOrdersScreenState();
}

class _SellerOrdersScreenState extends State<SellerOrdersScreen>
    with SingleTickerProviderStateMixin {
  static const Duration _autoRefreshInterval = Duration(seconds: 15);
  late final TabController _tabController;
  Timer? _autoRefreshTimer;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(
      length: SellerOrderTab.values.length,
      vsync: this,
    );
    _tabController.addListener(_onTabChanged);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<SellerState>().loadOrders(SellerOrderTab.newOrders);
    });
    if (widget.isActive) {
      _startAutoRefresh();
    }
  }

  @override
  void didUpdateWidget(covariant SellerOrdersScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.isActive && !oldWidget.isActive) {
      _startAutoRefresh();
      final tab = SellerOrderTab.values[_tabController.index];
      unawaited(context.read<SellerState>().loadOrders(tab, silent: true));
    } else if (!widget.isActive && oldWidget.isActive) {
      _stopAutoRefresh();
    }
  }

  void _startAutoRefresh() {
    _autoRefreshTimer?.cancel();
    _autoRefreshTimer = Timer.periodic(_autoRefreshInterval, (_) {
      if (!mounted || !widget.isActive) return;
      final tab = SellerOrderTab.values[_tabController.index];
      unawaited(context.read<SellerState>().loadOrders(tab, silent: true));
    });
  }

  void _stopAutoRefresh() {
    _autoRefreshTimer?.cancel();
    _autoRefreshTimer = null;
  }

  void _onTabChanged() {
    if (_tabController.indexIsChanging) return;
    final tab = SellerOrderTab.values[_tabController.index];
    context.read<SellerState>().loadOrders(tab);
  }

  @override
  void dispose() {
    _stopAutoRefresh();
    _tabController.removeListener(_onTabChanged);
    _tabController.dispose();
    super.dispose();
  }

  String _tabLabel(AppLocalizations l10n, SellerOrderTab tab) {
    switch (tab) {
      case SellerOrderTab.newOrders:
        return l10n.sellerOrderTabNew;
      case SellerOrderTab.preparing:
        return l10n.sellerOrderTabPreparing;
      case SellerOrderTab.dispatchReady:
        return l10n.sellerOrderTabDispatchReady;
      case SellerOrderTab.completed:
        return l10n.sellerOrderTabCompleted;
      case SellerOrderTab.cancelled:
        return l10n.sellerOrderTabCancelled;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.watch<SellerState>();

    return Column(
      children: [
        Material(
          key: const Key('seller_orders_tabbar_surface'),
          color: Theme.of(context).appBarTheme.backgroundColor ??
              Theme.of(context).colorScheme.primary,
          child: TabBar(
            controller: _tabController,
            isScrollable: true,
            tabs: [
              for (final tab in SellerOrderTab.values)
                Tab(
                  key: Key('seller_orders_tab_${tab.apiValue}'),
                  text: _tabLabel(l10n, tab),
                ),
            ],
          ),
        ),
        Expanded(
          child: TabBarView(
            controller: _tabController,
            children: [
              for (final tab in SellerOrderTab.values)
                _SellerOrderTabList(
                  tab: tab,
                  orders: sellerState.ordersForTab(tab),
                  isLoading: sellerState.isLoadingOrders,
                  onRefresh: () => sellerState.loadOrders(tab),
                  onOpenOrder: (order) async {
                    await Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) =>
                            SellerOrderDetailScreen(orderId: order.id),
                      ),
                    );
                    if (mounted) {
                      await sellerState.loadOrders(tab);
                    }
                  },
                ),
            ],
          ),
        ),
      ],
    );
  }
}

class _SellerOrderTabList extends StatelessWidget {
  const _SellerOrderTabList({
    required this.tab,
    required this.orders,
    required this.isLoading,
    required this.onRefresh,
    required this.onOpenOrder,
  });

  final SellerOrderTab tab;
  final List<SellerOrderSummary> orders;
  final bool isLoading;
  final Future<void> Function() onRefresh;
  final Future<void> Function(SellerOrderSummary order) onOpenOrder;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);

    if (isLoading && orders.isEmpty) {
      return SkeletonList(
        itemBuilder: (_, _) => const OrderCardSkeleton(),
      );
    }

    if (orders.isEmpty) {
      return RefreshIndicator(
        onRefresh: onRefresh,
        child: ListView(
          children: [
            const SizedBox(height: 80),
            Center(child: Text(l10n.sellerNoOrdersInTab)),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView.builder(
        padding: const EdgeInsets.all(12),
        itemCount: orders.length,
        itemBuilder: (context, index) {
          final order = orders[index];
          return Card(
            key: Key('seller_order_card_${order.id}'),
            child: ListTile(
              title: Text('#${order.orderNumber} • ${order.orderStatus}'),
              subtitle: Text(
                '${order.customerName ?? 'Customer'} • '
                '${order.fulfilmentType} • ${order.itemCount} items',
              ),
              trailing: Text(
                formatPkr(order.totalCodDuePkr),
                style: Theme.of(context).textTheme.titleSmall,
              ),
              onTap: () => onOpenOrder(order),
            ),
          );
        },
      ),
    );
  }
}
