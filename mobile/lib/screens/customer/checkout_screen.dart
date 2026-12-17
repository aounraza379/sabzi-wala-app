import 'dart:math';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/json_helpers.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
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

bool _isValidPkPhone(String raw) {
  final cleaned = raw.trim().replaceAll(RegExp(r'[\s\-()]+'), '');
  return RegExp(r'^(\+923|923|00923|03)[0-9]{9}$').hasMatch(cleaned);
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

  Future<void> _showAddAddressDialog(
    BuildContext context,
    CustomerState customerState,
    AppLocalizations l10n,
  ) async {
    final labelCtrl = TextEditingController(text: 'Home');
    final streetCtrl = TextEditingController();
    final landmarkCtrl = TextEditingController();
    final dialogKey = GlobalKey<FormState>();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.addAddressButton),
        content: Form(
          key: dialogKey,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  key: const Key('address_label_field'),
                  controller: labelCtrl,
                  decoration: InputDecoration(labelText: l10n.addressLabelField),
                  validator: (v) =>
                      (v == null || v.trim().isEmpty) ? l10n.addressLabelField : null,
                ),
                const SizedBox(height: 8),
                TextFormField(
                  key: const Key('address_street_field'),
                  controller: streetCtrl,
                  decoration: InputDecoration(labelText: l10n.streetAddressField),
                  validator: (v) =>
                      (v == null || v.trim().isEmpty) ? l10n.streetAddressField : null,
                ),
                const SizedBox(height: 8),
                TextFormField(
                  key: const Key('address_landmark_field'),
                  controller: landmarkCtrl,
                  decoration: InputDecoration(labelText: l10n.landmarkField),
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.cancelButton),
          ),
          FilledButton(
            key: const Key('save_address_button'),
            onPressed: () {
              if (dialogKey.currentState?.validate() ?? false) {
                Navigator.of(ctx).pop(true);
              }
            },
            child: Text(l10n.saveAddressButton),
          ),
        ],
      ),
    );

    if (confirmed == true && mounted) {
      final cityId = customerState.selectedCity?.id ?? '';
      final areaId = customerState.selectedArea?.id ??
          (customerState.areas.isNotEmpty ? customerState.areas.first.id : '');
      await customerState.createAddress(
        cityId: cityId,
        areaId: areaId,
        label: labelCtrl.text.trim(),
        streetAddress: streetCtrl.text.trim(),
        landmark: landmarkCtrl.text.trim().isEmpty
            ? null
            : landmarkCtrl.text.trim(),
        lat: customerState.lat,
        lng: customerState.lng,
        isDefault: customerState.addresses.isEmpty,
      );
    }

    labelCtrl.dispose();
    streetCtrl.dispose();
    landmarkCtrl.dispose();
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
    final cart = customerState.serverCart;
    final fulfilment = cart?.fulfilmentType ?? customerState.fulfilmentType;

    return Scaffold(
      appBar: AppBar(title: Text(l10n.checkoutTitle)),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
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
                    onPressed: () =>
                        _showAddAddressDialog(context, customerState, l10n),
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
              decoration: InputDecoration(
                labelText: l10n.contactPhoneLabel,
                hintText: l10n.phoneHint,
              ),
              validator: (v) {
                if (v == null || !_isValidPkPhone(v)) {
                  return l10n.invalidPhoneError;
                }
                return null;
              },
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
            ],
            const SizedBox(height: 20),

            FilledButton(
              key: const Key('place_order_button'),
              onPressed: customerState.isSubmittingOrder ? null : _submitOrder,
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
