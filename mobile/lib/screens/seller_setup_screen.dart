import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../core/validators.dart';
import '../l10n/app_localizations.dart';
import '../models/seller.dart';
import '../state/seller_state.dart';
import '../widgets/produce_image.dart';

class PickedShopImage {
  const PickedShopImage({
    required this.bytes,
    required this.mimeType,
  });

  final Uint8List bytes;
  final String mimeType;
}

typedef ShopImagePicker = Future<PickedShopImage?> Function(ImageSource source);

String _mimeTypeFromFilename(String name) {
  final lower = name.toLowerCase();
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.webp')) return 'image/webp';
  return 'image/jpeg';
}

const List<String> _dayNames = [
  'Mon',
  'Tue',
  'Wed',
  'Thu',
  'Fri',
  'Sat',
  'Sun',
];

/// Shop setup screen for `SellerStatus.verifiedActive`:
/// shop photo, profile editor, availability toggles, 7-day opening hours, and service areas.
class SellerSetupScreen extends StatefulWidget {
  const SellerSetupScreen({
    super.key,
    this.shopImagePicker,
  });

  final ShopImagePicker? shopImagePicker;

  @override
  State<SellerSetupScreen> createState() => _SellerSetupScreenState();
}

class _SellerSetupScreenState extends State<SellerSetupScreen> {
  final _shopNameEnCtrl = TextEditingController();
  final _shopNameUrCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _deliveryFeeCtrl = TextEditingController();
  final _radiusCtrl = TextEditingController();
  final _minOrderCtrl = TextEditingController();
  final _tempReasonCtrl = TextEditingController();
  final _vacStartCtrl = TextEditingController();
  final _vacEndCtrl = TextEditingController();

  bool _pickupEnabled = true;
  bool _deliveryEnabled = true;
  bool _isManuallyOpen = true;
  List<SellerOpeningHour> _slots = [];
  final Map<String, TextEditingController> _areaFeeCtrls = {};
  final Set<String> _selectedAreaIds = {};
  String? _hydratedProfileId;
  Uint8List? _localPreviewBytes;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<SellerState>().loadProfile();
    });
  }

  @override
  void dispose() {
    _shopNameEnCtrl.dispose();
    _shopNameUrCtrl.dispose();
    _phoneCtrl.dispose();
    _deliveryFeeCtrl.dispose();
    _radiusCtrl.dispose();
    _minOrderCtrl.dispose();
    _tempReasonCtrl.dispose();
    _vacStartCtrl.dispose();
    _vacEndCtrl.dispose();
    for (final ctrl in _areaFeeCtrls.values) {
      ctrl.dispose();
    }
    super.dispose();
  }

  void _hydrateFromProfile(SellerProfile profile) {
    final key = '${profile.sellerId}:${profile.updatedAt.toIso8601String()}';
    if (_hydratedProfileId == key) return;
    _hydratedProfileId = key;

    _shopNameEnCtrl.text = profile.shopNameEn;
    _shopNameUrCtrl.text = profile.shopNameUr;
    _phoneCtrl.text = profile.contactPhone ?? '';
    _deliveryFeeCtrl.text = profile.defaultDeliveryFeePkr.toStringAsFixed(0);
    _radiusCtrl.text = profile.maxDeliveryRadiusKm?.toStringAsFixed(1) ?? '';
    _minOrderCtrl.text = profile.minOrderAmountPkr?.toStringAsFixed(0) ?? '';
    _pickupEnabled = profile.pickupEnabled;
    _deliveryEnabled = profile.deliveryEnabled;

    _isManuallyOpen = profile.availability.isManuallyOpen;
    _tempReasonCtrl.text = profile.availability.tempCloseReason ?? '';
    _vacStartCtrl.text = profile.availability.vacationStartDate ?? '';
    _vacEndCtrl.text = profile.availability.vacationEndDate ?? '';

    _slots = List<SellerOpeningHour>.from(profile.openingHours);
    _selectedAreaIds
      ..clear()
      ..addAll(profile.serviceAreas.map((a) => a.areaId));
    for (final sa in profile.serviceAreas) {
      _areaFeeCtrls.putIfAbsent(sa.areaId, TextEditingController.new).text =
          sa.deliveryFeeOverridePkr?.toStringAsFixed(0) ?? '';
    }
  }

  Future<void> _pickAndUploadShopPhoto(ImageSource source) async {
    final PickedShopImage? picked;
    if (widget.shopImagePicker != null) {
      picked = await widget.shopImagePicker!(source);
    } else {
      final picker = ImagePicker();
      final file = await picker.pickImage(
        source: source,
        maxWidth: 1200,
        imageQuality: 85,
      );
      if (file == null) return;
      final bytes = await file.readAsBytes();
      picked = PickedShopImage(
        bytes: bytes,
        mimeType: _mimeTypeFromFilename(file.name),
      );
    }
    if (picked == null || !mounted) return;
    setState(() => _localPreviewBytes = picked!.bytes);
    final sellerState = context.read<SellerState>();
    final ok = await sellerState.uploadAndSaveShopImage(
      bytes: picked.bytes,
      mimeType: picked.mimeType,
    );
    if (!mounted) return;
    if (!ok) {
      setState(() => _localPreviewBytes = null);
    }
    final lang = Localizations.localeOf(context).languageCode;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          ok
              ? (lang == 'ur' ? 'دکان کی تصویر محفوظ ہو گئی۔' : 'Shop photo updated.')
              : (sellerState.errorMessage ?? 'Failed to upload shop photo.'),
        ),
      ),
    );
  }

  Future<void> _removeShopPhoto() async {
    final sellerState = context.read<SellerState>();
    final ok = await sellerState.updateProfile(clearShopImage: true);
    if (!mounted) return;
    if (ok) {
      setState(() => _localPreviewBytes = null);
    }
    final lang = Localizations.localeOf(context).languageCode;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          ok
              ? (lang == 'ur' ? 'دکان کی تصویر ہٹا دی گئی۔' : 'Shop photo removed.')
              : (sellerState.errorMessage ?? 'Failed to remove shop photo.'),
        ),
      ),
    );
  }

  Future<void> _saveProfile() async {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.read<SellerState>();
    final phoneError = validatePkPhone(
      _phoneCtrl.text,
      errorMessage: l10n.invalidPhoneError,
      allowEmpty: true,
    );
    if (phoneError != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(phoneError)),
      );
      return;
    }
    final ok = await sellerState.updateProfile(
      shopNameEn: _shopNameEnCtrl.text.trim(),
      shopNameUr: _shopNameUrCtrl.text.trim(),
      contactPhone:
          _phoneCtrl.text.trim().isEmpty ? null : _phoneCtrl.text.trim(),
      pickupEnabled: _pickupEnabled,
      deliveryEnabled: _deliveryEnabled,
      defaultDeliveryFeePkr: double.tryParse(_deliveryFeeCtrl.text.trim()),
      maxDeliveryRadiusKm: double.tryParse(_radiusCtrl.text.trim()),
      minOrderAmountPkr: double.tryParse(_minOrderCtrl.text.trim()),
    );
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          ok
              ? l10n.sellerProfileSaved
              : (sellerState.errorMessage ?? 'Failed to save profile.'),
        ),
      ),
    );
  }

  Future<void> _saveAvailability({bool? tempClose2h, bool clearTemp = false}) async {
    final sellerState = context.read<SellerState>();
    final ok = await sellerState.updateAvailability(
      isManuallyOpen: _isManuallyOpen,
      tempClosedUntil: tempClose2h == true
          ? DateTime.now().toUtc().add(const Duration(hours: 2))
          : null,
      clearTempClosedUntil: clearTemp,
      tempCloseReason: _tempReasonCtrl.text.trim().isEmpty
          ? null
          : _tempReasonCtrl.text.trim(),
      vacationStartDate:
          _vacStartCtrl.text.trim().isEmpty ? null : _vacStartCtrl.text.trim(),
      vacationEndDate:
          _vacEndCtrl.text.trim().isEmpty ? null : _vacEndCtrl.text.trim(),
    );
    if (!mounted) return;
    if (!ok && sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
  }

  Future<void> _saveOpeningHours() async {
    final sellerState = context.read<SellerState>();
    final ok = await sellerState.saveOpeningHours(_slots);
    if (!mounted) return;
    if (!ok && sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
  }

  Future<void> _saveServiceAreas() async {
    final sellerState = context.read<SellerState>();
    final areas = _selectedAreaIds.map((id) {
      final rawFee = _areaFeeCtrls[id]?.text.trim() ?? '';
      return SellerServiceArea(
        areaId: id,
        deliveryFeeOverridePkr: rawFee.isEmpty ? null : double.tryParse(rawFee),
      );
    }).toList();
    final ok = await sellerState.saveServiceAreas(areas);
    if (!mounted) return;
    if (!ok && sellerState.errorMessage != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(sellerState.errorMessage!)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final sellerState = context.watch<SellerState>();
    final profile = sellerState.profile;
    final lang = Localizations.localeOf(context).languageCode;

    if (profile != null) {
      _hydrateFromProfile(profile);
    }

    if (sellerState.isLoadingProfile && profile == null) {
      return const Center(child: CircularProgressIndicator());
    }

    final hasShopPhoto = (profile?.shopImagePath ?? '').isNotEmpty ||
        (profile?.shopImageUrl ?? '').isNotEmpty ||
        _localPreviewBytes != null;

    return RefreshIndicator(
      onRefresh: sellerState.loadProfile,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            key: const Key('setup_shop_photo_card'),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    lang == 'ur' ? 'دکان کی تصویر' : 'Shop Photo',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 10),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      if (_localPreviewBytes != null)
                        ClipRRect(
                          borderRadius: BorderRadius.circular(14),
                          child: Image.memory(
                            _localPreviewBytes!,
                            key: const Key('setup_shop_photo_preview'),
                            width: 72,
                            height: 72,
                            fit: BoxFit.cover,
                            errorBuilder: (_, _, _) => ShopBadge(
                              size: 72,
                              borderRadius: 14,
                              imageUrl: profile?.shopImageUrl,
                            ),
                          ),
                        )
                      else
                        ShopBadge(
                          key: const Key('setup_shop_photo_badge'),
                          size: 72,
                          borderRadius: 14,
                          imageUrl: profile?.shopImageUrl,
                        ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            OutlinedButton.icon(
                              key: const Key('setup_shop_photo_camera_btn'),
                              onPressed: sellerState.isBusy
                                  ? null
                                  : () => _pickAndUploadShopPhoto(
                                        ImageSource.camera,
                                      ),
                              icon: const Icon(
                                Icons.camera_alt_outlined,
                                size: 18,
                              ),
                              label: Text(l10n.takePhotoCamera),
                            ),
                            OutlinedButton.icon(
                              key: const Key('setup_shop_photo_gallery_btn'),
                              onPressed: sellerState.isBusy
                                  ? null
                                  : () => _pickAndUploadShopPhoto(
                                        ImageSource.gallery,
                                      ),
                              icon: const Icon(
                                Icons.photo_library_outlined,
                                size: 18,
                              ),
                              label: Text(l10n.chooseFromGallery),
                            ),
                            if (hasShopPhoto)
                              TextButton.icon(
                                key: const Key('setup_shop_photo_remove_btn'),
                                onPressed: sellerState.isBusy
                                    ? null
                                    : _removeShopPhoto,
                                icon: const Icon(
                                  Icons.delete_outline,
                                  size: 18,
                                ),
                                label: Text(
                                  lang == 'ur'
                                      ? 'تصویر ہٹائیں'
                                      : 'Remove Photo',
                                ),
                              ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    l10n.sellerTabSetup,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    key: const Key('setup_shop_name_en'),
                    controller: _shopNameEnCtrl,
                    decoration:
                        InputDecoration(labelText: l10n.sellerShopNameEnLabel),
                  ),
                  TextField(
                    key: const Key('setup_shop_name_ur'),
                    controller: _shopNameUrCtrl,
                    decoration:
                        InputDecoration(labelText: l10n.sellerShopNameUrLabel),
                  ),
                  TextField(
                    key: const Key('setup_contact_phone'),
                    controller: _phoneCtrl,
                    keyboardType: TextInputType.phone,
                    inputFormatters: pkPhoneInputFormatters,
                    decoration: InputDecoration(
                      labelText: l10n.sellerContactPhoneLabel,
                      hintText: l10n.phoneHint,
                    ),
                  ),
                  SwitchListTile(
                    key: const Key('setup_pickup_switch'),
                    title: Text(l10n.sellerPickupEnabled),
                    value: _pickupEnabled,
                    onChanged: (v) => setState(() => _pickupEnabled = v),
                  ),
                  SwitchListTile(
                    key: const Key('setup_delivery_switch'),
                    title: Text(l10n.sellerDeliveryEnabled),
                    value: _deliveryEnabled,
                    onChanged: (v) => setState(() => _deliveryEnabled = v),
                  ),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          key: const Key('setup_delivery_fee'),
                          controller: _deliveryFeeCtrl,
                          decoration: InputDecoration(
                              labelText: l10n.sellerDefaultDeliveryFeeLabel),
                          keyboardType: TextInputType.number,
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          key: const Key('setup_max_radius'),
                          controller: _radiusCtrl,
                          decoration: InputDecoration(
                              labelText: l10n.sellerMaxRadiusLabel),
                          keyboardType: TextInputType.number,
                        ),
                      ),
                    ],
                  ),
                  TextField(
                    key: const Key('setup_min_order'),
                    controller: _minOrderCtrl,
                    decoration: InputDecoration(
                        labelText: l10n.sellerMinOrderAmountLabel),
                    keyboardType: TextInputType.number,
                  ),
                  const SizedBox(height: 12),
                  FilledButton(
                    key: const Key('setup_save_profile_btn'),
                    onPressed: sellerState.isBusy ? null : _saveProfile,
                    child: Text(l10n.sellerSaveProfile),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    l10n.sellerAvailabilityTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  SwitchListTile(
                    key: const Key('setup_manually_open_switch'),
                    title: Text(l10n.sellerManuallyOpen),
                    value: _isManuallyOpen,
                    onChanged: (v) => setState(() => _isManuallyOpen = v),
                  ),
                  TextField(
                    key: const Key('setup_temp_reason'),
                    controller: _tempReasonCtrl,
                    decoration: InputDecoration(
                        labelText: l10n.sellerTempClosedUntilLabel),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    children: [
                      OutlinedButton(
                        key: const Key('setup_temp_close_2h_btn'),
                        onPressed: sellerState.isBusy
                            ? null
                            : () => _saveAvailability(tempClose2h: true),
                        child: Text(l10n.sellerCloseFor2Hours),
                      ),
                      OutlinedButton(
                        key: const Key('setup_clear_temp_close_btn'),
                        onPressed: sellerState.isBusy
                            ? null
                            : () => _saveAvailability(clearTemp: true),
                        child: Text(l10n.sellerClearTempClose),
                      ),
                    ],
                  ),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          key: const Key('setup_vac_start'),
                          controller: _vacStartCtrl,
                          decoration: InputDecoration(
                              labelText: l10n.sellerVacationStartLabel),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          key: const Key('setup_vac_end'),
                          controller: _vacEndCtrl,
                          decoration: InputDecoration(
                              labelText: l10n.sellerVacationEndLabel),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  FilledButton(
                    key: const Key('setup_save_availability_btn'),
                    onPressed:
                        sellerState.isBusy ? null : () => _saveAvailability(),
                    child: Text(l10n.sellerSaveAvailability),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(
                        l10n.sellerOpeningHoursTitle,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      TextButton.icon(
                        key: const Key('setup_add_slot_btn'),
                        onPressed: () {
                          setState(() {
                            _slots.add(
                              const SellerOpeningHour(
                                dayOfWeek: 0,
                                openTime: '08:00',
                                closeTime: '20:00',
                              ),
                            );
                          });
                        },
                        icon: const Icon(Icons.add),
                        label: Text(l10n.sellerAddSlot),
                      ),
                    ],
                  ),
                  for (var i = 0; i < _slots.length; i++)
                    Row(
                      children: [
                        DropdownButton<int>(
                          value: _slots[i].dayOfWeek,
                          items: List.generate(
                            7,
                            (d) => DropdownMenuItem<int>(
                              value: d,
                              child: Text(_dayNames[d]),
                            ),
                          ),
                          onChanged: (d) {
                            if (d == null) return;
                            setState(() {
                              _slots[i] = SellerOpeningHour(
                                dayOfWeek: d,
                                openTime: _slots[i].openTime,
                                closeTime: _slots[i].closeTime,
                              );
                            });
                          },
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: TextFormField(
                            initialValue: _slots[i].openTime,
                            decoration: const InputDecoration(isDense: true),
                            onChanged: (v) {
                              _slots[i] = SellerOpeningHour(
                                dayOfWeek: _slots[i].dayOfWeek,
                                openTime: v.trim(),
                                closeTime: _slots[i].closeTime,
                              );
                            },
                          ),
                        ),
                        const Text(' - '),
                        Expanded(
                          child: TextFormField(
                            initialValue: _slots[i].closeTime,
                            decoration: const InputDecoration(isDense: true),
                            onChanged: (v) {
                              _slots[i] = SellerOpeningHour(
                                dayOfWeek: _slots[i].dayOfWeek,
                                openTime: _slots[i].openTime,
                                closeTime: v.trim(),
                              );
                            },
                          ),
                        ),
                        IconButton(
                          icon: const Icon(Icons.delete_outline),
                          onPressed: () => setState(() => _slots.removeAt(i)),
                        ),
                      ],
                    ),
                  const SizedBox(height: 12),
                  FilledButton(
                    key: const Key('setup_save_hours_btn'),
                    onPressed: sellerState.isBusy ? null : _saveOpeningHours,
                    child: Text(l10n.sellerSaveOpeningHours),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    l10n.sellerServiceAreasTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 8),
                  for (final area in sellerState.cityAreas)
                    Row(
                      children: [
                        Checkbox(
                          value: _selectedAreaIds.contains(area.id),
                          onChanged: (checked) {
                            setState(() {
                              if (checked == true) {
                                _selectedAreaIds.add(area.id);
                                _areaFeeCtrls.putIfAbsent(
                                    area.id, TextEditingController.new);
                              } else {
                                _selectedAreaIds.remove(area.id);
                              }
                            });
                          },
                        ),
                        Expanded(child: Text(area.localizedName(lang))),
                        SizedBox(
                          width: 110,
                          child: TextField(
                            controller: _areaFeeCtrls.putIfAbsent(
                                area.id, TextEditingController.new),
                            decoration: InputDecoration(
                              isDense: true,
                              labelText: l10n.sellerFeeOverrideLabel,
                            ),
                            keyboardType: TextInputType.number,
                          ),
                        ),
                      ],
                    ),
                  const SizedBox(height: 12),
                  FilledButton(
                    key: const Key('setup_save_areas_btn'),
                    onPressed: sellerState.isBusy ? null : _saveServiceAreas,
                    child: Text(l10n.sellerSaveServiceAreas),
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
