import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/json_helpers.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
import '../../widgets/produce_image.dart';
import '../../widgets/shimmer_skeletons.dart';
import 'checkout_screen.dart';

class CartScreen extends StatefulWidget {
  const CartScreen({super.key});

  @override
  State<CartScreen> createState() => _CartScreenState();
}

class _CartScreenState extends State<CartScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final customerState = context.read<CustomerState>();
      if (customerState.isAuthenticated) {
        customerState.loadCart();
      }
    });
  }

  Future<void> _updateQuantityWithFeedback(
    CustomerState customerState,
    String listingId,
    double nextQty,
  ) async {
    await customerState.updateCartItemQuantity(listingId, nextQty);
    if (!mounted) return;
    final err = customerState.errorMessage;
    if (err != null && err.isNotEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(err)),
      );
      customerState.clearError();
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final appState = context.watch<AppState>();
    final customerState = context.watch<CustomerState>();
    final lang = appState.locale.languageCode;
    final isGuest = !appState.isAuthenticated;

    final mergeResult = customerState.lastMergeResult;
    final hasMergeNotes = mergeResult != null &&
        (mergeResult.warnings.isNotEmpty || mergeResult.skippedItems.isNotEmpty);

    if (customerState.isLoadingCart) {
      return SkeletonList(
        itemBuilder: (_, _) => const ListingRowSkeleton(),
      );
    }

    if (isGuest) {
      final items = customerState.guestItems;
      if (items.isEmpty) {
        return _EmptyCart(l10n: l10n);
      }
      return Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    items.first.localizedShopName(lang),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                TextButton(
                  key: const Key('clear_cart_button'),
                  onPressed: () => customerState.clearCart(),
                  child: Text(l10n.clearCartButton),
                ),
              ],
            ),
          ),
          Expanded(
            child: ListView.separated(
              padding: const EdgeInsets.all(12),
              itemCount: items.length,
              separatorBuilder: (_, _) => const SizedBox(height: 8),
              itemBuilder: (context, index) {
                final item = items[index];
                return Card(
                  child: ListTile(
                    leading: ProduceImage(
                      size: 48,
                      titleEn: item.titleEn,
                      titleUr: item.titleUr,
                    ),
                    title: Text(item.localizedTitle(lang)),
                    subtitle: Text(
                      '${formatPkr(item.unitPricePkr)} / ${item.unitDisplay} • ${formatPkr(item.lineTotalPkr)}',
                    ),
                    trailing: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        IconButton(
                          key: Key('cart_dec_${item.listingId}'),
                          icon: const Icon(Icons.remove_circle_outline),
                          onPressed: () => customerState.updateCartItemQuantity(
                            item.listingId,
                            item.quantity - 1,
                          ),
                        ),
                        Text(formatQty(item.quantity)),
                        IconButton(
                          key: Key('cart_inc_${item.listingId}'),
                          icon: const Icon(Icons.add_circle_outline),
                          onPressed: () => customerState.updateCartItemQuantity(
                            item.listingId,
                            item.quantity + 1,
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: Theme.of(context).colorScheme.surfaceContainerLow,
              border: Border(
                top: BorderSide(color: Theme.of(context).dividerColor),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(l10n.subtotalLabel),
                    Text(
                      formatPkr(customerState.guestSubtotalPkr),
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Text(
                  l10n.guestCheckoutPrompt,
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: 10),
                FilledButton(
                  key: const Key('cart_sign_in_button'),
                  onPressed: () => appState.openAuthScreen(),
                  child: Text(l10n.signInToCheckout),
                ),
              ],
            ),
          ),
        ],
      );
    }

    final cart = customerState.serverCart;
    if (cart == null || cart.isEmpty) {
      return Column(
        children: [
          if (hasMergeNotes) _MergeNoticeCard(mergeResult: mergeResult, onDismiss: customerState.clearLastMergeResult, l10n: l10n),
          Expanded(child: _EmptyCart(l10n: l10n)),
        ],
      );
    }

    final canCheckout =
        cart.meetsMinOrder && !cart.hasUnavailableItems && cart.items.isNotEmpty;

    return Column(
      children: [
        if (hasMergeNotes)
          _MergeNoticeCard(
            mergeResult: mergeResult,
            onDismiss: customerState.clearLastMergeResult,
            l10n: l10n,
          ),
        if (cart.seller != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    cart.seller!.localizedName(lang),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                TextButton(
                  key: const Key('clear_cart_button'),
                  onPressed: () => customerState.clearCart(),
                  child: Text(l10n.clearCartButton),
                ),
              ],
            ),
          ),
        Expanded(
          child: ListView.separated(
            padding: const EdgeInsets.all(12),
            itemCount: cart.items.length,
            separatorBuilder: (_, _) => const SizedBox(height: 8),
            itemBuilder: (context, index) {
              final item = cart.items[index];
              return Card(
                child: ListTile(
                  leading: ProduceImage(
                    size: 48,
                    titleEn: item.titleEn,
                    titleUr: item.titleUr,
                    imageUrl: item.imagePath,
                  ),
                  title: Text(item.localizedTitle(lang)),
                  subtitle: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${formatPkr(item.unitPricePkr)} / ${item.unitDisplay} • ${formatPkr(item.lineTotalPkr)}',
                      ),
                      if (!item.effectiveIsAvailable || !item.isQuantityAvailable)
                        Text(
                          item.unavailableReason ?? l10n.outOfStockBadge,
                          style: TextStyle(
                            color: Theme.of(context).colorScheme.error,
                          ),
                        ),
                    ],
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        key: Key('cart_dec_${item.listingId}'),
                        icon: const Icon(Icons.remove_circle_outline),
                        onPressed: () => _updateQuantityWithFeedback(
                          customerState,
                          item.listingId,
                          item.quantity - 1,
                        ),
                      ),
                      Text(formatQty(item.quantity)),
                      IconButton(
                        key: Key('cart_inc_${item.listingId}'),
                        icon: const Icon(Icons.add_circle_outline),
                        onPressed: () => _updateQuantityWithFeedback(
                          customerState,
                          item.listingId,
                          item.quantity + 1,
                        ),
                      ),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surfaceContainerLow,
            border: Border(
              top: BorderSide(color: Theme.of(context).dividerColor),
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _SummaryRow(
                label: l10n.subtotalLabel,
                value: formatPkr(cart.itemsSubtotalPkr),
              ),
              if (cart.deliveryFeePkr != null)
                _SummaryRow(
                  label: l10n.deliveryLabel,
                  value: cart.deliveryFeePkr! <= 0
                      ? l10n.freeLabel
                      : formatPkr(cart.deliveryFeePkr!),
                ),
              _SummaryRow(
                label: l10n.platformFeeLabel,
                value: formatPkr(cart.platformFeePkr),
              ),
              const Divider(),
              _SummaryRow(
                label: l10n.estimatedTotalLabel,
                value: formatPkr(cart.estimatedTotalPkr),
                bold: true,
              ),
              if (!cart.meetsMinOrder) ...[
                const SizedBox(height: 6),
                Text(
                  l10n.minOrderNotMet,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ],
              if (cart.hasUnavailableItems) ...[
                const SizedBox(height: 6),
                Text(
                  l10n.unavailableItemsInCart,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ],
              const SizedBox(height: 10),
              FilledButton(
                key: const Key('proceed_to_checkout_button'),
                onPressed: canCheckout
                    ? () {
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => const CheckoutScreen(),
                          ),
                        );
                      }
                    : null,
                child: Text(l10n.proceedToCheckout),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _MergeNoticeCard extends StatelessWidget {
  const _MergeNoticeCard({
    required this.mergeResult,
    required this.onDismiss,
    required this.l10n,
  });

  final dynamic mergeResult;
  final VoidCallback onDismiss;
  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.all(12),
      color: Colors.amber.shade50,
      child: ListTile(
        title: Text(l10n.cartMergeWarningsTitle),
        subtitle: Text(
          '${mergeResult.warnings.length} adjustments, ${mergeResult.skippedItems.length} skipped',
        ),
        trailing: IconButton(
          icon: const Icon(Icons.close),
          onPressed: onDismiss,
        ),
      ),
    );
  }
}

class _EmptyCart extends StatelessWidget {
  const _EmptyCart({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.shopping_cart_outlined, size: 56),
            const SizedBox(height: 12),
            Text(
              l10n.emptyCartTitle,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Text(
              l10n.emptyCartSubtitle,
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }
}

class _SummaryRow extends StatelessWidget {
  const _SummaryRow({
    required this.label,
    required this.value,
    this.bold = false,
  });

  final String label;
  final String value;
  final bool bold;

  @override
  Widget build(BuildContext context) {
    final style = bold
        ? Theme.of(context).textTheme.titleMedium
        : Theme.of(context).textTheme.bodyMedium;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(label, style: style),
          Text(value, style: style),
        ],
      ),
    );
  }
}
