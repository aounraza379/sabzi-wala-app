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
                  key: const Key('suggest_notes_field'),
                  controller: notesCtrl,
                  maxLines: 2,
                  decoration: const InputDecoration(
                    labelText:
                        'Notes (Optional) — e.g., local name, winter/summer item, or typical unit',
                  ),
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
    if (trimmedNameEn.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          backgroundColor: Colors.red.shade700,
          content: const Text('Please enter the product name in English.'),
        ),
      );
      return;
    }
    final trimmedNameUr = nameUrCtrl.text.trim().isNotEmpty
        ? nameUrCtrl.text.trim()
        : trimmedNameEn;
    final ok = await sellerState.submitGlobalProductSuggestion(
      suggestedNameEn: trimmedNameEn,
      suggestedNameUr: trimmedNameUr,
      suggestedUnitType: unitType,
      notes: notesCtrl.text.trim(),
    );
    if (!mounted) return;
    if (ok) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          backgroundColor: Colors.green.shade700,
          content: const Text('Suggestion submitted for Admin approval!'),
        ),
      );
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          backgroundColor: Colors.red.shade700,
          content: Text(
            sellerState.errorMessage ?? 'Could not submit suggestion.',
          ),
        ),
      );
    }
  }

  Future<void> _showQuickImportSheet() async {
    final sellerState = context.read<SellerState>();
    if (sellerState.categories.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Please add a shop category first before importing.'),
        ),
      );
      return;
    }

    final importedCount = await showModalBottomSheet<int>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => const _QuickImportVegetablesSheet(),
    );

    if (importedCount != null && importedCount > 0 && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          backgroundColor: Colors.green.shade700,
          content: Text(
            importedCount == 1
                ? 'Imported 1 vegetable!'
                : 'Imported $importedCount vegetables!',
          ),
        ),
      );
    }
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
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: FilledButton.tonalIcon(
              key: const Key('quick_import_veg_btn'),
              onPressed: sellerState.categories.isEmpty
                  ? null
                  : _showQuickImportSheet,
              icon: const Icon(Icons.bolt_outlined),
              label: const Text('Quick Import Vegetables'),
            ),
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

/// Top 15 Pakistani daily essential vegetables matched by canonical English
/// name or Roman Urdu alias.
const List<String> _kStarterPackEnglishNames = [
  'potato',
  'onion',
  'tomato',
  'garlic',
  'ginger',
  'green chili',
  'fresh coriander',
  'fresh mint',
  'cucumber',
  'spinach',
  'cauliflower',
  'cabbage',
  'okra',
  'carrot',
  'green peas',
];

const List<String> _kStarterPackAliases = [
  'aloo',
  'pyaz',
  'tamatar',
  'lehsan',
  'adrak',
  'sabz mirch',
  'hara dhania',
  'podina',
  'kheera',
  'palak',
  'phool gobhi',
  'band gobhi',
  'bhindi',
  'gajar',
  'matar',
];

bool _isStarterPackProduct(GlobalProduct gp) {
  final en = gp.canonicalNameEn.trim().toLowerCase();
  if (_kStarterPackEnglishNames.contains(en)) return true;
  final aliases = gp.romanUrduAliases.toLowerCase();
  for (final alias in _kStarterPackAliases) {
    if (aliases.contains(alias)) {
      return true;
    }
  }
  return false;
}

class _QuickImportVegetablesSheet extends StatefulWidget {
  const _QuickImportVegetablesSheet();

  @override
  State<_QuickImportVegetablesSheet> createState() =>
      _QuickImportVegetablesSheetState();
}

class _QuickImportVegetablesSheetState
    extends State<_QuickImportVegetablesSheet> {
  final _searchCtrl = TextEditingController();
  final Set<String> _selectedIds = <String>{};
  final Map<String, TextEditingController> _priceControllers = {};
  String? _selectedCategoryId;
  bool _loadingProducts = true;
  bool _importing = false;
  int _importedSoFar = 0;
  int _importTotal = 0;
  String? _validationError;

  @override
  void initState() {
    super.initState();
    final sellerState = context.read<SellerState>();
    if (sellerState.categories.isNotEmpty) {
      _selectedCategoryId = sellerState.categories.first.id;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted) return;
      await context.read<SellerState>().loadAllGlobalProducts();
      if (mounted) {
        setState(() => _loadingProducts = false);
      }
    });
  }

  @override
  void dispose() {
    _searchCtrl.dispose();
    for (final ctrl in _priceControllers.values) {
      ctrl.dispose();
    }
    super.dispose();
  }

  TextEditingController _controllerFor(String productId) {
    return _priceControllers.putIfAbsent(
      productId,
      () => TextEditingController(),
    );
  }

  void _selectStarterPack(
    List<GlobalProduct> allProducts,
    Set<String> alreadyListedIds,
  ) {
    setState(() {
      _validationError = null;
      for (final gp in allProducts) {
        if (alreadyListedIds.contains(gp.id)) continue;
        if (_isStarterPackProduct(gp)) {
          _selectedIds.add(gp.id);
          _controllerFor(gp.id);
        }
      }
    });
  }

  Future<void> _importSelected(List<GlobalProduct> allProducts) async {
    final sellerState = context.read<SellerState>();
    final categoryId = _selectedCategoryId ??
        (sellerState.categories.isNotEmpty
            ? sellerState.categories.first.id
            : null);
    if (categoryId == null || _selectedIds.isEmpty) return;

    final byId = {for (final gp in allProducts) gp.id: gp};
    final toImport = <(GlobalProduct, double)>[];

    for (final id in _selectedIds) {
      final gp = byId[id];
      if (gp == null) continue;
      final rawPrice = _priceControllers[id]?.text.trim() ?? '';
      final parsed = double.tryParse(rawPrice);
      if (parsed == null || parsed <= 0) {
        setState(() {
          _validationError =
              'Please enter a valid PKR price (> 0) for ${gp.canonicalNameEn}.';
        });
        return;
      }
      toImport.add((gp, parsed));
    }

    setState(() {
      _validationError = null;
      _importing = true;
      _importedSoFar = 0;
      _importTotal = toImport.length;
    });

    var successCount = 0;
    for (final (gp, price) in toImport) {
      final unit =
          kUnitTypes.contains(gp.defaultUnitType) ? gp.defaultUnitType : 'kg';
      final created = await sellerState.createListing(
        sellerCategoryId: categoryId,
        globalProductId: gp.id,
        marketplaceCategoryId: gp.marketplaceCategoryId,
        titleEn: gp.canonicalNameEn,
        titleUr: gp.canonicalNameUr.isNotEmpty
            ? gp.canonicalNameUr
            : gp.canonicalNameEn,
        pricePkr: price,
        unitType: unit,
        stockMode: 'TOGGLE',
        sellerIsAvailable: true,
      );
      if (created != null) {
        successCount++;
      }
      if (mounted) {
        setState(() => _importedSoFar++);
      }
    }

    if (!mounted) return;
    setState(() => _importing = false);
    Navigator.of(context).pop(successCount);
  }

  @override
  Widget build(BuildContext context) {
    final sellerState = context.watch<SellerState>();
    final lang = Localizations.localeOf(context).languageCode;
    final allProducts = sellerState.globalProducts;
    final alreadyListedIds = sellerState.listings
        .map((l) => l.globalProductId)
        .whereType<String>()
        .toSet();

    final q = _searchCtrl.text.trim().toLowerCase();
    final filtered = q.isEmpty
        ? allProducts
        : allProducts.where((gp) {
            return gp.canonicalNameEn.toLowerCase().contains(q) ||
                gp.canonicalNameUr.toLowerCase().contains(q) ||
                gp.romanUrduAliases.toLowerCase().contains(q);
          }).toList();

    return SizedBox(
      height: MediaQuery.of(context).size.height * 0.85,
      child: Padding(
        padding: EdgeInsets.only(
          left: 16,
          right: 16,
          top: 16,
          bottom: MediaQuery.of(context).viewInsets.bottom + 16,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  'Quick Import Vegetables',
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                IconButton(
                  icon: const Icon(Icons.close),
                  onPressed: _importing
                      ? null
                      : () => Navigator.of(context).pop(0),
                ),
              ],
            ),
            const SizedBox(height: 8),
            if (sellerState.categories.length > 1) ...[
              DropdownButtonFormField<String>(
                initialValue: _selectedCategoryId,
                decoration: const InputDecoration(
                  labelText: 'Shop Category',
                  isDense: true,
                ),
                items: sellerState.categories
                    .map(
                      (c) => DropdownMenuItem<String>(
                        value: c.id,
                        child: Text(c.localizedName(lang)),
                      ),
                    )
                    .toList(),
                onChanged: _importing
                    ? null
                    : (v) => setState(() => _selectedCategoryId = v),
              ),
              const SizedBox(height: 8),
            ],
            TextField(
              key: const Key('quick_import_search_field'),
              controller: _searchCtrl,
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search),
                hintText: 'Search English, Urdu, or Roman Urdu (e.g., aloo, bhindi)',
                isDense: true,
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: [
                FilledButton.tonalIcon(
                  key: const Key('starter_pack_btn'),
                  onPressed: (_loadingProducts || _importing)
                      ? null
                      : () => _selectStarterPack(allProducts, alreadyListedIds),
                  icon: const Icon(Icons.auto_awesome),
                  label: const Text('Starter Pack (Top 15 Daily Sabzis)'),
                ),
                if (_selectedIds.isNotEmpty)
                  TextButton(
                    onPressed: _importing
                        ? null
                        : () => setState(() {
                              _selectedIds.clear();
                              _validationError = null;
                            }),
                    child: const Text('Clear Selection'),
                  ),
              ],
            ),
            if (_validationError != null) ...[
              const SizedBox(height: 6),
              Text(
                _validationError!,
                key: const Key('quick_import_validation_error'),
                style: TextStyle(color: Colors.red.shade700),
              ),
            ],
            const SizedBox(height: 8),
            Expanded(
              child: _loadingProducts
                  ? const Center(child: CircularProgressIndicator())
                  : filtered.isEmpty
                      ? const Center(child: Text('No matching vegetables found.'))
                      : ListView.builder(
                          itemCount: filtered.length,
                          itemBuilder: (ctx, index) {
                            final gp = filtered[index];
                            final isListed = alreadyListedIds.contains(gp.id);
                            final isChecked = _selectedIds.contains(gp.id);

                            return Card(
                              margin: const EdgeInsets.symmetric(vertical: 4),
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 8,
                                  vertical: 6,
                                ),
                                child: Column(
                                  children: [
                                    CheckboxListTile(
                                      key: Key('quick_import_chk_${gp.id}'),
                                      dense: true,
                                      contentPadding: EdgeInsets.zero,
                                      value: isListed ? true : isChecked,
                                      onChanged: (isListed || _importing)
                                          ? null
                                          : (val) {
                                              setState(() {
                                                _validationError = null;
                                                if (val == true) {
                                                  _selectedIds.add(gp.id);
                                                  _controllerFor(gp.id);
                                                } else {
                                                  _selectedIds.remove(gp.id);
                                                }
                                              });
                                            },
                                      title: Text(
                                        '${gp.canonicalNameEn} • ${gp.canonicalNameUr}',
                                      ),
                                      subtitle: Text(
                                        isListed
                                            ? 'Already listed • ${gp.defaultUnitType}'
                                            : '${gp.defaultUnitType} • ${gp.romanUrduAliases}',
                                      ),
                                    ),
                                    if (isChecked && !isListed)
                                      Padding(
                                        padding: const EdgeInsets.only(
                                          left: 12,
                                          right: 12,
                                          bottom: 8,
                                        ),
                                        child: TextField(
                                          key: Key('quick_import_price_${gp.id}'),
                                          controller: _controllerFor(gp.id),
                                          enabled: !_importing,
                                          keyboardType:
                                              const TextInputType.numberWithOptions(
                                            decimal: true,
                                          ),
                                          decoration: InputDecoration(
                                            labelText:
                                                'Price (PKR) per ${gp.defaultUnitType}',
                                            isDense: true,
                                          ),
                                        ),
                                      ),
                                  ],
                                ),
                              ),
                            );
                          },
                        ),
            ),
            const SizedBox(height: 12),
            FilledButton(
              key: const Key('quick_import_submit_btn'),
              onPressed: (_importing || _selectedIds.isEmpty)
                  ? null
                  : () => _importSelected(allProducts),
              child: _importing
                  ? Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        ),
                        const SizedBox(width: 10),
                        Text('Importing $_importedSoFar/$_importTotal...'),
                      ],
                    )
                  : Text('Import Selected (${_selectedIds.length})'),
            ),
          ],
        ),
      ),
    );
  }
}
