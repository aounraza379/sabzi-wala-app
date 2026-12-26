import 'dart:math';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/validators.dart';
import '../../l10n/app_localizations.dart';
import '../../models/address.dart';
import '../../models/discovery.dart';
import '../../models/json_helpers.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
import '../../widgets/brand_background.dart';
import 'order_detail_screen.dart';

String _generateUuidV4() {
  final rng = Random.secure();
  final bytes = List<int>.generate(16, (_) => rng.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  String hex(int b) => b.toRadixString(16).padLeft(2, '0');
  final h = bytes.map(hex).join();
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
}

/// Shared Add / Edit Address dialog used by both CheckoutScreen and ProfileScreen.
/// Loads cities & areas if needed, auto-fills lat/lng from the selected Area centroid,
/// and surfaces SnackBar feedback on success or error.
Future<void> showAddressFormDialog(
  BuildContext context, {
  required CustomerState customerState,
  SavedAddress? existing,
}) async {
  final l10n = AppLocalizations.of(context);
  final appState = context.read<AppState>();
  final lang = Localizations.localeOf(context).languageCode;

  if (customerState.cities.isEmpty) {
    await customerState.initDiscovery();
  }
  if (!context.mounted) return;

  final List<City> cities = List<City>.from(customerState.cities);
  String? selectedCityId = existing?.cityId ??
      customerState.selectedCity?.id ??
      (cities.isNotEmpty ? cities.first.id : null);
  if (selectedCityId != null && !cities.any((c) => c.id == selectedCityId)) {
    selectedCityId = cities.isNotEmpty ? cities.first.id : null;
  }

  List<Area> dialogAreas = [];
  if (selectedCityId != null &&
      selectedCityId == customerState.selectedCity?.id &&
      customerState.areas.isNotEmpty) {
    dialogAreas = List<Area>.from(customerState.areas);
  } else if (selectedCityId != null) {
    try {
      dialogAreas = await appState.apiClient.getCityAreas(selectedCityId);
    } catch (_) {
      dialogAreas = List<Area>.from(customerState.areas);
    }
  }
  if (!context.mounted) return;

  String? selectedAreaId = existing?.areaId ??
      customerState.selectedArea?.id ??
      (dialogAreas.isNotEmpty ? dialogAreas.first.id : null);
  if (selectedAreaId != null && !dialogAreas.any((a) => a.id == selectedAreaId)) {
    selectedAreaId = dialogAreas.isNotEmpty ? dialogAreas.first.id : null;
  }

  final formResult = await showDialog<_AddressFormResult>(
    context: context,
    builder: (ctx) => _AddressFormDialog(
      cities: cities,
      initialAreas: dialogAreas,
      initialCityId: selectedCityId,
      initialAreaId: selectedAreaId,
      existing: existing,
      lang: lang,
      loadAreas: (cityId) => appState.apiClient.getCityAreas(cityId),
    ),
  );

  if (formResult != null && context.mounted) {
    final cityId = formResult.cityId ?? customerState.selectedCity?.id ?? '';
    final areaId = formResult.areaId ??
        customerState.selectedArea?.id ??
        (formResult.areas.isNotEmpty ? formResult.areas.first.id : '');

    final selectedAreaObj =
        formResult.areas.where((a) => a.id == areaId).toList();
    final selectedCityObj = cities.where((c) => c.id == cityId).toList();
    final lat = selectedAreaObj.isNotEmpty
        ? selectedAreaObj.first.centroidLat
        : (selectedCityObj.isNotEmpty
            ? selectedCityObj.first.centerLat
            : customerState.lat);
    final lng = selectedAreaObj.isNotEmpty
        ? selectedAreaObj.first.centroidLng
        : (selectedCityObj.isNotEmpty
            ? selectedCityObj.first.centerLng
            : customerState.lng);

    final SavedAddress? result;
    if (existing == null) {
      result = await customerState.createAddress(
        cityId: cityId,
        areaId: areaId,
        label: formResult.label,
        streetAddress: formResult.streetAddress,
        landmark: formResult.landmark.isEmpty ? null : formResult.landmark,
        lat: lat,
        lng: lng,
        isDefault: customerState.addresses.isEmpty,
      );
    } else {
      result = await customerState.updateAddress(
        existing.id,
        cityId: cityId.isNotEmpty ? cityId : null,
        areaId: areaId.isNotEmpty ? areaId : null,
        label: formResult.label,
        streetAddress: formResult.streetAddress,
        landmark: formResult.landmark,
        lat: lat,
        lng: lng,
      );
    }

    if (context.mounted) {
      if (result != null) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.addressSavedSuccess)),
        );
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              customerState.errorMessage ?? l10n.unexpectedError,
            ),
          ),
        );
      }
    }
  }
}

class _AddressFormResult {
  const _AddressFormResult({
    required this.cityId,
    required this.areaId,
    required this.areas,
    required this.label,
    required this.streetAddress,
    required this.landmark,
  });

  final String? cityId;
  final String? areaId;
  final List<Area> areas;
  final String label;
  final String streetAddress;
  final String landmark;
}

class _AddressFormDialog extends StatefulWidget {
  const _AddressFormDialog({
    required this.cities,
    required this.initialAreas,
    required this.initialCityId,
    required this.initialAreaId,
    required this.existing,
    required this.lang,
    required this.loadAreas,
  });

  final List<City> cities;
  final List<Area> initialAreas;
  final String? initialCityId;
  final String? initialAreaId;
  final SavedAddress? existing;
  final String lang;
  final Future<List<Area>> Function(String cityId) loadAreas;

  @override
  State<_AddressFormDialog> createState() => _AddressFormDialogState();
}

class _AddressFormDialogState extends State<_AddressFormDialog> {
  final _dialogKey = GlobalKey<FormState>();
  late final TextEditingController _labelCtrl;
  late final TextEditingController _streetCtrl;
  late final TextEditingController _landmarkCtrl;
  late List<Area> _dialogAreas;
  String? _selectedCityId;
  String? _selectedAreaId;
  bool _isLoadingAreas = false;

  @override
  void initState() {
    super.initState();
    _labelCtrl = TextEditingController(text: widget.existing?.label ?? 'Home');
    _streetCtrl = TextEditingController(text: widget.existing?.streetAddress ?? '');
    _landmarkCtrl = TextEditingController(text: widget.existing?.landmark ?? '');
    _dialogAreas = List<Area>.from(widget.initialAreas);
    _selectedCityId = widget.initialCityId;
    _selectedAreaId = widget.initialAreaId;
  }

  @override
  void dispose() {
    _labelCtrl.dispose();
    _streetCtrl.dispose();
    _landmarkCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return AlertDialog(
      title: Text(
        widget.existing == null
            ? l10n.addAddressButton
            : l10n.editAddressButton,
      ),
      content: Form(
        key: _dialogKey,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (widget.cities.isNotEmpty) ...[
                DropdownButtonFormField<String>(
                  key: const Key('address_city_dropdown'),
                  isExpanded: true,
                  initialValue: _selectedCityId,
                  decoration: InputDecoration(labelText: l10n.cityLabel),
                  items: widget.cities
                      .map(
                        (c) => DropdownMenuItem<String>(
                          value: c.id,
                          child: Text(
                            c.localizedName(widget.lang),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: (cityId) async {
                    if (cityId == null || cityId == _selectedCityId) return;
                    setState(() {
                      _selectedCityId = cityId;
                      _selectedAreaId = null;
                      _dialogAreas = [];
                      _isLoadingAreas = true;
                    });
                    try {
                      final loaded = await widget.loadAreas(cityId);
                      if (!mounted) return;
                      setState(() {
                        _dialogAreas = loaded;
                        _selectedAreaId =
                            loaded.isNotEmpty ? loaded.first.id : null;
                        _isLoadingAreas = false;
                      });
                    } catch (_) {
                      if (!mounted) return;
                      setState(() => _isLoadingAreas = false);
                    }
                  },
                  validator: (v) =>
                      v == null ? l10n.commonFieldRequired : null,
                ),
                const SizedBox(height: 8),
              ],
              if (_isLoadingAreas)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 8),
                  child: LinearProgressIndicator(),
                )
              else if (_dialogAreas.isNotEmpty) ...[
                DropdownButtonFormField<String>(
                  key: const Key('address_area_dropdown'),
                  isExpanded: true,
                  initialValue: _selectedAreaId,
                  decoration: InputDecoration(labelText: l10n.areaLabel),
                  items: _dialogAreas
                      .map(
                        (a) => DropdownMenuItem<String>(
                          value: a.id,
                          child: Text(
                            a.localizedName(widget.lang),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: (areaId) =>
                      setState(() => _selectedAreaId = areaId),
                  validator: (v) =>
                      v == null ? l10n.commonFieldRequired : null,
                ),
                const SizedBox(height: 8),
              ],
              TextFormField(
                key: const Key('address_label_field'),
                controller: _labelCtrl,
                decoration: InputDecoration(labelText: l10n.addressLabelField),
                validator: (v) => (v == null || v.trim().isEmpty)
                    ? l10n.addressLabelField
                    : null,
              ),
              const SizedBox(height: 8),
              TextFormField(
                key: const Key('address_street_field'),
                controller: _streetCtrl,
                decoration: InputDecoration(labelText: l10n.streetAddressField),
                validator: (v) => (v == null || v.trim().isEmpty)
                    ? l10n.streetAddressField
                    : null,
              ),
              const SizedBox(height: 8),
              TextFormField(
                key: const Key('address_landmark_field'),
                controller: _landmarkCtrl,
                decoration: InputDecoration(
                  labelText: l10n.landmarkField,
                  hintText: l10n.landmarkHint,
                ),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(null),
          child: Text(l10n.cancelButton),
        ),
        FilledButton(
          key: const Key('save_address_button'),
          onPressed: () {
            if (_dialogKey.currentState?.validate() ?? false) {
              Navigator.of(context).pop(
                _AddressFormResult(
                  cityId: _selectedCityId,
                  areaId: _selectedAreaId,
                  areas: _dialogAreas,
                  label: _labelCtrl.text.trim(),
                  streetAddress: _streetCtrl.text.trim(),
                  landmark: _landmarkCtrl.text.trim(),
                ),
              );
            }
          },
          child: Text(l10n.saveAddressButton),
        ),
      ],
    );
  }
}

/// Shared confirmation & deletion flow for a saved address.
Future<void> confirmDeleteAddress(
  BuildContext context, {
  required CustomerState customerState,
  required SavedAddress address,
}) async {
  final l10n = AppLocalizations.of(context);
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(l10n.deleteAddressConfirmTitle),
      content: Text(l10n.deleteAddressConfirmBody),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(ctx).pop(false),
          child: Text(l10n.cancelButton),
        ),
        FilledButton(
          key: const Key('confirm_delete_address_btn'),
          onPressed: () => Navigator.of(ctx).pop(true),
          child: Text(l10n.deleteAddressButton),
        ),
      ],
    ),
  );

  if (confirmed == true && context.mounted) {
    final ok = await customerState.deleteAddress(address.id);
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            ok
                ? l10n.addressDeletedSuccess
                : (customerState.errorMessage ?? l10n.unexpectedError),
          ),
        ),
      );
    }
  }
}

class CheckoutScreen extends StatefulWidget {
  const CheckoutScreen({super.key});

  @override
  State<CheckoutScreen> createState() => _CheckoutScreenState();
}

class _CheckoutScreenState extends State<CheckoutScreen> {
  final _formKey = GlobalKey<FormState>();
  final _phoneController = TextEditingController();
  String _unavailablePref = 'ASK_ME_FIRST';
  late String _idempotencyKey;

  @override
  void initState() {
    super.initState();
    _idempotencyKey = _generateUuidV4();
    final authMe = context.read<AppState>().authMe;
    if (authMe?.contactPhone != null && authMe!.contactPhone!.isNotEmpty) {
      _phoneController.text = authMe.contactPhone!;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<CustomerState>().loadAddresses();
    });
  }

  @override
  void dispose() {
    _phoneController.dispose();
    super.dispose();
  }

  Future<void> _submitOrder() async {
    final l10n = AppLocalizations.of(context);
    final customerState = context.read<CustomerState>();
    if (!(_formKey.currentState?.validate() ?? false)) return;

    final cart = customerState.serverCart;
    final fulfilment = cart?.fulfilmentType ?? customerState.fulfilmentType;
    if (fulfilment == 'DELIVERY' && customerState.selectedAddressId == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.selectAddressError)),
      );
      return;
    }

    final formattedTotal =
        formatPkr(cart?.estimatedTotalPkr ?? 0.0);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('cod_confirm_dialog'),
        title: Text(l10n.codConfirmDialogTitle),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                l10n.codConfirmTotalEn(formattedTotal),
                style: Theme.of(ctx).textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
              ),
              const SizedBox(height: 6),
              Text(
                l10n.codConfirmPolicyEn,
                style: Theme.of(ctx).textTheme.bodySmall,
              ),
              const Divider(height: 20),
              Directionality(
                textDirection: TextDirection.rtl,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      l10n.codConfirmTotalUr(formattedTotal),
                      style: Theme.of(ctx).textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      l10n.codConfirmPolicyUr,
                      style: Theme.of(ctx).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            key: const Key('cod_confirm_cancel_button'),
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.cancelButton),
          ),
          FilledButton(
            key: const Key('cod_confirm_submit_button'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.codConfirmButton),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    final order = await customerState.placeOrder(
      contactPhone: _phoneController.text.trim(),
      unavailablePref: _unavailablePref,
      deliveryAddressId: customerState.selectedAddressId,
      idempotencyKey: _idempotencyKey,
    );

    if (!mounted) return;
    if (order != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.orderPlacedSuccess)),
      );
      Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(
          builder: (_) => OrderDetailScreen(orderId: order.id),
        ),
      );
    } else if (customerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(customerState.errorMessage!)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final customerState = context.watch<CustomerState>();
    final codTrust =
        context.watch<AppState>().authMe?.codTrust ?? const CodTrustSummary();
    final cart = customerState.serverCart;
    final fulfilment = cart?.fulfilmentType ?? customerState.fulfilmentType;
    final isPickupOnlyDeliveryBlocked =
        codTrust.tier == 'PICKUP_ONLY' && fulfilment == 'DELIVERY';
    final isCodCapExceeded =
        cart != null && cart.estimatedTotalPkr > codTrust.maxCodPkr;

    return Scaffold(
      appBar: AppBar(title: Text(l10n.checkoutTitle)),
      body: BrandBackground(
        subtle: true,
        child: Form(
          key: _formKey,
          child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (isPickupOnlyDeliveryBlocked) ...[
              Card(
                key: const Key('cod_pickup_only_banner'),
                color: Theme.of(context).colorScheme.errorContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(
                            Icons.storefront_outlined,
                            color: Theme.of(context)
                                .colorScheme
                                .onErrorContainer,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              l10n.codPickupOnlyTitle,
                              style: Theme.of(context)
                                  .textTheme
                                  .titleSmall
                                  ?.copyWith(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onErrorContainer,
                                    fontWeight: FontWeight.bold,
                                  ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        l10n.codPickupOnlyBody(codTrust.verifiedRefusals30d),
                        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                              color: Theme.of(context)
                                  .colorScheme
                                  .onErrorContainer,
                            ),
                      ),
                      const SizedBox(height: 10),
                      FilledButton.tonalIcon(
                        key: const Key('switch_to_pickup_button'),
                        onPressed: () => customerState.switchCheckoutToPickup(),
                        icon: const Icon(Icons.swap_horiz),
                        label: Text(l10n.switchToPickupButton),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
            ],
            if (isCodCapExceeded) ...[
              Card(
                key: const Key('cod_cap_exceeded_banner'),
                color: Theme.of(context).colorScheme.tertiaryContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(
                        Icons.warning_amber_rounded,
                        color: Theme.of(context)
                            .colorScheme
                            .onTertiaryContainer,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              l10n.codCapExceededTitle,
                              style: Theme.of(context)
                                  .textTheme
                                  .titleSmall
                                  ?.copyWith(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onTertiaryContainer,
                                    fontWeight: FontWeight.bold,
                                  ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              l10n.codCapExceededBody(
                                formatPkr(codTrust.maxCodPkr),
                                formatPkr(cart.estimatedTotalPkr),
                              ),
                              style: Theme.of(context)
                                  .textTheme
                                  .bodyMedium
                                  ?.copyWith(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onTertiaryContainer,
                                  ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
            ],
            if (fulfilment == 'DELIVERY') ...[
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(
                    l10n.deliveryAddressTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  TextButton.icon(
                    key: const Key('add_address_button'),
                    onPressed: () => showAddressFormDialog(
                      context,
                      customerState: customerState,
                    ),
                    icon: const Icon(Icons.add),
                    label: Text(l10n.addAddressButton),
                  ),
                ],
              ),
              if (customerState.addresses.isEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Text(l10n.selectAddressError),
                )
              else
                RadioGroup<String>(
                  groupValue: customerState.selectedAddressId,
                  onChanged: (v) {
                    if (v != null) customerState.selectAddress(v);
                  },
                  child: Column(
                    children: customerState.addresses
                        .map(
                          (addr) => RadioListTile<String>(
                            key: Key('address_radio_${addr.id}'),
                            value: addr.id,
                            title: Text(addr.label),
                            subtitle: Text(addr.streetAddress),
                            secondary: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                IconButton(
                                  key: Key('edit_address_${addr.id}'),
                                  tooltip: l10n.editAddressButton,
                                  icon: const Icon(Icons.edit_outlined, size: 20),
                                  onPressed: () => showAddressFormDialog(
                                    context,
                                    customerState: customerState,
                                    existing: addr,
                                  ),
                                ),
                                IconButton(
                                  key: Key('delete_address_${addr.id}'),
                                  tooltip: l10n.deleteAddressButton,
                                  icon: const Icon(Icons.delete_outline, size: 20),
                                  onPressed: () => confirmDeleteAddress(
                                    context,
                                    customerState: customerState,
                                    address: addr,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        )
                        .toList(),
                  ),
                ),
              const Divider(),
            ],

            TextFormField(
              key: const Key('checkout_phone_field'),
              controller: _phoneController,
              keyboardType: TextInputType.phone,
              inputFormatters: pkPhoneInputFormatters,
              decoration: InputDecoration(
                labelText: l10n.contactPhoneLabel,
                hintText: l10n.phoneHint,
              ),
              validator: (v) =>
                  validatePkPhone(v, errorMessage: l10n.invalidPhoneError),
            ),
            const SizedBox(height: 16),

            Text(
              l10n.unavailablePrefTitle,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            RadioGroup<String>(
              groupValue: _unavailablePref,
              onChanged: (v) {
                if (v != null) setState(() => _unavailablePref = v);
              },
              child: Column(
                children: [
                  RadioListTile<String>(
                    key: const Key('pref_ask_me_first'),
                    value: 'ASK_ME_FIRST',
                    title: Text(l10n.prefAskMeFirst),
                  ),
                  RadioListTile<String>(
                    key: const Key('pref_remove_rest'),
                    value: 'REMOVE_AND_DELIVER_REST',
                    title: Text(l10n.prefRemoveRest),
                  ),
                  RadioListTile<String>(
                    key: const Key('pref_cancel_order'),
                    value: 'CANCEL_ENTIRE_ORDER',
                    title: Text(l10n.prefCancelOrder),
                  ),
                ],
              ),
            ),
            const Divider(),

            if (cart != null) ...[
              Text(
                l10n.codSummaryTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              _CheckoutRow(
                label: l10n.subtotalLabel,
                value: formatPkr(cart.itemsSubtotalPkr),
              ),
              if (cart.deliveryFeePkr != null)
                _CheckoutRow(
                  label: l10n.deliveryLabel,
                  value: formatPkr(cart.deliveryFeePkr!),
                ),
              _CheckoutRow(
                label: l10n.platformFeeLabel,
                value: formatPkr(cart.platformFeePkr),
              ),
              const Divider(),
              _CheckoutRow(
                label: l10n.estimatedTotalLabel,
                value: formatPkr(cart.estimatedTotalPkr),
                bold: true,
              ),
              const SizedBox(height: 8),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: Chip(
                  key: const Key('cod_limit_pill'),
                  avatar: const Icon(Icons.verified_user_outlined, size: 16),
                  label: Text(
                    l10n.codLimitPillLabel(formatPkr(codTrust.maxCodPkr)),
                  ),
                  visualDensity: VisualDensity.compact,
                ),
              ),
            ],
            const SizedBox(height: 20),

            FilledButton(
              key: const Key('place_order_button'),
              onPressed: (customerState.isSubmittingOrder ||
                      isPickupOnlyDeliveryBlocked)
                  ? null
                  : _submitOrder,
              child: customerState.isSubmittingOrder
                  ? const SizedBox(
                      height: 18,
                      width: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : Text(l10n.placeOrderButton),
            ),
          ],
        ),
      ),
      ),
    );
  }
}

class _CheckoutRow extends StatelessWidget {
  const _CheckoutRow({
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
