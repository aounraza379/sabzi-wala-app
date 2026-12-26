import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_error.dart';
import '../../l10n/app_localizations.dart';
import '../../models/discovery.dart';
import '../../models/json_helpers.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
import '../../widgets/brand_background.dart';
import '../../widgets/produce_image.dart';
import '../../widgets/shimmer_skeletons.dart';
import '../../widgets/status_labels.dart';
import 'compare_screen.dart';

class ShopScreen extends StatefulWidget {
  const ShopScreen({
    super.key,
    required this.sellerId,
    this.shopSummary,
  });

  final String sellerId;
  final ShopSummary? shopSummary;

  @override
  State<ShopScreen> createState() => _ShopScreenState();
}

class _ShopScreenState extends State<ShopScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  ShopDetail? _detail;
  List<ListingItem> _listings = const [];
  ShopReviewsPage? _reviews;
  String? _selectedCategoryId;
  bool _isLoading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final appState = context.read<AppState>();
    final customerState = context.read<CustomerState>();
    setState(() {
      _isLoading = true;
      _error = null;
    });

    try {
      final api = appState.apiClient;
      final results = await Future.wait<dynamic>([
        api.getShopDetail(
          widget.sellerId,
          lat: customerState.lat,
          lng: customerState.lng,
          areaId: customerState.selectedArea?.id,
        ),
        api.getShopListings(widget.sellerId),
        api.getShopReviews(widget.sellerId),
      ]);
      final detail = results[0] as ShopDetail;
      final listings = results[1] as List<ListingItem>;
      final reviews = results[2] as ShopReviewsPage;
      if (!mounted) return;
      setState(() {
        _detail = detail;
        _listings = listings;
        _reviews = reviews;
        _isLoading = false;
      });
    } on ApiError catch (err) {
      if (!mounted) return;
      setState(() {
        _error = err.message;
        _isLoading = false;
      });
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _error = err.toString();
        _isLoading = false;
      });
    }
  }

  Future<void> _handleAddToCart(ListingItem listing) async {
    final l10n = AppLocalizations.of(context);
    final customerState = context.read<CustomerState>();
    final added = await customerState.addToCart(
      listing: listing,
      quantity: 1.0,
      shopNameEn: _detail?.shopNameEn ?? widget.shopSummary?.shopNameEn,
      shopNameUr: _detail?.shopNameUr ?? widget.shopSummary?.shopNameUr,
    );

    if (!mounted) return;
    if (added) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.addedToCart)),
      );
      return;
    }

    if (customerState.pendingConflict != null) {
      final confirm = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(l10n.sellerSwitchTitle),
          content: Text(l10n.sellerSwitchMessage),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.cancelButton),
            ),
            FilledButton(
              key: const Key('confirm_seller_switch_button'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.switchSellerConfirm),
            ),
          ],
        ),
      );
      if (confirm == true && mounted) {
        if (!customerState.isAuthenticated) {
          await customerState.addToCart(
            listing: listing,
            quantity: 1.0,
            shopNameEn: _detail?.shopNameEn ?? widget.shopSummary?.shopNameEn,
            shopNameUr: _detail?.shopNameUr ?? widget.shopSummary?.shopNameUr,
            confirmSellerSwitch: true,
          );
        } else {
          await customerState.resolveConflictAndSwitch();
        }
      } else {
        customerState.dismissConflict();
      }
    } else if (customerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(customerState.errorMessage!)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = context.watch<AppState>().locale.languageCode;
    final customerState = context.watch<CustomerState>();
    final shopName = _detail?.localizedName(lang) ??
        widget.shopSummary?.localizedName(lang) ??
        l10n.appTitle;

    final filteredListings = _selectedCategoryId == null
        ? _listings
        : _listings
            .where((l) => l.sellerCategoryId == _selectedCategoryId)
            .toList();

    return Scaffold(
      appBar: AppBar(
        title: Text(shopName),
        bottom: TabBar(
          controller: _tabController,
          tabs: [
            Tab(text: l10n.listingsTab),
            Tab(text: l10n.reviewsTab),
          ],
        ),
      ),
      body: BrandBackground(
        subtle: true,
        child: _isLoading
            ? SkeletonList(
                itemBuilder: (_, _) => const ListingRowSkeleton(),
              )
            : _error != null
                ? Center(child: Text(_error!))
                : Column(
                  children: [
                    if (_detail != null)
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(12),
                        color: Theme.of(context).colorScheme.surfaceContainerLow,
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: [
                            ShopBadge(
                              size: 52,
                              imageUrl: _detail?.shopImageUrl ??
                                  widget.shopSummary?.shopImageUrl,
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Wrap(
                                spacing: 12,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Chip(
                                    label: Text(
                                      _detail!.isCurrentlyOpen
                                          ? l10n.openBadge
                                          : friendlyShopStatusLabel(
                                              _detail!.closedReasonBadge,
                                              l10n,
                                            ),
                                    ),
                                    visualDensity: VisualDensity.compact,
                                  ),
                                  Text(
                                    l10n.deliveryFeeLabel(
                                      _detail!.effectiveDeliveryFeePkr <= 0
                                          ? l10n.freeLabel
                                          : formatPkr(
                                              _detail!.effectiveDeliveryFeePkr,
                                            ),
                                    ),
                                  ),
                                  if (_detail!.minOrderAmountPkr != null)
                                    Text(
                                      l10n.minOrderLabel(
                                        formatPkr(_detail!.minOrderAmountPkr!),
                                      ),
                                    ),
                                  if (_detail!.avgRating != null)
                                    Text(
                                      '★ ${_detail!.avgRating!.toStringAsFixed(1)} (${_detail!.ratingCount})',
                                    ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    Expanded(
                      child: TabBarView(
                        controller: _tabController,
                        children: [
                          _buildListingsTab(
                            context,
                            l10n,
                            lang,
                            filteredListings,
                            customerState,
                          ),
                          _buildReviewsTab(context, l10n),
                        ],
                      ),
                    ),
                  ],
                ),
      ),
    );
  }

  Widget _buildListingsTab(
    BuildContext context,
    AppLocalizations l10n,
    String lang,
    List<ListingItem> listings,
    CustomerState customerState,
  ) {
    final categories = _detail?.sellerCategories ?? const [];
    return Column(
      children: [
        if (categories.isNotEmpty)
          SizedBox(
            height: 48,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                    label: Text(l10n.allAreasLabel),
                    selected: _selectedCategoryId == null,
                    onSelected: (_) =>
                        setState(() => _selectedCategoryId = null),
                  ),
                ),
                ...categories.map(
                  (c) => Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(c.localizedName(lang)),
                      selected: _selectedCategoryId == c.id,
                      onSelected: (_) =>
                          setState(() => _selectedCategoryId = c.id),
                    ),
                  ),
                ),
              ],
            ),
          ),
        Expanded(
          child: listings.isEmpty
              ? Center(child: Text(l10n.noListingsFound))
              : ListView.separated(
                  padding: const EdgeInsets.all(12),
                  itemCount: listings.length,
                  separatorBuilder: (_, _) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final item = listings[index];
                    final qtyInCart = customerState.quantityInCart(item.id);
                    return Card(
                      key: Key('listing_card_${item.id}'),
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Row(
                          children: [
                            ProduceImage(
                              size: 64,
                              titleEn: item.titleEn,
                              titleUr: item.titleUr,
                              imageUrl: item.imagePath,
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    item.localizedTitle(lang),
                                    style:
                                        Theme.of(context).textTheme.titleMedium,
                                  ),
                                  const SizedBox(height: 4),
                                  Text(
                                    '${formatPkr(item.pricePkr)} / ${item.unitDisplay}',
                                    style: Theme.of(context)
                                        .textTheme
                                        .bodyMedium
                                        ?.copyWith(fontWeight: FontWeight.w600),
                                  ),
                                  const SizedBox(height: 4),
                                  if (!item.effectiveIsAvailable)
                                    Text(
                                      l10n.outOfStockBadge,
                                      style: TextStyle(
                                        color: Theme.of(context)
                                            .colorScheme
                                            .error,
                                      ),
                                    )
                                  else if (item.stockMode == 'LIMITED' &&
                                      item.stockQty != null)
                                    Text(
                                      l10n.limitedStockLabel(
                                        formatQty(item.stockQty!),
                                      ),
                                      style: Theme.of(context)
                                          .textTheme
                                          .bodySmall,
                                    ),
                                  if (item.globalProductId != null)
                                    TextButton.icon(
                                      key: Key('compare_prices_${item.id}'),
                                      style: TextButton.styleFrom(
                                        padding: EdgeInsets.zero,
                                        minimumSize: const Size(0, 32),
                                        tapTargetSize:
                                            MaterialTapTargetSize.shrinkWrap,
                                      ),
                                      onPressed: () {
                                        Navigator.of(context).push(
                                          MaterialPageRoute<void>(
                                            builder: (_) => CompareScreen(
                                              globalProductId:
                                                  item.globalProductId!,
                                            ),
                                          ),
                                        );
                                      },
                                      icon: const Icon(
                                        Icons.compare_arrows,
                                        size: 16,
                                      ),
                                      label: Text(l10n.comparePricesButton),
                                    ),
                                ],
                              ),
                            ),
                            if (qtyInCart > 0)
                              Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  IconButton(
                                    key: Key('stepper_dec_${item.id}'),
                                    visualDensity: VisualDensity.compact,
                                    constraints: const BoxConstraints(
                                      minWidth: 36,
                                      minHeight: 36,
                                    ),
                                    icon: const Icon(
                                      Icons.remove_circle_outline,
                                    ),
                                    onPressed: () {
                                      final next = qtyInCart - 1;
                                      if (next <= 0) {
                                        customerState.removeCartItem(item.id);
                                      } else {
                                        customerState.updateCartItemQuantity(
                                          item.id,
                                          next,
                                        );
                                      }
                                    },
                                  ),
                                  Text(
                                    formatQty(qtyInCart),
                                    key: Key('stepper_qty_${item.id}'),
                                    style: Theme.of(context)
                                        .textTheme
                                        .titleSmall
                                        ?.copyWith(fontWeight: FontWeight.w600),
                                  ),
                                  IconButton(
                                    key: Key('stepper_inc_${item.id}'),
                                    visualDensity: VisualDensity.compact,
                                    constraints: const BoxConstraints(
                                      minWidth: 36,
                                      minHeight: 36,
                                    ),
                                    icon: const Icon(Icons.add_circle_outline),
                                    onPressed: item.effectiveIsAvailable
                                        ? () => customerState
                                            .updateCartItemQuantity(
                                              item.id,
                                              qtyInCart + 1,
                                            )
                                        : null,
                                  ),
                                ],
                              )
                            else
                              FilledButton(
                                key: Key('add_to_cart_${item.id}'),
                                onPressed: item.effectiveIsAvailable
                                    ? () => _handleAddToCart(item)
                                    : null,
                                child: Text(l10n.addToCartButton),
                              ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }

  Widget _buildReviewsTab(BuildContext context, AppLocalizations l10n) {
    final items = _reviews?.items ?? const [];
    if (items.isEmpty) {
      return Center(child: Text(l10n.noReviewsFound));
    }
    return ListView.separated(
      padding: const EdgeInsets.all(12),
      itemCount: items.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final r = items[index];
        return Card(
          child: ListTile(
            title: Row(
              children: [
                Text('★ ${r.rating}'),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    r.reviewerDisplayName ?? 'Customer',
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
            subtitle: r.commentText != null && r.commentText!.isNotEmpty
                ? Text(r.commentText!)
                : null,
          ),
        );
      },
    );
  }
}
