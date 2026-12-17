import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../models/discovery.dart';
import '../state/app_state.dart';
import '../state/seller_state.dart';

class PickedDocBytes {
  const PickedDocBytes({
    required this.bytes,
    required this.mimeType,
  });

  final List<int> bytes;
  final String mimeType;
}

typedef SellerDocPicker = Future<PickedDocBytes?> Function(String docType);

const List<String> kVerificationDocTypes = [
  'CNIC_FRONT',
  'CNIC_BACK',
  'SHOPFRONT_PHOTO',
  'UTILITY_BILL',
  'OTHER',
];

Future<PickedDocBytes?> _defaultDocPicker(String docType) async {
  // Lightweight fallback bytes when no platform file picker is injected.
  return PickedDocBytes(
    bytes: utf8.encode('sabziwala-doc-$docType'),
    mimeType: 'image/jpeg',
  );
}

/// Seller onboarding form (`SellerStatus.none`) with signed-URL document upload
/// and automatic `auth/me` refresh on submission.
class SellerOnboardingScreen extends StatefulWidget {
  const SellerOnboardingScreen({
    super.key,
    this.docPicker,
  });

  final SellerDocPicker? docPicker;

  @override
  State<SellerOnboardingScreen> createState() => _SellerOnboardingScreenState();
}

class _SellerOnboardingScreenState extends State<SellerOnboardingScreen> {
  final _formKey = GlobalKey<FormState>();
  final _shopNameEnCtrl = TextEditingController();
  final _shopNameUrCtrl = TextEditingController();
  final _ownerNameCtrl = TextEditingController();
  final _contactPhoneCtrl = TextEditingController();
  final _shopAddressCtrl = TextEditingController();
  final _latCtrl = TextEditingController(text: '31.4504');
  final _lngCtrl = TextEditingController(text: '73.1350');
  final _maxRadiusCtrl = TextEditingController(text: '5');
  final _deliveryFeeCtrl = TextEditingController(text: '50');
  final _minOrderCtrl = TextEditingController();
  final _reasonCtrl = TextEditingController();

  String? _selectedCityId;
  String? _selectedAreaId;
  bool _pickupEnabled = true;
  bool _deliveryEnabled = true;
  String _selectedDocType = 'CNIC_FRONT';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<SellerState>().loadCities();
    });
  }

  @override
  void dispose() {
    _shopNameEnCtrl.dispose();
    _shopNameUrCtrl.dispose();
    _ownerNameCtrl.dispose();
    _contactPhoneCtrl.dispose();
    _shopAddressCtrl.dispose();
    _latCtrl.dispose();
    _lngCtrl.dispose();
    _maxRadiusCtrl.dispose();
    _deliveryFeeCtrl.dispose();
    _minOrderCtrl.dispose();
    _reasonCtrl.dispose();
    super.dispose();
  }

  Future<void> _handleUploadDoc() async {
    final picker = widget.docPicker ?? _defaultDocPicker;
    final picked = await picker(_selectedDocType);
    if (picked == null || !mounted) return;
    await context.read<SellerState>().uploadVerificationDoc(
          docType: _selectedDocType,
          mimeType: picked.mimeType,
          bytes: picked.bytes,
        );
  }

  Future<void> _handleSubmit() async {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.read<SellerState>();
    final appState = context.read<AppState>();

    if (!_formKey.currentState!.validate()) {
      return;
    }
    if (_selectedCityId == null || _selectedAreaId == null) {
      return;
    }
    if (sellerState.uploadedDocs.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sellerNeedAtLeastOneDoc)),
      );
      return;
    }

    final ok = await sellerState.submitOnboarding(
      cityId: _selectedCityId!,
      areaId: _selectedAreaId!,
      shopNameEn: _shopNameEnCtrl.text.trim(),
      shopNameUr: _shopNameUrCtrl.text.trim(),
      ownerFullName: _ownerNameCtrl.text.trim(),
      contactPhone: _contactPhoneCtrl.text.trim(),
      shopAddress: _shopAddressCtrl.text.trim(),
      lat: double.tryParse(_latCtrl.text.trim()) ?? 31.4504,
      lng: double.tryParse(_lngCtrl.text.trim()) ?? 73.1350,
      pickupEnabled: _pickupEnabled,
      deliveryEnabled: _deliveryEnabled,
      maxDeliveryRadiusKm: double.tryParse(_maxRadiusCtrl.text.trim()),
      defaultDeliveryFeePkr:
          double.tryParse(_deliveryFeeCtrl.text.trim()) ?? 0.0,
      minOrderAmountPkr: double.tryParse(_minOrderCtrl.text.trim()),
      requestReason: _reasonCtrl.text.trim(),
    );

    if (!mounted) return;
    if (ok) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sellerOnboardingSubmitted)),
      );
      await appState.refreshProfile();
    } else if (sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.watch<SellerState>();
    final lang = Localizations.localeOf(context).languageCode;

    final List<City> cities = sellerState.cities;
    final List<Area> areas = sellerState.cityAreas;
    final effectiveCityId =
        cities.any((c) => c.id == _selectedCityId) ? _selectedCityId : null;
    final effectiveAreaId =
        areas.any((a) => a.id == _selectedAreaId) ? _selectedAreaId : null;

    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Form(
        key: _formKey,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              l10n.sellerOnboardingTitle,
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const SizedBox(height: 4),
            Text(l10n.sellerOnboardingSubtitle),
            const SizedBox(height: 16),
            DropdownButtonFormField<String>(
              key: const Key('onboarding_city_dropdown'),
              initialValue: effectiveCityId,
              decoration: InputDecoration(labelText: l10n.sellerCityLabel),
              items: cities
                  .map(
                    (c) => DropdownMenuItem<String>(
                      value: c.id,
                      child: Text(c.localizedName(lang)),
                    ),
                  )
                  .toList(),
              onChanged: (val) {
                setState(() {
                  _selectedCityId = val;
                  _selectedAreaId = null;
                });
                if (val != null) {
                  sellerState.loadCityAreas(val);
                }
              },
              validator: (v) => v == null ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const Key('onboarding_area_dropdown'),
              initialValue: effectiveAreaId,
              decoration: InputDecoration(labelText: l10n.sellerAreaLabel),
              items: areas
                  .map(
                    (a) => DropdownMenuItem<String>(
                      value: a.id,
                      child: Text(a.localizedName(lang)),
                    ),
                  )
                  .toList(),
              onChanged: (val) => setState(() => _selectedAreaId = val),
              validator: (v) => v == null ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_shop_name_en'),
              controller: _shopNameEnCtrl,
              decoration: InputDecoration(labelText: l10n.sellerShopNameEnLabel),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_shop_name_ur'),
              controller: _shopNameUrCtrl,
              decoration: InputDecoration(labelText: l10n.sellerShopNameUrLabel),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_owner_name'),
              controller: _ownerNameCtrl,
              decoration: InputDecoration(labelText: l10n.sellerOwnerNameLabel),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_contact_phone'),
              controller: _contactPhoneCtrl,
              decoration:
                  InputDecoration(labelText: l10n.sellerContactPhoneLabel),
              keyboardType: TextInputType.phone,
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_shop_address'),
              controller: _shopAddressCtrl,
              decoration:
                  InputDecoration(labelText: l10n.sellerShopAddressLabel),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? l10n.commonFieldRequired : null,
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextFormField(
                    key: const Key('onboarding_lat'),
                    controller: _latCtrl,
                    decoration: InputDecoration(labelText: l10n.sellerLatLabel),
                    keyboardType: TextInputType.number,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextFormField(
                    key: const Key('onboarding_lng'),
                    controller: _lngCtrl,
                    decoration: InputDecoration(labelText: l10n.sellerLngLabel),
                    keyboardType: TextInputType.number,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            SwitchListTile(
              key: const Key('onboarding_pickup_switch'),
              title: Text(l10n.sellerPickupEnabled),
              value: _pickupEnabled,
              onChanged: (v) => setState(() => _pickupEnabled = v),
            ),
            SwitchListTile(
              key: const Key('onboarding_delivery_switch'),
              title: Text(l10n.sellerDeliveryEnabled),
              value: _deliveryEnabled,
              onChanged: (v) => setState(() => _deliveryEnabled = v),
            ),
            Row(
              children: [
                Expanded(
                  child: TextFormField(
                    key: const Key('onboarding_max_radius'),
                    controller: _maxRadiusCtrl,
                    decoration:
                        InputDecoration(labelText: l10n.sellerMaxRadiusLabel),
                    keyboardType: TextInputType.number,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextFormField(
                    key: const Key('onboarding_delivery_fee'),
                    controller: _deliveryFeeCtrl,
                    decoration: InputDecoration(
                        labelText: l10n.sellerDefaultDeliveryFeeLabel),
                    keyboardType: TextInputType.number,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_min_order'),
              controller: _minOrderCtrl,
              decoration:
                  InputDecoration(labelText: l10n.sellerMinOrderAmountLabel),
              keyboardType: TextInputType.number,
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_request_reason'),
              controller: _reasonCtrl,
              decoration:
                  InputDecoration(labelText: l10n.sellerRequestReasonLabel),
            ),
            const SizedBox(height: 20),
            _VerificationDocsSection(
              selectedDocType: _selectedDocType,
              onDocTypeChanged: (v) {
                if (v != null) setState(() => _selectedDocType = v);
              },
              onUploadPressed: sellerState.isBusy ? null : _handleUploadDoc,
              sellerState: sellerState,
            ),
            const SizedBox(height: 20),
            FilledButton(
              key: const Key('onboarding_submit_btn'),
              onPressed: sellerState.isBusy ? null : _handleSubmit,
              child: sellerState.isBusy
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : Text(l10n.sellerSubmitOnboarding),
            ),
          ],
        ),
      ),
    );
  }
}

/// Screen shown for `SellerStatus.pendingVerification` allowing additional
/// verification documents to be uploaded and submitted.
class SellerAdditionalDocsScreen extends StatefulWidget {
  const SellerAdditionalDocsScreen({
    super.key,
    this.docPicker,
  });

  final SellerDocPicker? docPicker;

  @override
  State<SellerAdditionalDocsScreen> createState() =>
      _SellerAdditionalDocsScreenState();
}

class _SellerAdditionalDocsScreenState
    extends State<SellerAdditionalDocsScreen> {
  final _reasonCtrl = TextEditingController();
  String _selectedDocType = 'UTILITY_BILL';

  @override
  void dispose() {
    _reasonCtrl.dispose();
    super.dispose();
  }

  Future<void> _handleUploadDoc() async {
    final picker = widget.docPicker ?? _defaultDocPicker;
    final picked = await picker(_selectedDocType);
    if (picked == null || !mounted) return;
    await context.read<SellerState>().uploadVerificationDoc(
          docType: _selectedDocType,
          mimeType: picked.mimeType,
          bytes: picked.bytes,
        );
  }

  Future<void> _handleSubmit() async {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.read<SellerState>();
    final appState = context.read<AppState>();

    if (sellerState.uploadedDocs.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sellerNeedAtLeastOneDoc)),
      );
      return;
    }

    final ok = await sellerState.submitAdditionalDocs(
      requestReason: _reasonCtrl.text.trim(),
    );
    if (!mounted) return;
    if (ok) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sellerAdditionalDocsSubmitted)),
      );
      await appState.refreshProfile();
    } else if (sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.watch<SellerState>();

    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Icon(Icons.hourglass_top_outlined, size: 52),
          const SizedBox(height: 12),
          Text(
            l10n.sellerAdditionalDocsTitle,
            style: Theme.of(context).textTheme.titleLarge,
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 8),
          Text(
            l10n.sellerAdditionalDocsSubtitle,
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 20),
          TextField(
            key: const Key('additional_docs_reason'),
            controller: _reasonCtrl,
            decoration:
                InputDecoration(labelText: l10n.sellerRequestReasonLabel),
          ),
          const SizedBox(height: 16),
          _VerificationDocsSection(
            selectedDocType: _selectedDocType,
            onDocTypeChanged: (v) {
              if (v != null) setState(() => _selectedDocType = v);
            },
            onUploadPressed: sellerState.isBusy ? null : _handleUploadDoc,
            sellerState: sellerState,
          ),
          const SizedBox(height: 20),
          FilledButton(
            key: const Key('additional_docs_submit_btn'),
            onPressed: sellerState.isBusy ? null : _handleSubmit,
            child: Text(l10n.sellerSubmitAdditionalDocs),
          ),
        ],
      ),
    );
  }
}

class _VerificationDocsSection extends StatelessWidget {
  const _VerificationDocsSection({
    required this.selectedDocType,
    required this.onDocTypeChanged,
    required this.onUploadPressed,
    required this.sellerState,
  });

  final String selectedDocType;
  final ValueChanged<String?> onDocTypeChanged;
  final VoidCallback? onUploadPressed;
  final SellerState sellerState;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<String>(
                    key: const Key('doc_type_dropdown'),
                    initialValue: selectedDocType,
                    decoration:
                        InputDecoration(labelText: l10n.sellerDocTypeLabel),
                    items: kVerificationDocTypes
                        .map(
                          (dt) => DropdownMenuItem<String>(
                            value: dt,
                            child: Text(dt),
                          ),
                        )
                        .toList(),
                    onChanged: onDocTypeChanged,
                  ),
                ),
                const SizedBox(width: 8),
                OutlinedButton.icon(
                  key: const Key('upload_doc_btn'),
                  onPressed: onUploadPressed,
                  icon: const Icon(Icons.upload_file),
                  label: Text(l10n.sellerUploadDocument),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              l10n.sellerUploadedDocsCount(sellerState.uploadedDocs.length),
              style: Theme.of(context).textTheme.bodySmall,
            ),
            for (var i = 0; i < sellerState.uploadedDocs.length; i++)
              ListTile(
                dense: true,
                leading: const Icon(Icons.description_outlined),
                title: Text(sellerState.uploadedDocs[i].docType),
                subtitle: Text(sellerState.uploadedDocs[i].storagePath),
                trailing: IconButton(
                  icon: const Icon(Icons.delete_outline),
                  onPressed: () => sellerState.removeUploadedDoc(i),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
