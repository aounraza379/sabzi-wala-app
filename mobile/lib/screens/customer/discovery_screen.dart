import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/discovery.dart';
import '../../models/json_helpers.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
import '../../widgets/produce_image.dart';
import '../../widgets/shimmer_skeletons.dart';
import '../../widgets/status_labels.dart';
import 'compare_screen.dart';
import 'shop_screen.dart';

class DiscoveryScreen extends StatefulWidget {
  const DiscoveryScreen({super.key});

  @override
  State<DiscoveryScreen> createState() => _DiscoveryScreenState();
}

class _DiscoveryScreenState extends State<DiscoveryScreen> {
  final TextEditingController _searchController = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<CustomerState>().initDiscovery();
    });
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _showManualLocationDialog(
    BuildContext context,
    CustomerState customerState,
    AppLocalizations l10n,
  ) async {
    final latCtrl = TextEditingController(
      text: customerState.lat.toStringAsFixed(4),
    );
    final lngCtrl = TextEditingController(
      text: customerState.lng.toStringAsFixed(4),
    );

    final result = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.manualLocationButton),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              key: const Key('manual_lat_field'),
              controller: latCtrl,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
                signed: true,
              ),
              decoration: InputDecoration(labelText: l10n.latitudeLabel),
            ),
            const SizedBox(height: 8),
            TextField(
              key: const Key('manual_lng_field'),
              controller: lngCtrl,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
                signed: true,
              ),
              decoration: InputDecoration(labelText: l10n.longitudeLabel),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.cancelButton),
          ),
          FilledButton(
            key: const Key('snap_location_submit'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.snapLocationButton),
          ),
        ],
      ),
    );

    if (result == true && mounted) {
      final lat = double.tryParse(latCtrl.text.trim());
      final lng = double.tryParse(lngCtrl.text.trim());
      if (lat != null && lng != null) {
        await customerState.snapManualLocation(lat, lng);
      }
    }
    latCtrl.dispose();
    lngCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final appState = context.watch<AppState>();
    final customerState = context.watch<CustomerState>();
    final lang = appState.locale.languageCode;

    return Column(
      children: [
        // Compact guest sign-in bar (authenticated customers go straight to location/search)
        if (!appState.isAuthenticated)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 6),
            color: Theme.of(context).colorScheme.surfaceContainerLow,
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    l10n.guestTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                FilledButton.tonal(
                  key: const Key('guest_sign_in_button'),
                  onPressed: () => appState.openAuthScreen(),
                  child: Text(l10n.signIn),
                ),
              ],
            ),
          ),

        // Location & Fulfilment Controls
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
          child: Column(
            children: [
              Row(
                children: [
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      key: const Key('city_dropdown'),
                      isExpanded: true,
                      initialValue: customerState.selectedCity?.id,
                      decoration: InputDecoration(
                        labelText: l10n.cityLabel,
                        isDense: true,
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 8,
                        ),
                      ),
                      items: customerState.cities
                          .map(
                            (c) => DropdownMenuItem<String>(
                              value: c.id,
                              child: Text(
                                c.localizedName(lang),
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                          )
                          .toList(),
                      onChanged: (cityId) {
                        if (cityId == null) return;
                        final city = customerState.cities.firstWhere(
                          (c) => c.id == cityId,
                        );
                        customerState.selectCity(city);
                      },
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Builder(
                      builder: (context) {
                        final isDelivery =
                            customerState.fulfilmentType == 'DELIVERY';
                        final effectiveAreaId = isDelivery
                            ? (customerState.areas.any(
                                    (a) => a.id == customerState.selectedArea?.id)
                                ? customerState.selectedArea?.id
                                : (customerState.areas.isNotEmpty
                                    ? customerState.areas.first.id
                                    : null))
                            : (customerState.areas.any(
                                    (a) => a.id == customerState.selectedArea?.id)
                                ? customerState.selectedArea?.id
                                : null);
                        return DropdownButtonFormField<String?>(
                          key: const Key('area_dropdown'),
                          isExpanded: true,
                          initialValue: effectiveAreaId,
                          decoration: InputDecoration(
                            labelText: l10n.areaLabel,
                            isDense: true,
                            contentPadding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 8,
                            ),
                          ),
                          items: [
                            if (!isDelivery)
                              DropdownMenuItem<String?>(
                                value: null,
                                child: Text(l10n.allAreasLabel),
                              ),
                            ...customerState.areas.map(
                              (a) => DropdownMenuItem<String?>(
                                value: a.id,
                                child: Text(
                                  a.localizedName(lang),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                            ),
                          ],
                          onChanged: (areaId) {
                            if (areaId == null) {
                              customerState.selectArea(null);
                            } else {
                              final area = customerState.areas.firstWhere(
                                (a) => a.id == areaId,
                              );
                              customerState.selectArea(area);
                            }
                          },
                        );
                      },
                    ),
                  ),
                  const SizedBox(width: 6),
                  IconButton(
                    key: const Key('manual_location_button'),
                    tooltip: l10n.manualLocationButton,
                    icon: const Icon(Icons.my_location_outlined),
                    onPressed: () => _showManualLocationDialog(
                      context,
                      customerState,
                      l10n,
                    ),
                  ),
                ],
              ),
              if (customerState.lastSnap != null) ...[
                const SizedBox(height: 4),
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: Text(
                    customerState.lastSnap!.snapped &&
                            customerState.lastSnap!.area != null
                        ? l10n.snappedToArea(
                            customerState.lastSnap!.area!.localizedName(lang),
                          )
                        : l10n.outsideThreshold,
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: customerState.lastSnap!.snapped
                              ? Colors.green.shade700
                              : Colors.orange.shade800,
                        ),
                  ),
                ),
              ],
              const SizedBox(height: 8),
              Row(
                children: [
                  ChoiceChip(
                    key: const Key('fulfilment_delivery'),
                    label: Text(l10n.deliveryLabel),
                    selected: customerState.fulfilmentType == 'DELIVERY',
                    onSelected: (_) =>
                        customerState.setFulfilmentType('DELIVERY'),
                  ),
                  const SizedBox(width: 8),
                  ChoiceChip(
                    key: const Key('fulfilment_pickup'),
                    label: Text(l10n.pickupLabel),
                    selected: customerState.fulfilmentType == 'PICKUP',
                    onSelected: (_) =>
                        customerState.setFulfilmentType('PICKUP'),
                  ),
                  const Spacer(),
                  if (customerState.fulfilmentType == 'PICKUP')
                    FilterChip(
                      key: const Key('city_wide_toggle'),
                      label: Text(l10n.cityWideLabel),
                      selected: customerState.cityWide,
                      onSelected: (v) => customerState.setCityWide(v),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              TextField(
                key: const Key('discovery_search_field'),
                controller: _searchController,
                textInputAction: TextInputAction.search,
                decoration: InputDecoration(
                  hintText: l10n.searchHint,
                  prefixIcon: const Icon(Icons.search),
                  suffixIcon: _searchController.text.isNotEmpty
                      ? IconButton(
                          icon: const Icon(Icons.clear),
                          onPressed: () {
                            _searchController.clear();
                            customerState.clearSearch();
                            setState(() {});
                          },
                        )
                      : null,
                  isDense: true,
                  border: const OutlineInputBorder(),
                ),
                onChanged: (_) => setState(() {}),
                onSubmitted: (value) => customerState.search(value),
              ),
            ],
          ),
        ),

        if (customerState.errorMessage != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            child: Text(
              customerState.errorMessage!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),

        // Shop & Search Results
        Expanded(
          child: customerState.isLoadingShops || customerState.isSearching
              ? SkeletonList(
                  itemBuilder: (_, _) => const ShopCardSkeleton(),
                )
              : customerState.searchQuery.isNotEmpty &&
                      customerState.searchResult != null
                  ? _SearchResultsList(
                      result: customerState.searchResult!,
                      lang: lang,
                    )
                  : _ShopsList(
                      shops: customerState.shops,
                      lang: lang,
                    ),
        ),
      ],
    );
  }
}

class _ShopsList extends StatelessWidget {
  const _ShopsList({
    required this.shops,
    required this.lang,
  });

  final List<ShopSummary> shops;
  final String lang;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    if (shops.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Text(l10n.noShopsFound, textAlign: TextAlign.center),
        ),
      );
    }

    return ListView.separated(
      padding: const EdgeInsets.all(12),
      itemCount: shops.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final shop = shops[index];
        return _ShopCard(shop: shop, lang: lang);
      },
    );
  }
}

class _SearchResultsList extends StatelessWidget {
  const _SearchResultsList({
    required this.result,
    required this.lang,
  });

  final DiscoverySearchResult result;
  final String lang;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    if (result.shops.isEmpty && result.listings.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Text(l10n.noShopsFound, textAlign: TextAlign.center),
        ),
      );
    }

    return ListView(
      padding: const EdgeInsets.all(12),
      children: [
        if (result.shops.isNotEmpty) ...[
          Text(
            l10n.shopsSectionTitle,
            style: Theme.of(context).textTheme.titleSmall,
          ),
          const SizedBox(height: 6),
          ...result.shops.map(
            (s) => Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: _ShopCard(shop: s, lang: lang),
            ),
          ),
          const SizedBox(height: 8),
        ],
        if (result.listings.isNotEmpty) ...[
          Text(
            l10n.productsSectionTitle,
            style: Theme.of(context).textTheme.titleSmall,
          ),
          const SizedBox(height: 6),
          ...result.listings.map(
            (item) => Card(
              child: ListTile(
                leading: ProduceImage(
                  size: 48,
                  titleEn: item.titleEn,
                  titleUr: item.titleUr,
                  imageUrl: item.imagePath,
                ),
                title: Text(item.localizedTitle(lang)),
                subtitle: Text(
                  '${item.localizedShopName(lang)} • ${formatPkr(item.pricePkr)} / ${item.unitDisplay}',
                ),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (item.globalProductId != null)
                      IconButton(
                        tooltip: l10n.comparePricesButton,
                        icon: const Icon(Icons.compare_arrows),
                        onPressed: () {
                          Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => CompareScreen(
                                globalProductId: item.globalProductId!,
                              ),
                            ),
                          );
                        },
                      ),
                    IconButton(
                      icon: const Icon(Icons.storefront_outlined),
                      onPressed: () {
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => ShopScreen(sellerId: item.sellerId),
                          ),
                        );
                      },
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _ShopCard extends StatelessWidget {
  const _ShopCard({
    required this.shop,
    required this.lang,
  });

  final ShopSummary shop;
  final String lang;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final statusLabel = shop.isCurrentlyOpen
        ? l10n.openBadge
        : friendlyShopStatusLabel(shop.closedReasonBadge, l10n);
    final feeText = shop.deliveryFeePkr <= 0
        ? l10n.freeLabel
        : formatPkr(shop.deliveryFeePkr);

    return Opacity(
      opacity: shop.isCurrentlyOpen ? 1.0 : 0.65,
      child: Card(
        key: Key('shop_card_${shop.sellerId}'),
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: () {
            Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => ShopScreen(
                  sellerId: shop.sellerId,
                  shopSummary: shop,
                ),
              ),
            );
          },
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                ShopBadge(size: 48, imageUrl: shop.shopImageUrl),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              shop.localizedName(lang),
                              style: Theme.of(context)
                                  .textTheme
                                  .titleMedium
                                  ?.copyWith(fontWeight: FontWeight.w600),
                            ),
                          ),
                          Chip(
                            label: Text(statusLabel),
                            backgroundColor: Theme.of(context).brightness ==
                                    Brightness.dark
                                ? (shop.isCurrentlyOpen
                                    ? const Color(0xFF14532D)
                                    : const Color(0xFF334155))
                                : (shop.isCurrentlyOpen
                                    ? Colors.green.shade50
                                    : Colors.grey.shade200),
                            labelStyle: TextStyle(
                              fontSize: 12,
                              color: Theme.of(context).brightness ==
                                      Brightness.dark
                                  ? (shop.isCurrentlyOpen
                                      ? const Color(0xFFBBF7D0)
                                      : const Color(0xFFE2E8F0))
                                  : (shop.isCurrentlyOpen
                                      ? Colors.green.shade800
                                      : Colors.grey.shade800),
                            ),
                            visualDensity: VisualDensity.compact,
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Wrap(
                        spacing: 12,
                        runSpacing: 4,
                        children: [
                          Text(l10n.kmAway(shop.distanceKm.toStringAsFixed(1))),
                          Text(l10n.deliveryFeeLabel(feeText)),
                          if (shop.minOrderAmountPkr != null)
                            Text(
                              l10n.minOrderLabel(
                                formatPkr(shop.minOrderAmountPkr!),
                              ),
                            ),
                          if (shop.avgRating != null)
                            Text(
                              '★ ${shop.avgRating!.toStringAsFixed(1)} (${shop.ratingCount})',
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
