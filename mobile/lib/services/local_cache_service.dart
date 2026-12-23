import 'dart:async';
import 'dart:convert';
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:shared_preferences/shared_preferences.dart';

import '../models/discovery.dart';

/// Test-safe stale-while-revalidate cache backed by [SharedPreferences].
///
/// Stores JSON payloads with a UTC epoch millisecond timestamp. Missing or
/// corrupt cache entries fail silently and return `null` so the UI always
/// degrades gracefully to live API responses.
class LocalCacheService {
  const LocalCacheService();

  static const String _citiesKey = 'sw_cache_cities_v1';
  static const String _areasKeyPrefix = 'sw_cache_areas_v1_';
  static const String _shopsKeyPrefix = 'sw_cache_shops_v1_';

  static bool get _isFlutterTest =>
      !kIsWeb && Platform.environment.containsKey('FLUTTER_TEST');

  static String areasCacheKey(String cityId) => '$_areasKeyPrefix$cityId';

  static String shopsCacheKey({
    required String cityId,
    String? areaId,
    required String fulfilmentType,
    required bool cityWide,
  }) {
    return '$_shopsKeyPrefix$cityId|${areaId ?? ''}|$fulfilmentType|$cityWide';
  }

  Future<SharedPreferences?> _prefs() async {
    try {
      final future = SharedPreferences.getInstance();
      if (!_isFlutterTest) {
        return await future;
      }
      // In `flutter test` FakeAsync on desktop, unmocked `SharedPreferences`
      // invokes real `dart:io` file I/O that never resolves. Mocked instances
      // (`SharedPreferences.setMockInitialValues`) resolve on the microtask
      // queue with zero timers.
      SharedPreferences? resolved;
      var done = false;
      unawaited(
        future.then(
          (prefs) {
            resolved = prefs;
            done = true;
          },
          onError: (_) {
            done = true;
          },
        ),
      );
      for (var i = 0; i < 8 && !done; i++) {
        await Future<void>.microtask(() {});
      }
      return resolved;
    } catch (_) {
      return null;
    }
  }

  Future<void> _writeList(
    String key,
    List<Map<String, dynamic>> items,
  ) async {
    final prefs = await _prefs();
    if (prefs == null) return;
    try {
      final payload = jsonEncode(<String, dynamic>{
        'ts': DateTime.now().toUtc().millisecondsSinceEpoch,
        'items': items,
      });
      await prefs.setString(key, payload);
    } catch (_) {
      // Ignore cache write errors.
    }
  }

  Future<List<Map<String, dynamic>>?> _readList(String key) async {
    final prefs = await _prefs();
    if (prefs == null) return null;
    try {
      final raw = prefs.getString(key);
      if (raw == null || raw.isEmpty) return null;
      final decoded = jsonDecode(raw);
      if (decoded is! Map<String, dynamic>) return null;
      final itemsRaw = decoded['items'];
      if (itemsRaw is! List<dynamic>) return null;
      final result = <Map<String, dynamic>>[];
      for (final item in itemsRaw) {
        if (item is Map<String, dynamic>) {
          result.add(item);
        } else {
          return null;
        }
      }
      return result;
    } catch (_) {
      return null;
    }
  }

  Future<void> saveCities(List<City> cities) async {
    await _writeList(
      _citiesKey,
      cities.map((c) => c.toJson()).toList(growable: false),
    );
  }

  Future<List<City>?> loadCities() async {
    final raw = await _readList(_citiesKey);
    if (raw == null) return null;
    try {
      return raw.map(City.fromJson).toList(growable: false);
    } catch (_) {
      return null;
    }
  }

  Future<void> saveAreas(String cityId, List<Area> areas) async {
    await _writeList(
      areasCacheKey(cityId),
      areas.map((a) => a.toJson()).toList(growable: false),
    );
  }

  Future<List<Area>?> loadAreas(String cityId) async {
    final raw = await _readList(areasCacheKey(cityId));
    if (raw == null) return null;
    try {
      return raw.map(Area.fromJson).toList(growable: false);
    } catch (_) {
      return null;
    }
  }

  Future<void> saveShops({
    required String cityId,
    String? areaId,
    required String fulfilmentType,
    required bool cityWide,
    required List<ShopSummary> shops,
  }) async {
    final key = shopsCacheKey(
      cityId: cityId,
      areaId: areaId,
      fulfilmentType: fulfilmentType,
      cityWide: cityWide,
    );
    await _writeList(
      key,
      shops.map((s) => s.toJson()).toList(growable: false),
    );
  }

  Future<List<ShopSummary>?> loadShops({
    required String cityId,
    String? areaId,
    required String fulfilmentType,
    required bool cityWide,
  }) async {
    final key = shopsCacheKey(
      cityId: cityId,
      areaId: areaId,
      fulfilmentType: fulfilmentType,
      cityWide: cityWide,
    );
    final raw = await _readList(key);
    if (raw == null) return null;
    try {
      return raw.map(ShopSummary.fromJson).toList(growable: false);
    } catch (_) {
      return null;
    }
  }
}
