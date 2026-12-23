import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../models/json_helpers.dart';
import '../models/seller.dart';
import '../state/seller_state.dart';
import '../widgets/produce_image.dart';
import '../widgets/shimmer_skeletons.dart';

const List<String> kUnitTypes = [
  'kg',
  '500g',
  '250g',
  '100g',
  'dozen',
  'piece',
  'bundle',
  'custom',
];

const List<String> kStockModes = ['NUMERICAL', 'TOGGLE'];

/// Seller catalogue screen: categories CRUD, global product search/import &
/// suggestion, listings CRUD (`NUMERICAL` vs `TOGGLE`), `409` reservation
/// lock dialog, and `acknowledge-global-version`.
class SellerCatalogueScreen extends StatefulWidget {
  const SellerCatalogueScreen({super.key});

  @override
  State<SellerCatalogueScreen> createState() => _SellerCatalogueScreenState();
}

class _SellerCatalogueScreenState extends State<SellerCatalogueScreen> {
  final _globalSearchCtrl = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<SellerState>().loadCatalogue();
    });
  }

  @override
  void dispose() {
    _globalSearchCtrl.dispose();
    super.dispose();
  }

  Future<void> _showCategoryDialog([SellerCategory? existing]) async {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.read<SellerState>();
    final nameEnCtrl = TextEditingController(text: existing?.nameEn ?? '');
    final nameUrCtrl = TextEditingController(text: existing?.nameUr ?? '');
    final orderCtrl = TextEditingController(
      text: (existing?.displayOrder ?? 0).toString(),
    );

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.sellerAddCategory),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              key: const Key('category_name_en_field'),
              controller: nameEnCtrl,
              decoration: InputDecoration(labelText: l10n.sellerCategoryNameEn),
            ),
            TextField(
              key: const Key('category_name_ur_field'),
              controller: nameUrCtrl,
              decoration: InputDecoration(labelText: l10n.sellerCategoryNameUr),
            ),
            TextField(
              controller: orderCtrl,
              decoration: const InputDecoration(labelText: 'Order'),
              keyboardType: TextInputType.number,
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.commonCancel),
          ),
          FilledButton(
            key: const Key('category_dialog_save_btn'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.commonSave),
          ),
        ],
      ),
    );

    if (confirmed != true || !mounted) return;
    final nameEn = nameEnCtrl.text.trim();
    final nameUr = nameUrCtrl.text.trim();
    final displayOrder = int.tryParse(orderCtrl.text.trim()) ?? 0;
    if (nameEn.isEmpty || nameUr.isEmpty) return;

    if (existing == null) {
      await sellerState.createCategory(
        nameEn: nameEn,
        nameUr: nameUr,
        displayOrder: displayOrder,
      );
    } else {
      await sellerState.updateCategory(
        existing.id,
        nameEn: nameEn,
        nameUr: nameUr,
        displayOrder: displayOrder,
      );
    }
  }

  Future<void> _showListingDialog({
    SellerListing? existing,
    GlobalProduct? fromGlobal,
  }) async {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.read<SellerState>();
    final categories = sellerState.categories;
    if (categories.isEmpty) return;

    String selectedCatId =
        existing?.sellerCategoryId ?? categories.first.id;
    String unitType =
        existing?.unitType ?? fromGlobal?.defaultUnitType ?? 'kg';
    if (!kUnitTypes.contains(unitType)) unitType = 'kg';
    String stockMode = existing?.stockMode ?? 'NUMERICAL';
    bool isAvailable = existing?.sellerIsAvailable ?? true;

    final titleEnCtrl = TextEditingController(
      text: existing?.titleEn ?? fromGlobal?.canonicalNameEn ?? '',
    );
    final titleUrCtrl = TextEditingController(
      text: existing?.titleUr ?? fromGlobal?.canonicalNameUr ?? '',
    );
    final priceCtrl = TextEditingController(
      text: existing != null ? existing.pricePkr.toStringAsFixed(0) : '',
    );
    final customUnitCtrl =
        TextEditingController(text: existing?.customUnitLabel ?? '');
    final stockQtyCtrl = TextEditingController(
      text: existing?.stockQty != null ? formatQty(existing!.stockQty!) : '10',
    );

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(existing == null ? l10n.sellerAddListing : existing.titleEn),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                DropdownButtonFormField<String>(
                  initialValue: selectedCatId,
                  decoration:
                      InputDecoration(labelText: l10n.sellerCategoriesTitle),
                  items: categories
                      .map(
                        (c) => DropdownMenuItem<String>(
                          value: c.id,
                          child: Text(c.nameEn),
                        ),
                      )
                      .toList(),
                  onChanged: (v) {
                    if (v != null) setDialogState(() => selectedCatId = v);
                  },
                ),
                TextField(
                  key: const Key('listing_title_en_field'),
                  controller: titleEnCtrl,
                  decoration:
                      InputDecoration(labelText: l10n.sellerTitleEnLabel),
                ),
                TextField(
                  key: const Key('listing_title_ur_field'),
                  controller: titleUrCtrl,
                  decoration:
                      InputDecoration(labelText: l10n.sellerTitleUrLabel),
                ),
                TextField(
                  key: const Key('listing_price_field'),
                  controller: priceCtrl,
                  decoration:
                      InputDecoration(labelText: l10n.sellerPricePkrLabel),
                  keyboardType: TextInputType.number,
                ),
                DropdownButtonFormField<String>(
                  key: const Key('listing_unit_dropdown'),
                  initialValue: unitType,
                  decoration:
                      InputDecoration(labelText: l10n.sellerUnitTypeLabel),
                  items: kUnitTypes
                      .map(
                        (u) => DropdownMenuItem<String>(
                          value: u,
                          child: Text(u),
                        ),
                      )
                      .toList(),
                  onChanged: (v) {
                    if (v != null) setDialogState(() => unitType = v);
                  },
                ),
                if (unitType == 'custom')
                  TextField(
                    controller: customUnitCtrl,
                    decoration:
                        InputDecoration(labelText: l10n.sellerCustomUnitLabel),
                  ),
                DropdownButtonFormField<String>(
                  key: const Key('listing_stock_mode_dropdown'),
                  initialValue: stockMode,
                  isExpanded: true,
                  decoration:
                      InputDecoration(labelText: l10n.sellerStockModeLabel),
                  items: kStockModes
                      .map(
                        (m) => DropdownMenuItem<String>(
                          value: m,
                          child: Text(
                            m == 'NUMERICAL'
                                ? l10n.stockModeCountLabel
                                : l10n.stockModeToggleLabel,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: (v) {
                    if (v != null) setDialogState(() => stockMode = v);
                  },
                ),
                if (stockMode == 'NUMERICAL')
                  TextField(
                    key: const Key('listing_stock_qty_field'),
                    controller: stockQtyCtrl,
                    decoration:
                        InputDecoration(labelText: l10n.sellerStockQtyLabel),
                    keyboardType: TextInputType.number,
                  ),
                SwitchListTile(
                  key: const Key('listing_available_switch'),
                  title: Text(l10n.sellerAvailableToggle),
                  value: isAvailable,
                  onChanged: (v) => setDialogState(() => isAvailable = v),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('listing_dialog_save_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.commonSave),
            ),
          ],
        ),
      ),
    );

    if (confirmed != true || !mounted) return;
    final price = double.tryParse(priceCtrl.text.trim()) ?? 0;
    final stockQty =
        stockMode == 'NUMERICAL' ? double.tryParse(stockQtyCtrl.text.trim()) : null;
    final trimmedTitleEn = titleEnCtrl.text.trim();
    final trimmedTitleUr = titleUrCtrl.text.trim().isNotEmpty
        ? titleUrCtrl.text.trim()
        : trimmedTitleEn;

    if (existing == null) {
      await sellerState.createListing(
        sellerCategoryId: selectedCatId,
        globalProductId: fromGlobal?.id,
        marketplaceCategoryId: fromGlobal?.marketplaceCategoryId,
        titleEn: trimmedTitleEn,
        titleUr: trimmedTitleUr,
        pricePkr: price,
        unitType: unitType,
        customUnitLabel: unitType == 'custom' ? customUnitCtrl.text.trim() : null,
        stockMode: stockMode,
        stockQty: stockQty,
        sellerIsAvailable: isAvailable,
      );
    } else {
      final updated = await sellerState.updateListing(
        existing.id,
        sellerCategoryId: selectedCatId,
        titleEn: trimmedTitleEn,
        titleUr: trimmedTitleUr,
        pricePkr: price,
        unitType: unitType,
        customUnitLabel: unitType == 'custom' ? customUnitCtrl.text.trim() : null,
        stockMode: stockMode,
        stockQty: stockQty,
        sellerIsAvailable: isAvailable,
      );
      if (updated == null && mounted) {
        if (sellerState.errorCode == 'UNRESOLVED_RESERVATIONS_EXIST') {
          await showDialog<void>(
            context: context,
            builder: (ctx) => AlertDialog(
              key: const Key('unresolved_reservations_dialog'),
              title: Text(l10n.sellerUnresolvedReservationsTitle),
              content: Text(l10n.sellerUnresolvedReservationsBody),
              actions: [
                TextButton(
                  onPressed: () => Navigator.of(ctx).pop(),
                  child: Text(l10n.commonClose),
                ),
              ],
            ),
          );
        } else if (sellerState.errorMessage != null) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(sellerState.errorMessage!)),
          );
        }
      }
    }
  }

  Future<void> _showSuggestGlobalDialog() async {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.read<SellerState>();
    final mcatCtrl = TextEditingController();
    final nameEnCtrl = TextEditingController();
    final nameUrCtrl = TextEditingController();
    final notesCtrl = TextEditingController();
    String unitType = 'kg';

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.sellerSuggestGlobalProduct),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  key: const Key('suggest_mcat_field'),
                  controller: mcatCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Marketplace Category ID',
                  ),
                ),
                TextField(
                  key: const Key('suggest_name_en_field'),
                  controller: nameEnCtrl,
                  decoration:
                      InputDecoration(labelText: l10n.sellerTitleEnLabel),
                ),
                TextField(
                  key: const Key('suggest_name_ur_field'),
                  controller: nameUrCtrl,
                  decoration:
                      InputDecoration(labelText: l10n.sellerTitleUrLabel),
                ),
                DropdownButtonFormField<String>(
                  initialValue: unitType,
                  decoration:
                      InputDecoration(labelText: l10n.sellerUnitTypeLabel),
                  items: kUnitTypes
                      .map((u) => DropdownMenuItem(value: u, child: Text(u)))
                      .toList(),
                  onChanged: (v) {
                    if (v != null) setDialogState(() => unitType = v);
                  },
                ),
                TextField(
                  controller: notesCtrl,
                  decoration: InputDecoration(labelText: l10n.sellerNoteLabel),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('suggest_submit_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.commonSave),
            ),
          ],
        ),
      ),
    );

    if (confirmed != true || !mounted) return;
    final trimmedNameEn = nameEnCtrl.text.trim();
    final trimmedNameUr = nameUrCtrl.text.trim().isNotEmpty
        ? nameUrCtrl.text.trim()
        : trimmedNameEn;
    await sellerState.submitGlobalProductSuggestion(
      suggestedMarketplaceCategoryId: mcatCtrl.text.trim(),
      suggestedNameEn: trimmedNameEn,
      suggestedNameUr: trimmedNameUr,
      suggestedUnitType: unitType,
      notes: notesCtrl.text.trim(),
    );
  }

  String _friendlyStockSummary(SellerListing listing, AppLocalizations l10n) {
    if (listing.isNumerical && listing.stockQty != null) {
      return l10n.stockLeftLabel(
        formatQty(listing.stockQty!),
        listing.unitDisplay,
      );
    }
    return listing.sellerIsAvailable
        ? l10n.inStockBadge
        : l10n.outOfStockStatusBadge;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.watch<SellerState>();
    final lang = Localizations.localeOf(context).languageCode;

    if (sellerState.isLoadingCatalogue &&
        sellerState.categories.isEmpty &&
        sellerState.listings.isEmpty) {
      return SkeletonList(
        itemBuilder: (_, _) => const ListingRowSkeleton(),
      );
    }

    return RefreshIndicator(
      onRefresh: sellerState.loadCatalogue,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                l10n.sellerCategoriesTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              TextButton.icon(
                key: const Key('add_category_btn'),
                onPressed: () => _showCategoryDialog(),
                icon: const Icon(Icons.add),
                label: Text(l10n.sellerAddCategory),
              ),
            ],
          ),
          Wrap(
            spacing: 8,
            runSpacing: 4,
            children: sellerState.categories
                .map(
                  (cat) => InputChip(
                    label: Text(cat.localizedName(lang)),
                    onPressed: () => _showCategoryDialog(cat),
                    onDeleted: () => sellerState.deleteCategory(cat.id),
                  ),
                )
                .toList(),
          ),
          const Divider(height: 24),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                l10n.sellerGlobalProductsTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              TextButton(
                key: const Key('suggest_global_btn'),
                onPressed: _showSuggestGlobalDialog,
                child: Text(l10n.sellerSuggestGlobalProduct),
              ),
            ],
          ),
          Row(
            children: [
              Expanded(
                child: TextField(
                  key: const Key('global_product_search_field'),
                  controller: _globalSearchCtrl,
                  decoration: InputDecoration(
                    hintText: l10n.sellerSearchGlobalProducts,
                    isDense: true,
                  ),
                ),
              ),
              IconButton(
                key: const Key('global_product_search_btn'),
                icon: const Icon(Icons.search),
                onPressed: () => sellerState.searchGlobalProducts(
                  query: _globalSearchCtrl.text.trim(),
                ),
              ),
            ],
          ),
          for (final gp in sellerState.globalProducts)
            ListTile(
              dense: true,
              leading: ProduceImage(
                size: 44,
                titleEn: gp.canonicalNameEn,
                titleUr: gp.canonicalNameUr,
                imageUrl: gp.referenceImagePath,
              ),
              title: Text(gp.localizedName(lang)),
              subtitle: Text('${gp.defaultUnitType} • v${gp.currentVersion}'),
              trailing: OutlinedButton(
                key: Key('import_gp_${gp.id}'),
                onPressed: sellerState.categories.isEmpty
                    ? null
                    : () => _showListingDialog(fromGlobal: gp),
                child: Text(l10n.sellerImportProduct),
              ),
            ),
          const Divider(height: 24),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                l10n.sellerListingsTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              FilledButton.icon(
                key: const Key('add_listing_btn'),
                onPressed: sellerState.categories.isEmpty
                    ? null
                    : () => _showListingDialog(),
                icon: const Icon(Icons.add),
                label: Text(l10n.sellerAddListing),
              ),
            ],
          ),
          const SizedBox(height: 8),
          for (final listing in sellerState.listings)
            Card(
              key: Key('seller_listing_${listing.id}'),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        ProduceImage(
                          size: 52,
                          titleEn: listing.titleEn,
                          titleUr: listing.titleUr,
                          imageUrl: listing.imagePath,
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                listing.localizedTitle(lang),
                                style: Theme.of(context).textTheme.titleSmall,
                              ),
                              const SizedBox(height: 2),
                              Text(
                                '${formatPkr(listing.pricePkr)} / ${listing.unitDisplay} • ${_friendlyStockSummary(listing, l10n)}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                            ],
                          ),
                        ),
                        IconButton(
                          key: Key('edit_listing_${listing.id}'),
                          icon: const Icon(Icons.edit_outlined),
                          onPressed: () => _showListingDialog(existing: listing),
                        ),
                        IconButton(
                          key: Key('delete_listing_${listing.id}'),
                          icon: const Icon(Icons.delete_outline),
                          onPressed: () =>
                              sellerState.deleteListing(listing.id),
                        ),
                      ],
                    ),
                    if (listing.isToggle)
                      SwitchListTile(
                        dense: true,
                        contentPadding: EdgeInsets.zero,
                        title: Text(l10n.sellerAvailableToggle),
                        value: listing.sellerIsAvailable,
                        onChanged: (v) => sellerState.updateListing(
                          listing.id,
                          sellerIsAvailable: v,
                        ),
                      ),
                    if (listing.hasNewerGlobalVersion)
                      TextButton.icon(
                        key: Key('ack_global_${listing.id}'),
                        onPressed: () =>
                            sellerState.acknowledgeGlobalVersion(listing.id),
                        icon: const Icon(Icons.sync),
                        label: Text(l10n.sellerAcknowledgeUpdate),
                      ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}
