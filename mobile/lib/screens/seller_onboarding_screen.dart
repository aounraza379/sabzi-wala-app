import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../core/validators.dart';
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
  'SHOPFRONT_PHOTO',
  'UTILITY_BILL',
  'CNIC_FRONT',
  'CNIC_BACK',
  'OTHER',
];

String friendlyDocTypeLabel(String docType, AppLocalizations l10n) {
  switch (docType) {
    case 'SHOPFRONT_PHOTO':
      return l10n.docTypeShopfront;
    case 'UTILITY_BILL':
      return l10n.docTypeUtilityBill;
    case 'CNIC_FRONT':
      return l10n.docTypeCnicFront;
    case 'CNIC_BACK':
      return l10n.docTypeCnicBack;
    case 'OTHER':
    default:
      return l10n.docTypeOther;
  }
}

String _mimeTypeFromFilename(String name) {
  final lower = name.toLowerCase();
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.webp')) return 'image/webp';
  return 'image/jpeg';
}

Future<PickedDocBytes?> _pickDocWithImagePicker(
  BuildContext context,
  String docType,
) async {
  final l10n = AppLocalizations.of(context);
  final source = await showModalBottomSheet<ImageSource>(
    context: context,
    builder: (ctx) => SafeArea(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ListTile(
            title: Text(
              l10n.choosePhotoSourceTitle,
              style: Theme.of(ctx).textTheme.titleMedium,
            ),
          ),
          ListTile(
            key: const Key('doc_picker_camera'),
            leading: const Icon(Icons.camera_alt_outlined),
            title: Text(l10n.takePhotoCamera),
            onTap: () => Navigator.of(ctx).pop(ImageSource.camera),
          ),
          ListTile(
            key: const Key('doc_picker_gallery'),
            leading: const Icon(Icons.photo_library_outlined),
            title: Text(l10n.chooseFromGallery),
            onTap: () => Navigator.of(ctx).pop(ImageSource.gallery),
          ),
        ],
      ),
    ),
  );
  if (source == null) return null;

  final picker = ImagePicker();
  final file = await picker.pickImage(source: source, imageQuality: 85);
  if (file == null) return null;
  final bytes = await file.readAsBytes();
  return PickedDocBytes(
    bytes: bytes,
    mimeType: _mimeTypeFromFilename(file.name),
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
  final _maxRadiusCtrl = TextEditingController(text: '5');
  final _deliveryFeeCtrl = TextEditingController(text: '50');
  final _minOrderCtrl = TextEditingController();
  final _reasonCtrl = TextEditingController();

  String? _selectedCityId;
  String? _selectedAreaId;
  bool _pickupEnabled = true;
  bool _deliveryEnabled = true;
  String _selectedDocType = 'SHOPFRONT_PHOTO';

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
    _maxRadiusCtrl.dispose();
    _deliveryFeeCtrl.dispose();
    _minOrderCtrl.dispose();
    _reasonCtrl.dispose();
    super.dispose();
  }

  Future<void> _handleUploadDoc() async {
    final PickedDocBytes? picked;
    if (widget.docPicker != null) {
      picked = await widget.docPicker!(_selectedDocType);
    } else {
      picked = await _pickDocWithImagePicker(context, _selectedDocType);
    }
    if (picked == null || !mounted) return;
    final sellerState = context.read<SellerState>();
    final doc = await sellerState.uploadVerificationDoc(
      docType: _selectedDocType,
      mimeType: picked.mimeType,
      bytes: picked.bytes,
    );
    if (!mounted) return;
    if (doc == null && sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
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

    final selectedAreaObj =
        sellerState.cityAreas.where((a) => a.id == _selectedAreaId).toList();
    final selectedCityObj =
        sellerState.cities.where((c) => c.id == _selectedCityId).toList();
    final lat = selectedAreaObj.isNotEmpty
        ? selectedAreaObj.first.centroidLat
        : (selectedCityObj.isNotEmpty
            ? selectedCityObj.first.centerLat
            : 31.4504);
    final lng = selectedAreaObj.isNotEmpty
        ? selectedAreaObj.first.centroidLng
        : (selectedCityObj.isNotEmpty
            ? selectedCityObj.first.centerLng
            : 73.1350);

    final ok = await sellerState.submitOnboarding(
      cityId: _selectedCityId!,
      areaId: _selectedAreaId!,
      shopNameEn: _shopNameEnCtrl.text.trim(),
      shopNameUr: _shopNameUrCtrl.text.trim(),
      ownerFullName: _ownerNameCtrl.text.trim(),
      contactPhone: _contactPhoneCtrl.text.trim(),
      shopAddress: _shopAddressCtrl.text.trim(),
      lat: lat,
      lng: lng,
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
              decoration: InputDecoration(
                labelText: l10n.sellerContactPhoneLabel,
                hintText: l10n.phoneHint,
              ),
              keyboardType: TextInputType.phone,
              inputFormatters: pkPhoneInputFormatters,
              validator: (v) =>
                  validatePkPhone(v, errorMessage: l10n.invalidPhoneError),
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('onboarding_shop_address'),
              controller: _shopAddressCtrl,
              decoration:
                  InputDecoration(labelText: l10n.sellerShopAddressLabel),
              validator: (v) {
                final trimmed = v?.trim() ?? '';
                if (trimmed.isEmpty) return l10n.commonFieldRequired;
                if (trimmed.length < 5) return l10n.shopAddressTooShortError;
                return null;
              },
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

/// Screen allowing sellers to upload and submit additional/updated
/// verification documents (`POST /api/v1/seller/verification/additional`).
class SellerAdditionalDocsScreen extends StatefulWidget {
  const SellerAdditionalDocsScreen({
    super.key,
    this.docPicker,
    this.popOnSuccess = false,
  });

  final SellerDocPicker? docPicker;
  final bool popOnSuccess;

  @override
  State<SellerAdditionalDocsScreen> createState() =>
      _SellerAdditionalDocsScreenState();
}

class _SellerAdditionalDocsScreenState
    extends State<SellerAdditionalDocsScreen> {
  final _reasonCtrl = TextEditingController();
  String _selectedDocType = 'SHOPFRONT_PHOTO';

  @override
  void dispose() {
    _reasonCtrl.dispose();
    super.dispose();
  }

  Future<void> _handleUploadDoc() async {
    final PickedDocBytes? picked;
    if (widget.docPicker != null) {
      picked = await widget.docPicker!(_selectedDocType);
    } else {
      picked = await _pickDocWithImagePicker(context, _selectedDocType);
    }
    if (picked == null || !mounted) return;
    final sellerState = context.read<SellerState>();
    final doc = await sellerState.uploadVerificationDoc(
      docType: _selectedDocType,
      mimeType: picked.mimeType,
      bytes: picked.bytes,
    );
    if (!mounted) return;
    if (doc == null && sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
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
      if (widget.popOnSuccess && mounted && Navigator.of(context).canPop()) {
        Navigator.of(context).pop(true);
      }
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
                    isExpanded: true,
                    initialValue: selectedDocType,
                    decoration:
                        InputDecoration(labelText: l10n.sellerDocTypeLabel),
                    items: kVerificationDocTypes
                        .map(
                          (dt) => DropdownMenuItem<String>(
                            value: dt,
                            child: Text(
                              friendlyDocTypeLabel(dt, l10n),
                              overflow: TextOverflow.ellipsis,
                            ),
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
                  icon: const Icon(Icons.add_a_photo_outlined),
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
                leading: sellerState.uploadedDocs[i].previewBytes != null
                    ? ClipRRect(
                        borderRadius: BorderRadius.circular(6),
                        child: Image.memory(
                          sellerState.uploadedDocs[i].previewBytes!,
                          key: Key('uploaded_doc_thumb_$i'),
                          width: 44,
                          height: 44,
                          fit: BoxFit.cover,
                          errorBuilder: (_, _, _) => const Icon(
                            Icons.description_outlined,
                            size: 32,
                          ),
                        ),
                      )
                    : const Icon(Icons.description_outlined),
                title: Text(
                  friendlyDocTypeLabel(
                    sellerState.uploadedDocs[i].docType,
                    l10n,
                  ),
                ),
                subtitle: Text(
                  '${(sellerState.uploadedDocs[i].fileSizeBytes / 1024).ceil()} KB',
                ),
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
