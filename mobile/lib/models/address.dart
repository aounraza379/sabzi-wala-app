import 'json_helpers.dart';

class SavedAddress {
  const SavedAddress({
    required this.id,
    required this.userId,
    required this.cityId,
    required this.areaId,
    this.areaNameEn,
    this.areaNameUr,
    required this.label,
    required this.streetAddress,
    this.landmark,
    required this.lat,
    required this.lng,
    required this.isDefault,
    required this.createdAt,
  });

  final String id;
  final String userId;
  final String cityId;
  final String areaId;
  final String? areaNameEn;
  final String? areaNameUr;
  final String label;
  final String streetAddress;
  final String? landmark;
  final double lat;
  final double lng;
  final bool isDefault;
  final DateTime createdAt;

  String localizedArea(String languageCode) {
    if (languageCode == 'ur' && (areaNameUr ?? '').isNotEmpty) {
      return areaNameUr!;
    }
    return areaNameEn ?? '';
  }

  factory SavedAddress.fromJson(Map<String, dynamic> json) {
    return SavedAddress(
      id: (json['id'] as String?) ?? '',
      userId: (json['user_id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      areaId: (json['area_id'] as String?) ?? '',
      areaNameEn: json['area_name_en'] as String?,
      areaNameUr: json['area_name_ur'] as String?,
      label: (json['label'] as String?) ?? '',
      streetAddress: (json['street_address'] as String?) ?? '',
      landmark: json['landmark'] as String?,
      lat: parseDouble(json['lat']),
      lng: parseDouble(json['lng']),
      isDefault: (json['is_default'] as bool?) ?? false,
      createdAt: parseDateTime(json['created_at']),
    );
  }
}
