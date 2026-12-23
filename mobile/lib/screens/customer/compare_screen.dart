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
import 'shop_screen.dart';

class CompareScreen extends StatefulWidget {
  const CompareScreen({super.key, required this.globalProductId});

  final String globalProductId;

  @override
  State<CompareScreen> createState() => _CompareScreenState();
}

class _CompareScreenState extends State<CompareScreen> {
  PriceComparePage? _page;
  bool _isLoading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  Future<void> _load() async {
    final appState = context.read<AppState>();
    final customerState = context.read<CustomerState>();
    final cityId = customerState.selectedCity?.id ?? '';

    setState(() {
      _isLoading = true;
      _error = null;
    });

    try {
      final isDelivery = customerState.fulfilmentType == 'DELIVERY';
      final effectiveAreaId = isDelivery
          ? (customerState.selectedArea?.id ??
              (customerState.areas.isNotEmpty
                  ? customerState.areas.first.id
                  : null))
          : customerState.selectedArea?.id;
      final page = await appState.apiClient.compareGlobalProduct(
        widget.globalProductId,
        cityId: cityId,
        fulfilmentType: customerState.fulfilmentType,
        areaId: effectiveAreaId,
        lat: customerState.lat,
        lng: customerState.lng,
        cityWide: isDelivery ? false : customerState.cityWide,
      );
      if (!mounted) return;
      setState(() {
        _page = page;
        _isLoading = false;
      });
    } on ApiError catch (err) {
      if (!mounted) return;
      setState(() {
        _error = err.friendlyMessage;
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

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = context.watch<AppState>().locale.languageCode;

    return Scaffold(
      appBar: AppBar(
        title: Text(
          _page != null
              ? '${l10n.priceCompareTitle} — ${_page!.globalProduct.localizedName(lang)}'
              : l10n.priceCompareTitle,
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
                : _page == null || _page!.items.isEmpty
                    ? Center(child: Text(l10n.noListingsFound))
                    : ListView.separated(
                      padding: const EdgeInsets.all(12),
                      itemCount: _page!.items.length,
                      separatorBuilder: (_, _) => const SizedBox(height: 8),
                      itemBuilder: (context, index) {
                        final item = _page!.items[index];
                        return Card(
                          key: Key('compare_item_${item.listingId}'),
                          child: ListTile(
                            leading: ProduceImage(
                              size: 52,
                              titleEn: item.titleEn,
                              titleUr: item.titleUr,
                              imageUrl: _page!.globalProduct.referenceImagePath,
                            ),
                            title: Text(item.localizedShopName(lang)),
                            subtitle: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(item.localizedTitle(lang)),
                                const SizedBox(height: 2),
                                Text(
                                  '${l10n.perUnitLabel(formatPkr(item.normalizedUnitPricePkr), item.normalizedBaseUnit)} • ${l10n.kmAway(item.distanceKm.toStringAsFixed(1))}',
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ],
                            ),
                            trailing: FilledButton.tonal(
                              onPressed: () {
                                Navigator.of(context).push(
                                  MaterialPageRoute<void>(
                                    builder: (_) =>
                                        ShopScreen(sellerId: item.sellerId),
                                  ),
                                );
                              },
                              child: Text(item.isCurrentlyOpen
                                  ? l10n.openBadge
                                  : l10n.closedBadge),
                            ),
                          ),
                        );
                      },
                    ),
      ),
    );
  }
}
